"""Shared Gemini + FAISS helpers used by create_embeddings.py and main.py."""
import json
import logging
import math
import os
import re
import threading
import time
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import faiss
import httpx2
import numpy as np
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

logger = logging.getLogger("uvicorn.error")

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
WEBSITE_DIR = BASE_DIR / "data_website"  # filled by crawl_website.py
WEBSITE_FILE = WEBSITE_DIR / "website.json"
INDEX_DIR = BASE_DIR / "vectorstore" / "gemini"
INDEX_FILE = INDEX_DIR / "index.faiss"
CHUNKS_FILE = INDEX_DIR / "chunks.json"
PARTIAL_FILE = INDEX_DIR / "partial.npz"  # finished vectors of an interrupted run

load_dotenv(BASE_DIR / ".env")

# Tried in order: if one is busy or out of free quota, the next one answers
CHAT_MODELS = (os.getenv("GEMINI_CHAT_MODELS") or "gemini-3.5-flash-lite,gemini-3.1-flash-lite").split(",")
EMBEDDING_MODEL = "gemini-embedding-2"
EMBEDDING_DIM = 768


class SetupError(RuntimeError):
    """Something the developer has to fix: a missing API key or index."""


_client = None
_client_lock = threading.Lock()


def get_client() -> genai.Client:
    # One shared client: a second one created by a parallel request would close itself mid-call
    global _client
    with _client_lock:
        if _client is None:
            _client = _create_client()
        return _client


def _create_client() -> genai.Client:
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise SetupError("GOOGLE_API_KEY is missing. Add it to backend/.env")
    # Fail after 30s instead of leaving the user waiting on a stuck request
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=30_000))


def _embed(texts: list[str]) -> np.ndarray:
    # gemini-embedding-2 merges a plain list of strings into ONE vector.
    # Wrapping each text in its own Content returns one vector per text.
    result = get_client().models.embed_content(
        model=EMBEDDING_MODEL,
        contents=[types.Content(parts=[types.Part.from_text(text=t)]) for t in texts],
        config=types.EmbedContentConfig(
            output_dimensionality=EMBEDDING_DIM,
            # Failed requests count towards the daily limit too, so the SDK must not repeat them on its own
            http_options=types.HttpOptions(timeout=30_000, retry_options=types.HttpRetryOptions(attempts=1)),
        ),
    )
    vectors = np.array([e.values for e in result.embeddings], dtype="float32")
    if vectors.shape != (len(texts), EMBEDDING_DIM):
        raise RuntimeError(f"Expected {len(texts)} embeddings, got shape {vectors.shape}")
    faiss.normalize_L2(vectors)
    return vectors


def embed_documents(texts: list[str], max_attempts: int = 6) -> np.ndarray:
    """Embed one batch of texts, waiting when the free-tier rate limit is hit."""
    for attempt in range(1, max_attempts + 1):
        try:
            return _embed(texts)
        except errors.APIError as e:
            daily_limit = "per day" in str(e)  # waiting a minute does not help
            if e.code not in (429, 500, 503) or daily_limit or attempt == max_attempts:
                raise
            wait = 60 if e.code == 429 else 5 * attempt
            print(f"  Gemini returned {e.code}, retrying in {wait}s...", flush=True)
            time.sleep(wait)


def embed_chunks(chunks: list[dict], batch_size: int = 20) -> np.ndarray:
    """Embed the chunks, reusing vectors of unchanged text from the current index or an interrupted run."""
    texts = [f"title: {c['source']} | text: {c['text']}" for c in chunks]
    known = {}
    if INDEX_FILE.exists():
        index, old_chunks = load_index()
        known = {f"title: {c['source']} | text: {c['text']}": index.reconstruct(i) for i, c in enumerate(old_chunks)}
    if PARTIAL_FILE.exists():
        with np.load(PARTIAL_FILE) as partial:
            known.update(zip(partial["texts"].tolist(), partial["vectors"]))
    new = [text for text in dict.fromkeys(texts) if text not in known]
    print(f"{len(chunks)} chunks, {len(new)} new to embed", flush=True)
    done = {}
    for start in range(0, len(new), batch_size):
        batch = new[start:start + batch_size]
        done.update(zip(batch, embed_documents(batch)))
        known.update(done)
        np.savez(PARTIAL_FILE, texts=np.array(list(known)), vectors=np.array(list(known.values())))
        print(f"  Embedded {len(done)}/{len(new)} chunks", flush=True)
    return np.array([known[text] for text in texts], dtype="float32")


def save_index(chunks: list[dict], vectors: np.ndarray) -> None:
    index = faiss.IndexFlatIP(EMBEDDING_DIM)  # cosine similarity: vectors are normalized
    index.add(vectors)
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    faiss.write_index(index, str(INDEX_FILE))
    CHUNKS_FILE.write_text(
        json.dumps({"embedding_model": EMBEDDING_MODEL, "chunks": chunks}, ensure_ascii=False),
        encoding="utf-8",
    )
    PARTIAL_FILE.unlink(missing_ok=True)


@lru_cache
def load_index():
    if not INDEX_FILE.exists() or not CHUNKS_FILE.exists():
        raise SetupError("Search index not found. Run: python create_embeddings.py")
    index = faiss.read_index(str(INDEX_FILE))
    stored = json.loads(CHUNKS_FILE.read_text(encoding="utf-8"))
    if (
        stored["embedding_model"] != EMBEDDING_MODEL
        or index.d != EMBEDDING_DIM
        or index.ntotal != len(stored["chunks"])
    ):
        raise SetupError("Search index is out of date. Run: python create_embeddings.py")
    return index, stored["chunks"]


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]{2,}", text.lower())


@lru_cache
def _word_index() -> tuple[dict[str, dict[int, int]], list[float]]:
    """For each word, how often it is in which chunks. Also how long each chunk is, 1.0 being average."""
    chunks = load_index()[1]
    found, lengths = defaultdict(dict), []
    for i, chunk in enumerate(chunks):
        words = Counter(_words(f"{chunk['source']} {chunk['text']}"))
        lengths.append(sum(words.values()))
        for word, count in words.items():
            found[word][i] = count
    average = sum(lengths) / len(lengths)
    return dict(found), [length / average for length in lengths]


def search_words(question: str, rarest: int | None = None) -> list[int]:
    """Chunks that share words with the question, best first (BM25). "rarest" ignores words in more chunks than that."""
    found, lengths = _word_index()
    scores = defaultdict(float)
    for word in set(_words(question)):
        matches = found.get(word, {})
        if not matches or (rarest and len(matches) > rarest):
            continue
        weight = math.log(1 + len(lengths) / len(matches))
        for i, count in matches.items():
            scores[i] += weight * count * 2.5 / (count + 1.5 * (0.25 + 0.75 * lengths[i]))
    return sorted(scores, key=scores.get, reverse=True)


def search(question: str, k: int = 12, extra: int = 3) -> list[dict]:
    """Return the k chunks closest to the question, plus a few that share its rare words.

    Embeddings compare meaning, so they are weak at finding a person or course by name.
    """
    index, chunks = load_index()
    try:
        _, ids = index.search(_embed([f"task: search result | query: {question}"]), k)
    except (errors.APIError, httpx2.HTTPError) as e:
        # The free tier embeds 1000 texts per day. Without it, answers are less good but still possible.
        logger.warning("Embedding failed, searching by words only: %s", str(e)[:300])
        return [chunks[i] for i in search_words(question)[:k + extra]]
    best = [int(i) for i in ids[0] if i != -1]
    by_name = [i for i in search_words(question, rarest=25) if i not in best]
    return [chunks[i] for i in best + by_name[:extra]]
