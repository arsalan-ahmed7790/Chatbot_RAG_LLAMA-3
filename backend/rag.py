"""Shared Gemini + FAISS helpers used by create_embeddings.py and main.py."""
import json
import os
import threading
import time
from functools import lru_cache
from pathlib import Path

import faiss
import numpy as np
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
INDEX_DIR = BASE_DIR / "vectorstore" / "gemini"
INDEX_FILE = INDEX_DIR / "index.faiss"
CHUNKS_FILE = INDEX_DIR / "chunks.json"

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
        config=types.EmbedContentConfig(output_dimensionality=EMBEDDING_DIM),
    )
    vectors = np.array([e.values for e in result.embeddings], dtype="float32")
    if vectors.shape != (len(texts), EMBEDDING_DIM):
        raise RuntimeError(f"Expected {len(texts)} embeddings, got shape {vectors.shape}")
    faiss.normalize_L2(vectors)
    return vectors


def embed_documents(texts: list[str], batch_size: int = 50, max_attempts: int = 6) -> np.ndarray:
    """Embed all chunks, waiting when the free-tier rate limit is hit."""
    batches = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start:start + batch_size]
        for attempt in range(1, max_attempts + 1):
            try:
                batches.append(_embed(batch))
                break
            except errors.APIError as e:
                daily_limit = "per day" in str(e)  # waiting a minute does not help
                if e.code not in (429, 500, 503) or daily_limit or attempt == max_attempts:
                    raise
                wait = 60 if e.code == 429 else 5 * attempt
                print(f"  Gemini returned {e.code}, retrying in {wait}s...", flush=True)
                time.sleep(wait)
        print(f"  Embedded {min(start + batch_size, len(texts))}/{len(texts)} chunks", flush=True)
    return np.vstack(batches)


def embed_chunks(chunks: list[dict]) -> np.ndarray:
    """Embed the chunks, reusing vectors from the current index for unchanged text."""
    texts = [f"title: {c['source']} | text: {c['text']}" for c in chunks]
    try:
        index, old_chunks = load_index()
        known = {(c["source"], c["text"]): index.reconstruct(i) for i, c in enumerate(old_chunks)}
    except SetupError:
        known = {}
    vectors = np.zeros((len(chunks), EMBEDDING_DIM), dtype="float32")
    new = []
    for i, c in enumerate(chunks):
        old = known.get((c["source"], c["text"]))
        if old is None:
            new.append(i)
        else:
            vectors[i] = old
    print(f"{len(chunks)} chunks, {len(new)} new to embed", flush=True)
    if new:
        vectors[new] = embed_documents([texts[i] for i in new])
    return vectors


def save_index(chunks: list[dict], vectors: np.ndarray) -> None:
    index = faiss.IndexFlatIP(EMBEDDING_DIM)  # cosine similarity: vectors are normalized
    index.add(vectors)
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    faiss.write_index(index, str(INDEX_FILE))
    CHUNKS_FILE.write_text(
        json.dumps({"embedding_model": EMBEDDING_MODEL, "chunks": chunks}, ensure_ascii=False),
        encoding="utf-8",
    )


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


def search(question: str, k: int = 12) -> list[dict]:
    """Return the k chunks closest to the question: {text, source, pages, unclear_table}."""
    index, chunks = load_index()
    _, ids = index.search(_embed([f"task: search result | query: {question}"]), k)
    return [chunks[i] for i in ids[0] if i != -1]
