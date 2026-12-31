"""Read every PDF and image in data/, plus the website data, and build the FAISS search index.

Gemini reads each page, so scanned pages, photos, tables and two-column layouts
all work. Finished pages are cached, so an interrupted run continues where it stopped.
"""
import hashlib
import io
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx2
from google.genai import errors, types
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader, PdfWriter

from rag import DATA_DIR, INDEX_DIR, WEBSITE_DIR, WEBSITE_FILE, SetupError, embed_chunks, get_client, save_index

READ_MODEL = "gemini-3.5-flash-lite"
READ_WORKERS = 4
SECONDS_BETWEEN_READS = 5  # the free tier allows 15 requests per minute, and the live chatbot needs some of them
PAGES_FILE = INDEX_DIR / "pages.json"
# Where users can open the files in data/
SOURCE_URLS = {
    "UG Prospectus 2026-27": "https://www.uetpeshawar.edu.pk/wp-content/uploads/2026/08/UG-Prospectus-2026-27-17-08-2026.pdf",
}
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}

READ_PROMPT = """Transcribe all text on this page exactly, as Markdown, in natural reading order \
(finish one column before starting the next). Write tables as Markdown tables. \
Do not summarize, translate, explain or add anything. If the page has no text, reply with EMPTY."""

# Gemini refuses to copy some published texts word for word, but it does report the facts in them
FACTS_PROMPT = """List every fact on this page in your own words, as Markdown bullet points: who it is for, conditions, \
amounts, dates, documents, links and contacts. Copy numbers, names and links exactly. Add nothing of your own."""


def one_page_pdf(page) -> bytes:
    writer, buffer = PdfWriter(), io.BytesIO()
    writer.add_page(page)
    writer.write(buffer)
    return buffer.getvalue()


def is_garbled(text: str) -> bool:
    """True if a scanner's bad text recognition left many words like "UNIVTRSITY" or "Da:r.}d"."""
    words = text.split()
    odd = r"[A-Za-z][{}\\^~!;|$=*<>'\"][A-Za-z{]|[a-z][A-Z]{2}|[A-Za-z]\d[A-Za-z]|[;:]{2}|\\"
    return sum(bool(re.search(odd, word)) and "http" not in word for word in words) > 0.05 * len(words)


def load_website_pages() -> list[dict]:
    """Like load_pages, for the documents crawl_website.py saved. "text" means Gemini does not have to read it."""
    if not WEBSITE_FILE.exists():
        print("No website data. Run crawl_website.py first to include it.", flush=True)
        return []
    pages = []
    for document in json.loads(WEBSITE_FILE.read_text(encoding="utf-8")):
        info = {"source": document["source"], "url": document["url"], "date": document["date"], "page": None}
        if "text" in document:
            pages.append({**info, "key": f"{document['source']} {document['url']}", "text": document["text"]})
            continue
        path = WEBSITE_DIR / "files" / document["file"]
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()[:16]
        if path.suffix != ".pdf":
            pages.append({**info, "key": digest, "data": raw, "mime": IMAGE_TYPES[path.suffix], "fallback": ""})
            continue
        try:
            pdf_pages = list(PdfReader(path).pages)
            texts = [(page.extract_text() or "").strip() for page in pdf_pages]
        except Exception as e:  # damaged file: pypdf raises many different errors
            print(f"  WARNING: skipped {document['source']}: {e}", flush=True)
            continue
        # Course tables lose their columns in the PDF's own text. Long curricula describe each course in sentences.
        is_table = "scheme" in document["source"].lower() and len(pdf_pages) <= 8
        for number, (page, text) in enumerate(zip(pdf_pages, texts), start=1):
            entry = {**info, "key": f"{digest}-{number}", "page": number}
            if len(text) >= 200 and not is_table and not is_garbled(text):
                pages.append({**entry, "text": text})
            else:
                pages.append({**entry, "data": one_page_pdf(page), "mime": "application/pdf", "fallback": text})
    return pages


def load_pages() -> list[dict]:
    """One entry per PDF page or image. "fallback" is the text stored inside the PDF, if any."""
    pages = []
    for path in sorted(DATA_DIR.iterdir()):
        suffix = path.suffix.lower()
        if suffix != ".pdf" and suffix not in IMAGE_TYPES:
            continue
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()[:16]
        if suffix == ".pdf":
            for number, page in enumerate(PdfReader(path).pages, start=1):
                pages.append({
                    "key": f"{digest}-{number}", "source": path.stem, "url": SOURCE_URLS.get(path.stem), "page": number,
                    "data": one_page_pdf(page), "mime": "application/pdf",
                    "fallback": page.extract_text() or "",
                })
        else:
            pages.append({
                "key": digest, "source": path.stem, "url": SOURCE_URLS.get(path.stem), "page": None,
                "data": raw, "mime": IMAGE_TYPES[suffix], "fallback": "",
            })
    return pages


_pace_lock = threading.Lock()


def wait_for_turn() -> None:
    with _pace_lock:
        time.sleep(SECONDS_BETWEEN_READS)


def read_page(page: dict) -> str | None:
    """Return the page as Markdown, or None if Gemini could not read it."""
    prompt = READ_PROMPT
    for attempt in range(1, 6):
        wait_for_turn()
        try:
            response = get_client().models.generate_content(
                model=READ_MODEL,
                contents=[types.Part.from_bytes(data=page["data"], mime_type=page["mime"]), prompt],
                config=types.GenerateContentConfig(
                    temperature=0, http_options=types.HttpOptions(
                        timeout=90_000, retry_options=types.HttpRetryOptions(attempts=1))
                ),
            )
        except (errors.APIError, httpx2.TimeoutException) as e:
            code = getattr(e, "code", 504)
            if code not in (429, 500, 503, 504):
                raise
            if code == 429 and attempt == 5:
                raise  # out of quota: stop, the cache keeps finished pages
            time.sleep(30 if code == 429 else 3 * attempt)
            continue
        finished = response.candidates and response.candidates[0].finish_reason == types.FinishReason.STOP
        if finished and response.text:
            text = re.sub(r"\b\d{5}-\d{7}-\d\b", "[ID card number removed]", response.text.strip())
            return "" if text == "EMPTY" else text
        if prompt == FACTS_PROMPT:
            return None
        prompt = FACTS_PROMPT
    return None


def read_all(pages: list[dict]) -> dict[str, str]:
    cache = json.loads(PAGES_FILE.read_text(encoding="utf-8")) if PAGES_FILE.exists() else {}
    todo = list({p["key"]: p for p in pages if "text" not in p and p["key"] not in cache}.values())
    print(f"{len(pages)} pages, {len(todo)} new to read", flush=True)
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    failed = []

    def work(page):
        text = read_page(page)
        with lock:
            if text is None:
                failed.append(page)
                return
            cache[page["key"]] = text
            # Write to a second file first, so stopping the script cannot corrupt the cache
            partial = PAGES_FILE.with_suffix(".tmp")
            partial.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
            partial.replace(PAGES_FILE)
            print(f"  Read {page['source']} page {page['page'] or '-'}", flush=True)

    with ThreadPoolExecutor(READ_WORKERS) as pool:
        futures = [pool.submit(work, p) for p in todo]
        try:
            for future in futures:
                future.result()
        except Exception:
            pool.shutdown(cancel_futures=True)
            raise

    for page in failed:
        note = "using the PDF's own text" if page["fallback"].strip() else "SKIPPED, no text available"
        print(f"  WARNING: could not read {page['source']} page {page['page'] or '-'}: {note}", flush=True)
    return {p["key"]: clean(p["text"] if "text" in p else cache.get(p["key"], p["fallback"])) for p in pages}


def clean(text: str) -> str:
    """Remove what the chatbot must not repeat: default passwords, and addresses of the university's old website."""
    text = re.sub(r"(?i)(temporary|default|initial) password (is )?\S*\d\S*", r"\1 password [not shown]", text)
    return re.sub(r"(https?://)?(www\.)?uetpeshawar\.edu\.pk/downloads\.php", "https://www.uetpeshawar.edu.pk/downloads/", text)


def has_unclear_table(text: str) -> bool:
    """True if a table's rows have different cell counts, so values may sit under the wrong column."""
    for table in re.findall(r"(?:^[ \t]*\|.*\|[ \t]*$\n?)+", text, re.MULTILINE):
        if len({row.strip().count("|") for row in table.strip().splitlines()}) > 1:
            return True
    return False


def add_instalments(cell: str) -> str:
    """"46750 46750" -> "93,500 (instalments: 46,750 + 46,750)". Other cells stay as they are."""
    if not re.fullmatch(r"[\d,]+ [\d,]+", cell):
        return cell
    first, second = (int(part.replace(",", "")) for part in cell.split())
    return f"{first + second:,} (instalments: {first:,} + {second:,})"


def spell_out_wide_tables(text: str) -> str:
    """Rewrite wide tables as one "column: value" line per row.

    In a table with many columns the chatbot mixes up columns and rows, which gives wrong fees.
    Each line repeats the table title, so it is still clear when the table is split up.
    """
    def rewrite(match: re.Match) -> str:
        table = match.group(0)
        rows = [
            [" ".join(re.sub(r"<br\s*/?>|\\text|[*$^{}]", lambda m: " " if m[0][0] == "<" else "", cell).split())
             for cell in line.strip().strip("|").split("|")]
            for line in table.strip().splitlines()
        ]
        header, body = rows[0], rows[2:]
        if len(header) < 8 or any(len(row) != len(header) for row in rows):
            return table
        above = [line.strip("#* ") for line in text[:match.start()].splitlines() if line.strip()]
        title = next((line for line in reversed(above) if len(line) > 25), "")[:150]
        merged = []
        for row in body:
            if merged and not row[0] and "instalment" in " ".join(row).lower():
                # Second instalment of the program in the row above
                merged[-1] = [f"{old} {new}".strip() for old, new in zip(merged[-1], row)]
                continue
            # A merged cell (program, campus) is only written in its first row
            for i, cell in enumerate(row):
                if cell or not merged:
                    break
                row[i] = merged[-1][i]
            merged.append(row)
        lines = []
        for row in merged:
            if "instalment" in " ".join(row).lower():
                row = ["" if "instalment" in cell.lower() else add_instalments(cell) for cell in row]
            cells = "; ".join(f"{h}: {c}" for h, c in zip(header, row) if c)
            lines.append(f"- {title} - {cells}")
        return "\n".join(lines) + "\n"

    return re.sub(r"(?:^[ \t]*\|.*\|[ \t]*$\n?)+", rewrite, text, flags=re.MULTILINE)


def table_header(full: str, begin: int) -> str:
    """If a chunk starts inside a table, return the table's title and the header rows it is missing.

    Without the title, tables with the same columns (open merit and non-subsidized fees) look identical.
    """
    if not full[begin:].lstrip().startswith("|"):
        return ""
    before = full[:begin].splitlines()
    rows = []
    while before and before[-1].strip().startswith("|"):
        rows.insert(0, before.pop())
    title = [line for line in before[-8:] if line.strip()][-3:]
    return "\n".join(line[:200] for line in title) + "\n\n" + "".join(row + "\n" for row in rows[:2])


def make_chunks(pages: list[dict], texts: dict[str, str]) -> list[dict]:
    """Split each file as one text, so a section that continues on the next page stays together."""
    chunks = []
    for source, url in dict.fromkeys((p["source"], p["url"]) for p in pages):
        document = [p for p in pages if (p["source"], p["url"]) == (source, url)]
        length = sum(len(texts[p["key"]]) for p in document)
        # Long website documents get larger chunks: the free tier embeds only 1000 chunks per day
        size, overlap = (6000, 300) if "date" in document[0] and length > 15_000 else (2000, 300)
        if source.startswith("Faculty profiles"):
            size = 3000
        splitter = RecursiveCharacterTextSplitter(chunk_size=size, chunk_overlap=overlap, add_start_index=True)
        full, starts = "", []
        for page in document:
            text = texts[page["key"]]
            starts.append((len(full), page["page"], has_unclear_table(text)))
            full += spell_out_wide_tables(text) + "\n\n"
        for doc in splitter.create_documents([full]):
            begin = doc.metadata["start_index"]
            end = begin + len(doc.page_content)
            first = max(i for i, s in enumerate(starts) if s[0] <= begin)
            covered = [s for i, s in enumerate(starts) if i >= first and s[0] < end]
            header = table_header(full, begin)
            chunks.append({
                "text": header + doc.page_content, "source": source, "url": url, "date": document[0].get("date"),
                # Where each page starts inside this text, so answers can name the exact page
                "pages": [[max(0, s[0] - begin + len(header)) if i else 0, s[1]] for i, s in enumerate(covered)],
                "unclear_table": any(s[2] for s in covered),
            })
    return chunks


def main() -> None:
    get_client()  # fail early if the API key is missing
    pages = load_pages() + load_website_pages()
    if not pages:
        raise SetupError(f"No PDFs or images found in {DATA_DIR}")
    chunks = make_chunks(pages, read_all(pages))
    if not chunks:
        raise SetupError(f"No readable text found in {DATA_DIR}")
    vectors = embed_chunks(chunks)
    save_index(chunks, vectors)
    print(f"Saved {len(chunks)} chunks to {INDEX_DIR}")


if __name__ == "__main__":
    try:
        main()
    except SetupError as e:
        raise SystemExit(f"Error: {e}")
    except errors.APIError as e:
        raise SystemExit(f"Gemini error {e.code}: {e.message}\nRun this again later, finished pages are saved.")
