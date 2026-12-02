import re
import requests

from bs4 import BeautifulSoup

try:
    from .config import CHUNK_SIZE, CHUNK_OVERLAP
    from .text_processor import normalize_unicode_text, _split_unicode_sentences
except ImportError:
    from config import CHUNK_SIZE, CHUNK_OVERLAP
    from text_processor import normalize_unicode_text, _split_unicode_sentences


def clean_text(text, preserve_newlines: bool = False):
    """Normalize Unicode safely while preserving emojis, symbols, and all scripts."""
    return normalize_unicode_text(text, preserve_newlines=preserve_newlines)


USER_AGENT = (
    "AdaptiveRAG-HallucinationDetector/6.0 "
    "(https://github.com/soham-codex-0601/VectorRAG)"
)


def _fetch_wikipedia_extract(url: str) -> str:
    try:
        from urllib.parse import unquote, urlparse
        parsed = urlparse(url)
        if "wikipedia.org" not in (parsed.netloc or "").lower() or "/wiki/" not in parsed.path:
            return ""
        title = unquote(parsed.path.split("/wiki/", 1)[1]).replace("_", " ").strip()
        if not title:
            return ""
        resp = requests.get(
            f"https://{parsed.netloc}/w/api.php",
            params={
                "action": "query",
                "prop": "extracts",
                "explaintext": 1,
                "redirects": 1,
                "titles": title,
                "format": "json",
            },
            headers={"User-Agent": USER_AGENT},
            timeout=15,
        )
        if resp.status_code != 200:
            return ""
        pages = resp.json().get("query", {}).get("pages", {})
        for page in pages.values():
            extract = page.get("extract", "")
            if extract and len(extract.split()) >= 20:
                return clean_text(extract, preserve_newlines=True)
    except Exception:
        pass
    return ""


def fetch_webpage(url):

    try:
        response = requests.get(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept-Language": "en-US,en;q=0.9",
            },
            timeout=15
        )

        response.raise_for_status()

        return response.text

    except Exception as e:

        print(
            "Page download error:",
            url,
            e
        )

        return ""


def process_url(url):

    wiki_text = _fetch_wikipedia_extract(url)
    if wiki_text:
        return chunk_text(wiki_text)

    html = fetch_webpage(
        url
    )

    if not html:

        return []

    text = extract_main_text(
        html
    )

    if not text:

        return []

    return chunk_text(
        text
    )


def extract_main_text(html):

    if not html:
        return ""

    soup = BeautifulSoup(
        html,
        "lxml"
    )

    # Remove unnecessary elements
    for tag in soup([
        "script",
        "style",
        "noscript",
        "svg",
        "nav",
        "footer",
        "header",
        "form",
        "aside"
    ]):

        tag.decompose()

    # Prefer article/main
    main = (
        soup.find("article")
        or soup.find("main")
        or soup.body
    )

    if not main:
        return ""

    paragraphs = []
    for elem in main.find_all(["h1", "h2", "h3", "p", "li", "td", "th"]):
        txt = clean_text(elem.get_text(" ", strip=True), preserve_newlines=False)
        if txt:
            paragraphs.append(txt)

    if paragraphs:
        return "\n".join(paragraphs)

    text = main.get_text(
        "\n",
        strip=True
    )

    return clean_text(text, preserve_newlines=True)


def chunk_text(
    text,
    chunk_size=CHUNK_SIZE,
    overlap=CHUNK_OVERLAP
):

    text = clean_text(text, preserve_newlines=True)

    if not text:
        return []

    if overlap >= chunk_size:

        raise ValueError(
            "Overlap must be smaller "
            "than chunk size."
        )

    # =========================================================
    # NEW: SPLIT BY NEWLINES FIRST (Preserves Bullet Points)
    # =========================================================
    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]

    chunks = []
    current_chunk = ""
    current_word_count = 0
    max_words = int(chunk_size / 6)  # Rough estimate of words in a chunk

    for paragraph in paragraphs:
        p_words = len(paragraph.split())

        if p_words > max_words:
            # If a single paragraph is too big, save current and split it
            if current_chunk:
                chunks.append(current_chunk.strip())
                current_chunk = ""
                current_word_count = 0
            
            # Split the long paragraph by period
            sentences = re.split(r'(?<=[.!?])\s+', paragraph)
            for sentence in sentences:
                s_words = len(sentence.split())
                if current_word_count + s_words > max_words:
                    if current_chunk:
                        chunks.append(current_chunk.strip())
                    current_chunk = sentence
                    current_word_count = s_words
                else:
                    current_chunk += " " + sentence
                    current_word_count += s_words
            continue

        # Add paragraph to current chunk
        if current_word_count + p_words > max_words:
            chunks.append(current_chunk.strip())
            current_chunk = paragraph
            current_word_count = p_words
        else:
            current_chunk += " " + paragraph
            current_word_count += p_words

    if current_chunk:
        chunks.append(current_chunk.strip())

    # =========================================================
    # ADD OVERLAP
    # =========================================================
    final_chunks = []
    for i, chunk in enumerate(chunks):
        if i > 0 and overlap > 0:
            prev_chunk = chunks[i-1]
            # Add the tail of the previous chunk to the start of the current one
            overlap_text = prev_chunk[-overlap:]
            final_chunks.append((overlap_text + " " + chunk).strip())
        else:
            final_chunks.append(chunk)

    return final_chunks