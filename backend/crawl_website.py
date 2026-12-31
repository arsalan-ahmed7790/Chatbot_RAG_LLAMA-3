"""Download the public information on uetpeshawar.edu.pk into data_website/.

Run this, then create_embeddings.py, whenever the website has news the chatbot should know.
Files that were already downloaded are not downloaded again.
"""
import hashlib
import json
import re
import time
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from html import unescape
from html.parser import HTMLParser

from rag import WEBSITE_DIR, WEBSITE_FILE

SITE = "https://www.uetpeshawar.edu.pk"
HOSTS = {"www.uetpeshawar.edu.pk", "uetpeshawar.edu.pk"}
USER_AGENT = "Mozilla/5.0 (compatible; UET-prospectus-chatbot)"
NOTICE_DAYS = 365  # older notices have expired dates and would only confuse the answers
FILES_DIR = WEBSITE_DIR / "files"

# Pages that came with the website's theme, and pages without information of their own
DEMO_PAGES = re.compile(
    r"^(home-\d.*|info-box.*|instructors?(-.*)?|pricing-table.*|testimonial.*|sample.*|research-\d|events?(-.*)?"
    r"|section-title|post-list|counter|image-text-box|logo-slider|product-slider|test-notice-board|contact-1|gallery"
    r"|student-notice-board|why-choose-us|conferences|seniority-list.*|alumni-association-elections.*)$"
)
# Disciplinary and court matters of named people, staff selection lists, and paperwork for suppliers
SKIP_NOTICES = re.compile(
    r"show.?cause|show notice|court notice|merit list|result sheet|tender|invitation for (bids|proposals)"
    r"|g\.?p\.?\s*fund|performance evaluation|provincial allowances|newsletter", re.I)
# Blank forms (the page that links to them stays), CVs, books, and outdated or duplicate documents
SKIP_FILES = re.compile(
    r"\bforms?\b|performa|proforma|certificate|undertaking|\bbond\b|lease|surety|survey|rubrics|template|question paper"
    r"|medical|school dues|house subsidy|bill|answer.?book|vpn|azure|classroom|msle|skilling|naeem|e-?mail|_form|-form"
    r"|dpgs|syllabus-2007|syllabus-revised-2014|careerroadmap|annual report 2021|basic electrical|electromagnetic"
    r"|ordinance|ordiance|cyber crime|emotional intelligence"  # replaced by later acts, or slides
    r"|committee(?! heads)"  # notifications whose members and terms ended years ago
    r"|statutes 2016"  # 157 MB of scanned pages
    r"|external examiner|seniority|agreement|constitution|report-of-defence|result-sheet|cb-5", re.I)
VAGUE_TITLES = re.compile(r"^(\W*\w+ campus|scheme of studies|view / download|(pdf )?download( pdf)?|\(at annexure d\)|)$", re.I)


class TextParser(HTMLParser):
    """Visible text of a page, one block per line. Links to files and portals keep their address."""
    SKIP = {"script", "style", "noscript", "header", "footer", "nav", "svg", "form", "iframe"}
    BLOCK = {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "br", "table"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.skipping, self.link, self.in_cell = [], [], None, False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skipping.append(tag)
        elif tag in ("td", "th"):
            self.in_cell = True
        elif tag in self.BLOCK:
            self.parts.append("\n" if tag == "tr" or not self.in_cell else " ")
        elif tag == "a":
            href = urllib.parse.urljoin(SITE, dict(attrs).get("href") or "")
            is_file = re.search(r"\.(pdf|docx?|xlsx?)$", href, re.I)
            other_site = href.startswith("http") and urllib.parse.urlsplit(href).hostname not in HOSTS
            self.link = href if is_file or other_site else None

    def handle_endtag(self, tag):
        if self.skipping and tag == self.skipping[-1]:
            self.skipping.pop()
        elif tag in ("td", "th"):
            self.in_cell = False
            self.parts.append(" | ")  # keeps a table row on one line
        elif tag in self.BLOCK:
            self.parts.append("\n" if tag in ("tr", "table") or not self.in_cell else " ")
        elif tag == "a" and self.link:
            if not self.skipping and "".join(self.parts[-1:]).strip() != self.link:
                self.parts.append(f" ({self.link}) ")
            self.link = None

    def handle_data(self, data):
        if not self.skipping:
            self.parts.append(" ".join(data.split("\n")) if self.in_cell else data)


def html_lines(html: str) -> list[str]:
    parser = TextParser()
    parser.feed(html)
    lines = (" ".join(line.split()) for line in "".join(parser.parts).replace("\u200b", "").splitlines())
    return [line for line in lines if line]


def download(url: str) -> bytes:
    request = urllib.request.Request(
        urllib.parse.quote(url, safe=":/%?=&(),"), headers={"User-Agent": USER_AGENT})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return response.read()
        except OSError:
            if attempt == 2:
                raise
            time.sleep(3)


def fetch_all(kind: str, fields: str) -> list[dict]:
    items, page = [], 1
    while True:
        batch = json.loads(download(f"{SITE}/wp-json/wp/v2/{kind}?per_page=20&page={page}&_fields={fields}"))
        items += batch
        if len(batch) < 20:
            return items
        page += 1


def title_of(item: dict) -> str:
    return " ".join(unescape(item["title"]["rendered"]).split())


def read_pages(pages: list[dict]) -> list[dict]:
    lines = {p["link"]: html_lines(p["content"]["rendered"]) for p in pages}
    # Menus are repeated on many pages. Phone numbers and addresses are repeated too, but useful.
    count = Counter(line for page in lines.values() for line in set(page) if not re.search(r"\d|@", line))
    documents = []
    for p in pages:
        text = "\n".join(line for line in lines[p["link"]] if count[line] < 6)
        if len(text) > 80:
            documents.append({"source": f"{title_of(p)} (web page)", "url": p["link"], "date": p["modified"][:10], "text": text})
    return documents


def read_faculty() -> dict:
    urls = []
    for number in (1, 2):
        sitemap = download(f"{SITE}/lp_instructor-sitemap{number}.xml").decode()
        urls += [u for u in re.findall(r"<loc>([^<]+)", sitemap) if not u.rstrip("/").endswith(("/instructor", "/instructors"))]

    def read(url):
        try:
            lines = html_lines(download(url).decode("utf-8", "replace"))[1:]  # the first line is the browser title
        except OSError as e:
            print(f"  WARNING: skipped {url}: {e}", flush=True)
            return ""
        lines = [line for line in lines if line != "UET Peshawar" and not re.fullmatch(r"(Email|Publications):?\s*[-–]?", line)]
        if len(lines) < 2:
            return ""
        # Name, position and contact lines stay whole. Long biographies are cut after a sentence.
        lines = [line if len(line) < 1200 else line[:1200].rsplit(". ", 1)[0] + "." for line in lines]
        return "## " + "\n".join(lines)

    with ThreadPoolExecutor(4) as pool:
        profiles = dict.fromkeys(text for text in pool.map(read, urls) if text)
    print(f"{len(profiles)} faculty profiles", flush=True)
    return {"source": "Faculty profiles (web pages)", "url": f"{SITE}/faculty-staff/", "date": date.today().isoformat(),
            "text": "\n\n".join(profiles)}


def files_on_pages(pages: list[dict]) -> list[dict]:
    files = {}
    for p in pages:
        links = re.findall(r'<a[^>]+href=["\']([^"\']+\.pdf)["\'][^>]*>(.*?)</a>', p["content"]["rendered"], re.S | re.I)
        for href, label in links:
            url = urllib.parse.urljoin(SITE, unescape(href))
            name = urllib.parse.unquote(url.rsplit("/", 1)[-1])[:-4]
            label = " ".join(unescape(re.sub(r"<[^>]+>", " ", label)).split())
            if urllib.parse.urlsplit(url).hostname not in HOSTS or SKIP_FILES.search(f"{label} {name}"):
                continue
            words = re.sub(r"[-_\s]+", " ", name).strip()
            if VAGUE_TITLES.match(label):
                label = f"{label.strip('* ')} - {words}" if re.search("scheme", label, re.I) else words
            uploaded = re.search(r"/uploads/(\d{4})/(\d\d)/", url)
            files.setdefault(url, {
                "source": label[:120], "url": url, "date": "-".join(uploaded.groups()) if uploaded else "", "file": url})
    return list(files.values())


def read_notices(posts: list[dict]) -> list[dict]:
    oldest = (date.today() - timedelta(days=NOTICE_DAYS)).isoformat()
    documents = []
    for p in posts:
        title = title_of(p)
        if p["date"] < oldest or SKIP_NOTICES.search(title):
            continue
        html = p["content"]["rendered"]
        notice = {"source": f"Notice: {title}", "url": p["link"], "date": p["date"][:10]}
        body = "\n".join(line for line in html_lines(html) if ".pdf" not in line.lower())
        documents.append({**notice, "text": f"{title}\n{body}"})
        for href in dict.fromkeys(re.findall(r'(?:src|href|data)=["\']([^"\']+\.(?:pdf|jpe?g|png|webp))["\']', html, re.I)):
            url = urllib.parse.urljoin(SITE, unescape(href))
            if urllib.parse.urlsplit(url).hostname in HOSTS:
                documents.append({**notice, "file": url})
    return documents


def save_files(documents: list[dict]) -> list[dict]:
    """Download the files. Leaves out files that fail, and copies of the same file."""
    FILES_DIR.mkdir(parents=True, exist_ok=True)

    def save(document):
        url = document["file"]
        path = FILES_DIR / (hashlib.sha256(url.encode()).hexdigest()[:20] + "." + url.rsplit(".", 1)[-1].lower())
        try:
            if not path.exists():
                data = download(url)
                partial = path.with_suffix(".part")
                partial.write_bytes(data)
                partial.replace(path)
        except OSError as e:
            print(f"  WARNING: skipped {url}: {e}", flush=True)
            return None
        return {**document, "file": path.name}

    with ThreadPoolExecutor(4) as pool:
        saved = [d for d in pool.map(save, documents) if d]
    unique = {hashlib.sha256((FILES_DIR / d["file"]).read_bytes()).digest(): d for d in reversed(saved)}
    return list(reversed(unique.values()))


def main() -> None:
    pages = [p for p in fetch_all("pages", "slug,link,title,content,modified") if not DEMO_PAGES.match(p["slug"])]
    posts = fetch_all("posts", "link,title,content,date")
    print(f"{len(pages)} pages, {len(posts)} notices on the website", flush=True)
    notices = read_notices(posts)
    documents = read_pages(pages) + [read_faculty()] + [d for d in notices if "text" in d]
    documents += save_files([d for d in notices if "file" in d] + files_on_pages(pages))
    WEBSITE_FILE.write_text(json.dumps(documents, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Saved {len(documents)} documents to {WEBSITE_FILE}")


if __name__ == "__main__":
    main()
