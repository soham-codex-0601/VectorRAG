from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from typing import List, Optional, Dict, Any

import base64
import re
import time
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from bs4 import BeautifulSoup

from urllib.parse import quote, urlparse, parse_qs, unquote

from sentence_transformers import SentenceTransformer

from qdrant_client import QdrantClient

from qdrant_client.models import (
    Distance,
    VectorParams,
    PointStruct,
    Filter,
    FieldCondition,
    MatchValue,
    MatchAny,
    PayloadSchemaType
)

try:
    from .verifier import verify_claim_against_evidence
    from .config import (
        QDRANT_URL,
        QDRANT_COLLECTION,
        EMBEDDING_MODEL,
        TOP_K_QDRANT,
        MAX_WEB_RESULTS,
        MIN_TRUST_SCORE,
        CHUNK_SIZE,
        CHUNK_OVERLAP,
        MAX_CLAIMS_TO_VERIFY,
        RANDOM_CLAIM_SAMPLING,
        MAX_FINAL_EVIDENCE,
    )
    from .text_processor import (
        normalize_unicode_text,
        strip_markdown_formatting,
        sanitize_search_query,
        extract_claims_from_response,
        extract_claim_keywords,
    )
    from .trusted_sources import (
        get_domain as ts_get_domain,
        get_trust_score as ts_get_trust_score,
        get_source_type as ts_get_source_type,
        is_trusted as ts_is_trusted,
    )
except ImportError:
    from verifier import verify_claim_against_evidence
    from config import (
        QDRANT_URL,
        QDRANT_COLLECTION,
        EMBEDDING_MODEL,
        TOP_K_QDRANT,
        MAX_WEB_RESULTS,
        MIN_TRUST_SCORE,
        CHUNK_SIZE,
        CHUNK_OVERLAP,
        MAX_CLAIMS_TO_VERIFY,
        RANDOM_CLAIM_SAMPLING,
        MAX_FINAL_EVIDENCE,
    )
    from text_processor import (
        normalize_unicode_text,
        strip_markdown_formatting,
        sanitize_search_query,
        extract_claims_from_response,
        extract_claim_keywords,
    )
    from trusted_sources import (
        get_domain as ts_get_domain,
        get_trust_score as ts_get_trust_score,
        get_source_type as ts_get_source_type,
        is_trusted as ts_is_trusted,
    )

# ============================================================
# HTTP SESSION WITH POOLING & RETRIES + TTL CACHES
# ============================================================

def _build_http_session() -> requests.Session:
    session = requests.Session()
    retry = Retry(
        total=2,
        backoff_factor=0.35,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "POST"],
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=20, pool_maxsize=20)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


http_session = _build_http_session()

CACHE_TTL_SECONDS = 1800
_CACHE_LOCK = threading.Lock()
_SEARCH_CACHE: Dict[str, Any] = {}
_PAGE_CACHE: Dict[str, Any] = {}
_CLAIM_CACHE: Dict[str, Any] = {}
_INDEXED_URLS_CACHE: set = set()


def _cache_get(store: Dict[str, Any], key: str):
    now = time.time()
    with _CACHE_LOCK:
        entry = store.get(key)
        if not entry:
            return None
        ts, val = entry
        if now - ts > CACHE_TTL_SECONDS:
            store.pop(key, None)
            return None
        return val


def _cache_set(store: Dict[str, Any], key: str, value: Any, max_entries: int = 500):
    now = time.time()
    with _CACHE_LOCK:
        if len(store) >= max_entries:
            oldest_key = min(store.keys(), key=lambda k: store[k][0])
            store.pop(oldest_key, None)
        store[key] = (now, value)


# ============================================================
# APPLICATION
# ============================================================

app = FastAPI(

    title=
        "Adaptive RAG AI Hallucination Detector",

    version=
        "6.0"
)


# ============================================================
# CORS
# ============================================================

app.add_middleware(

    CORSMiddleware,

    allow_origins=["*"],

    allow_credentials=True,

    allow_methods=["*"],

    allow_headers=["*"]
)


# ============================================================
# CONFIGURATION
# ============================================================

QDRANT_COLLECTION_NAME = (
    QDRANT_COLLECTION
)

EMBEDDING_MODEL_NAME = (
    EMBEDDING_MODEL
)

TOP_K = TOP_K_QDRANT

WEB_RESULTS = MAX_WEB_RESULTS


# ============================================================
# CHUNKING CONFIGURATION
# ============================================================

MIN_CHUNK_WORDS = 40

MAX_CHUNK_WORDS = 150

MAX_COMBINED_WORDS = 150

# ============================================================
# TRUST LEVELS
# ============================================================

TRUST_LEVELS = {

    "very_high": 1.00,

    "high": 0.95,

    "medium": 0.85,

    "reference": 0.75

}


# ============================================================
# VERY HIGH TRUST DOMAINS
# ============================================================

VERY_HIGH_TRUST_DOMAINS = [
    "nasa.gov",
    "science.nasa.gov",
    "solarsystem.nasa.gov",
    "jpl.nasa.gov",
    "who.int",
    "un.org",
    "worldbank.org",
    "imf.org",
    "gov.in",
    "nic.in",
    "gov.uk",
    "gov",
    "pubmed.ncbi.nlm.nih.gov",
    "ncbi.nlm.nih.gov",
    "esa.int",  # European Space Agency
    "noaa.gov", # NOAA
    "usgs.gov", # US Geological Survey
]


# ============================================================
# HIGH TRUST DOMAINS
# ============================================================

HIGH_TRUST_DOMAINS = [

    "nature.com",

    "science.org",

    "sciencedirect.com",

    "ieee.org",

    "acm.org"

]


# ============================================================
# MEDIUM TRUST DOMAINS
# ============================================================

MEDIUM_TRUST_DOMAINS = [

    "edu",

    "ac.in",

    "edu.in"

]


# ============================================================
# REFERENCE DOMAINS
# ============================================================

REFERENCE_DOMAINS = [

    "wikipedia.org",

    "britannica.com"

]


# ============================================================
# REQUEST MODEL
# ============================================================

class AnalyzeRequest(BaseModel):

    answer: str

    platform: str = "Unknown"

    website: str = ""

    url: str = ""

# ============================================================
# SOURCE CLASS
# ============================================================

class Source:

    def __init__(

        self,

        title,

        url,

        snippet,

        source_type="web"

    ):

        self.title = title

        self.url = url

        self.snippet = snippet

        self.source_type = source_type


# ============================================================
# LOAD EMBEDDING MODEL
# ============================================================

print("=" * 60)

print("LOADING EMBEDDING MODEL")

print("=" * 60)

print(
    "Model:",
    EMBEDDING_MODEL_NAME
)

embedding_model = SentenceTransformer(

    EMBEDDING_MODEL_NAME

)

print(
    "Embedding model loaded."
)

print("=" * 60)


# ============================================================
# CONNECT TO QDRANT
# ============================================================

print("Connecting to Qdrant...")

def get_qdrant_client():
    """Attempt to connect to Qdrant with fallback options."""
    
    # First try: Use the URL from .env
    try:
        client = QdrantClient(url=QDRANT_URL)
        # Test connection
        client.get_collections()
        print(f"Connected to Qdrant at {QDRANT_URL}")
        return client
    except Exception as e:
        print(f"Connection to {QDRANT_URL} failed: {e}")
    
    # Second try: Use localhost
    try:
        client = QdrantClient(host="127.0.0.1", port=6333)
        client.get_collections()
        print("Connected to Qdrant at 127.0.0.1:6333")
        return client
    except Exception as e:
        print(f"Connection to 127.0.0.1:6333 failed: {e}")
    
    # Third try: Use localhost with default port
    try:
        client = QdrantClient(host="localhost", port=6333)
        client.get_collections()
        print("Connected to Qdrant at localhost:6333")
        return client
    except Exception as e:
        print(f"All connection attempts failed: {e}")
        raise RuntimeError(
            "Could not connect to Qdrant. "
            "Please make sure Qdrant is running with: docker-compose up -d"
        )

qdrant = get_qdrant_client()

# ============================================================
# INITIALIZE QDRANT
# ============================================================

def initialize_qdrant():
    vector_size = embedding_model.get_sentence_embedding_dimension()  # Fixed method name
    collections = qdrant.get_collections()
    collection_names = [collection.name for collection in collections.collections]

    if QDRANT_COLLECTION_NAME not in collection_names:
        qdrant.create_collection(
            collection_name=QDRANT_COLLECTION_NAME,
            vectors_config=VectorParams(
                size=vector_size,
                distance=Distance.COSINE
            )
        )
        print("Created Qdrant collection:", QDRANT_COLLECTION_NAME)
    else:
        print("Collection already exists:", QDRANT_COLLECTION_NAME)

    try:
        qdrant.create_payload_index(
            collection_name=QDRANT_COLLECTION_NAME,
            field_name="url",
            field_schema=PayloadSchemaType.KEYWORD
        )
        print("URL payload index ready.")
    except Exception:
        print("URL payload index already exists.")

# ============================================================
# INITIALIZE
# ============================================================

initialize_qdrant()


# ============================================================
# CLEAN TEXT
# ============================================================

def clean_text(text, preserve_newlines: bool = False):
    """Normalize Unicode safely while preserving emojis, symbols, scripts, and formatting."""
    return normalize_unicode_text(text, preserve_newlines=preserve_newlines)


def embed_texts_batch(texts: List[str]) -> List[List[float]]:
    vectors = embedding_model.encode(
        texts,
        normalize_embeddings=True,
        show_progress_bar=False
    )
    return vectors.tolist()

# ============================================================
# NORMALIZE URL
# ============================================================

def normalize_url(url):

    if not url:

        return ""

    url = str(url).strip()

    url = url.rstrip("/")

    return url


# ============================================================
# GET DOMAIN
# ============================================================

def get_domain(url):

    try:

        hostname = urlparse(
            url
        ).hostname

        if not hostname:

            return ""

        return hostname.lower()

    except Exception:

        return ""


# ============================================================
# SOURCE TRUST
# ============================================================

def get_source_trust(url):
    weight = ts_get_trust_score(url)
    if weight <= 0.0:
        return (None, 0.0)
    if weight >= 0.90:
        return ("very_high", weight)
    if weight >= 0.78:
        return ("high", weight)
    if weight >= 0.65:
        return ("reference", weight)
    return ("medium", weight)


def is_trusted_domain(url):
    return ts_is_trusted(url)


# ============================================================
# CLAIM EXTRACTION
# ============================================================

def extract_claims(answer: str):
    """Extract claims from ALL chunks across the entire generated response."""
    extracted = extract_claims_from_response(
        answer,
        max_claims=MAX_CLAIMS_TO_VERIFY,
        randomize_selection=RANDOM_CLAIM_SAMPLING,
    )
    return [item["claim"] for item in extracted["claims"]]


# ============================================================
# CLAIM COMPLEXITY
# ============================================================

def determine_complexity(claim):

    words = claim.split()

    score = 0


    if len(words) > 25:

        score += 2


    complex_terms = [

        "why",

        "impact",

        "effect",

        "compare",

        "comparison",

        "relationship",

        "historical",

        "economic",

        "scientific",

        "research",

        "study",

        "cause",

        "result",

        "evidence",

        "according",

        "percentage",

        "statistics"

    ]


    lower_claim = claim.lower()


    for term in complex_terms:

        if term in lower_claim:

            score += 1


    if score >= 3:

        return "complex"


    return "simple"


# ============================================================
# WEB SEARCH
# ============================================================

def _unwrap_search_url(href: str) -> str:
    if not href:
        return ""
    raw = str(href).strip()
    if raw.startswith("//"):
        raw = "https:" + raw
    try:
        parsed = urlparse(raw)
        qs = parse_qs(parsed.query)
        if "uddg" in qs and qs["uddg"]:
            return unquote(qs["uddg"][0])
        if "bing.com" in (parsed.netloc or "").lower() and parsed.path.startswith("/ck/a") and "u" in qs and qs["u"]:
            u_val = qs["u"][0]
            if u_val.startswith("a1"):
                b64 = u_val[2:]
                b64 += "=" * (-len(b64) % 4)
                decoded = base64.urlsafe_b64decode(b64).decode("utf-8", errors="ignore")
                if decoded.startswith("http"):
                    return decoded
    except Exception:
        pass
    return raw


_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/134.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def _search_ddg_html_or_lite(query: str) -> List[Source]:
    found: List[Source] = []
    endpoints = [
        ("https://html.duckduckgo.com/html/", "GET", ".result", ".result__a", ".result__snippet"),
        ("https://lite.duckduckgo.com/lite/", "POST", "a.result-link", None, None),
    ]
    for url, method, block_sel, link_sel, snip_sel in endpoints:
        try:
            headers = {**_BROWSER_HEADERS, "Referer": "https://duckduckgo.com/"}
            resp = (
                requests.get(url, params={"q": query}, headers=headers, timeout=(4, 6))
                if method == "GET"
                else requests.post(url, data={"q": query}, headers=headers, timeout=(4, 6))
            )
            if resp.status_code != 200:
                continue
            soup = BeautifulSoup(resp.text, "html.parser")
            if link_sel:
                for res in soup.select(block_sel)[: WEB_RESULTS * 2]:
                    link = res.select_one(link_sel)
                    if not link:
                        continue
                    href = _unwrap_search_url(link.get("href", ""))
                    if href.startswith("http"):
                        snip_el = res.select_one(snip_sel)
                        found.append(Source(
                            title=link.get_text(" ", strip=True),
                            url=normalize_url(href),
                            snippet=snip_el.get_text(" ", strip=True) if snip_el else "",
                            source_type="web_search",
                        ))
            else:
                snippets = [s.get_text(" ", strip=True) for s in soup.select(".result-snippet")]
                for idx, link in enumerate(soup.select(block_sel)[: WEB_RESULTS * 2]):
                    href = _unwrap_search_url(link.get("href", ""))
                    if href.startswith("http"):
                        found.append(Source(
                            title=link.get_text(" ", strip=True),
                            url=normalize_url(href),
                            snippet=snippets[idx] if idx < len(snippets) else "",
                            source_type="web_search",
                        ))
            if found:
                return found
        except Exception as e:
            print("DuckDuckGo search error:", e)
    return found


def _search_bing(query: str) -> List[Source]:
    found: List[Source] = []
    try:
        headers = {**_BROWSER_HEADERS, "Referer": "https://www.bing.com/"}
        resp = requests.get(
            "https://www.bing.com/search",
            params={"q": query, "setlang": "en"},
            headers=headers,
            timeout=(4, 6),
        )
        if resp.status_code != 200:
            return found
        soup = BeautifulSoup(resp.text, "html.parser")
        for res in soup.select("li.b_algo")[: WEB_RESULTS * 2]:
            link = res.select_one("h2 a")
            if not link:
                continue
            href = _unwrap_search_url(link.get("href", ""))
            if href.startswith("http"):
                snip_el = res.select_one(".b_caption p") or res.select_one("p")
                found.append(Source(
                    title=link.get_text(" ", strip=True),
                    url=normalize_url(href),
                    snippet=snip_el.get_text(" ", strip=True) if snip_el else "",
                    source_type="web_search",
                ))
    except Exception as e:
        print("Bing search error:", e)
    return found


def search_web(query):
    clean_query = sanitize_search_query(query)
    if not clean_query:
        return []

    sources = _search_ddg_html_or_lite(clean_query)
    if not sources:
        sources = _search_bing(clean_query)

    # If general search returns too few trusted domains, add one clean Britannica query without breaking OR syntax
    trusted_hits = [s for s in sources if is_trusted_domain(s.url)]
    if len(trusted_hits) < 2:
        short_q = " ".join(clean_query.split()[:8])
        extra = _search_ddg_html_or_lite(f"{short_q} site:britannica.com") or _search_bing(f"{short_q} site:britannica.com")
        sources.extend(extra)

    return sources


# ============================================================
# WIKIPEDIA SEARCH
# ============================================================

def search_wikipedia(query):

    sources = []
    clean_query = sanitize_search_query(query, max_chars=140)
    if not clean_query:
        return sources

    url = (
        "https://en.wikipedia.org/w/api.php"
    )

    params = {
        "action": "query",
        "list": "search",
        "srsearch": clean_query,
        "format": "json",
        "utf8": 1,
        "srlimit": 5
    }


    try:

        response = http_session.get(

            url,

            params=params,

            timeout=8,

            headers={

                "User-Agent":
                    "AdaptiveRAG-HallucinationDetector/6.0"

            }

        )


        data = response.json()


        results = (

            data

            .get(
                "query",
                {}
            )

            .get(
                "search",
                []
            )

        )


        for item in results:

            title = item[
                "title"
            ]


            page_url = (

                "https://en.wikipedia.org/wiki/"

                +

                quote(

                    title.replace(
                        " ",
                        "_"
                    )

                )

            )


            snippet = BeautifulSoup(

                item.get(
                    "snippet",
                    ""
                ),

                "html.parser"

            ).get_text(
                " "
            )


            sources.append(

                Source(

                    title=
                        "Wikipedia - "
                        + title,

                    url=
                        normalize_url(
                            page_url
                        ),

                    snippet=
                        snippet,

                    source_type=
                        "wikipedia"

                )

            )


    except Exception as e:

        print(

            "Wikipedia error:",

            e

        )


    return sources


# ============================================================
# DEDUPLICATE SOURCES
# ============================================================

def deduplicate_sources(sources):

    unique = {}


    for source in sources:

        url = normalize_url(
            source.url
        )


        if not url:

            continue


        if url not in unique:

            unique[url] = source


    return list(
        unique.values()
    )


# ============================================================
# RANK SOURCES
# ============================================================

def rank_sources(sources):

    ranked = []


    for source in sources:

        trust_level, trust_weight = (

            get_source_trust(
                source.url
            )

        )


        if trust_level is None:

            continue


        ranked.append({

            "source":
                source,

            "trust_level":
                trust_level,

            "trust_weight":
                trust_weight

        })


    ranked.sort(

        key=lambda item:
            item[
                "trust_weight"
            ],

        reverse=True

    )


    return [

        item["source"]

        for item
        in ranked

    ]


# ============================================================
# RETRIEVE SOURCES
# ============================================================

def retrieve_sources(
    claim,
    complexity
):
    cache_key = sanitize_search_query(claim, max_chars=180).lower()
    cached = _cache_get(_SEARCH_CACHE, cache_key)
    if cached is not None:
        return cached

    # Run DuckDuckGo and Wikipedia searches concurrently for this query
    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_web = pool.submit(search_web, claim)
        fut_wiki = pool.submit(search_wikipedia, claim)
        web_sources = fut_web.result()
        wikipedia_sources = fut_wiki.result()

    trusted_web_sources = deduplicate_sources([
        source
        for source in web_sources
        if is_trusted_domain(source.url)
        and not re.search(r"/(?:ja-jp|de-de|pt-br|it-it|nl-nl|fr-fr|es-es|ko-kr|zh-cn)/", source.url.lower())
    ])

    # Cap per-domain duplicates (e.g. multiple support/dictionary pages) and balance with Wikipedia
    non_wiki = []
    domain_counts: Dict[str, int] = {}
    for s in rank_sources(trusted_web_sources):
        d = get_domain(s.url)
        if "wikipedia.org" in d:
            continue
        if domain_counts.get(d, 0) >= 2:
            continue
        domain_counts[d] = domain_counts.get(d, 0) + 1
        non_wiki.append(s)

    wiki_limit = 3 if non_wiki else 5
    all_sources = non_wiki[:7] + rank_sources(wikipedia_sources)[:wiki_limit]
    all_sources = deduplicate_sources(all_sources)
    ranked_sources = rank_sources(all_sources)[:10]
    _cache_set(_SEARCH_CACHE, cache_key, ranked_sources)
    return ranked_sources


# ============================================================
# FETCH WEB PAGE
# ============================================================

def _fetch_wikipedia_extract(url: str) -> str:
    try:
        parsed = urlparse(url)
        if "wikipedia.org" not in (parsed.netloc or "").lower() or "/wiki/" not in parsed.path:
            return ""
        title = unquote(parsed.path.split("/wiki/", 1)[1]).replace("_", " ").strip()
        if not title:
            return ""
        resp = http_session.get(
            f"https://{parsed.netloc}/w/api.php",
            params={
                "action": "query",
                "prop": "extracts",
                "explaintext": 1,
                "redirects": 1,
                "titles": title,
                "format": "json",
            },
            headers={
                "User-Agent": "AdaptiveRAG-HallucinationDetector/6.0 (https://github.com/soham-codex-0601/VectorRAG)"
            },
            timeout=10,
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


_SKIP_EXTS = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".zip", ".rar", ".png", ".jpg", ".jpeg", ".gif", ".mp3", ".mp4")
_INFERENCE_LOCK = threading.Lock()


def fetch_webpage(url):
    cached = _cache_get(_PAGE_CACHE, url)
    if cached is not None:
        return cached

    if urlparse(url).path.lower().endswith(_SKIP_EXTS):
        return ""

    try:
        wiki_text = _fetch_wikipedia_extract(url)
        if wiki_text:
            _cache_set(_PAGE_CACHE, url, wiki_text)
            return wiki_text

        with requests.get(
            url,
            timeout=(4, 6),
            headers=_BROWSER_HEADERS,
            stream=True,
        ) as response:
            if response.status_code != 200:
                return ""
            ctype = (response.headers.get("Content-Type") or "").lower()
            if ctype and not any(t in ctype for t in ("text/html", "application/xhtml", "text/plain")):
                return ""
            raw_chunks = []
            total_bytes = 0
            for chunk in response.iter_content(chunk_size=16384):
                if chunk:
                    raw_chunks.append(chunk)
                    total_bytes += len(chunk)
                    if total_bytes >= 512000:
                        break
            encoding = response.encoding or "utf-8"
            html_text = b"".join(raw_chunks).decode(encoding, errors="ignore")

        soup = BeautifulSoup(html_text, "html.parser")

        for tag in soup([
            "script", "style", "nav", "footer", "header", "aside", "form", "noscript", "svg"
        ]):
            tag.decompose()

        content_root = soup.find("article") or soup.find("main") or soup.body or soup
        paragraphs = []
        for elem in content_root.find_all(["h1", "h2", "h3", "p", "li", "td", "th"]):
            text = clean_text(elem.get_text(" ", strip=True), preserve_newlines=False)
            if text and len(text.split()) >= 4:
                paragraphs.append(text)

        if not paragraphs:
            text = content_root.get_text("\n", strip=True)
            result_text = clean_text(text, preserve_newlines=True)
        else:
            result_text = "\n".join(paragraphs)

        if len(result_text.split()) < 15:
            meta = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", attrs={"property": "og:description"})
            if meta and meta.get("content"):
                result_text = (result_text + "\n" + clean_text(meta["content"], preserve_newlines=False)).strip()

        if result_text:
            _cache_set(_PAGE_CACHE, url, result_text)
        return result_text


    except Exception as e:

        print(

            "Page fetch error:",

            e

        )

        return ""


# ============================================================
# CREATE CHUNKS
# ============================================================

def create_chunks(text):

    if not text:

        return []


    # --------------------------------------------------------
    # SPLIT INTO PARAGRAPHS
    # --------------------------------------------------------

    paragraphs = [

        clean_text(
            paragraph
        )

        for paragraph
        in text.split("\n")

        if clean_text(
            paragraph
        )

    ]


    chunks = []

    current_chunk = []

    current_words = 0


    # --------------------------------------------------------
    # BUILD CHUNKS
    # --------------------------------------------------------

    for paragraph in paragraphs:

        words = paragraph.split()

        word_count = len(words)


        # ----------------------------------------------------
        # LARGE PARAGRAPH
        # ----------------------------------------------------

        if word_count > MAX_CHUNK_WORDS:

            if current_chunk:

                chunks.append(

                    " ".join(
                        current_chunk
                    )

                )

                current_chunk = []

                current_words = 0


            start = 0


            while start < word_count:

                end = min(

                    start
                    + MAX_CHUNK_WORDS,

                    word_count

                )


                piece = " ".join(

                    words[start:end]

                )


                if len(
                    piece.split()
                ) >= MIN_CHUNK_WORDS:

                    chunks.append(
                        piece
                    )


                start = end


            continue


        # ----------------------------------------------------
        # ADD TO CURRENT CHUNK
        # ----------------------------------------------------

        if (

            current_words
            + word_count

            <= MAX_CHUNK_WORDS

        ):

            current_chunk.append(
                paragraph
            )

            current_words += word_count


        else:

            if current_chunk:

                chunks.append(

                    " ".join(
                        current_chunk
                    )

                )


            current_chunk = [
                paragraph
            ]

            current_words = word_count


    # --------------------------------------------------------
    # REMAINING CHUNK
    # --------------------------------------------------------

    if current_chunk:

        chunks.append(

            " ".join(
                current_chunk
            )

        )


    # --------------------------------------------------------
    # REMOVE SMALL CHUNKS
    # --------------------------------------------------------

    final_chunks = [
        chunk
        for chunk in chunks
        if len(chunk.split()) >= MIN_CHUNK_WORDS
    ]

    if not final_chunks and chunks:
        final_chunks = [
            chunk
            for chunk in chunks
            if len(chunk.split()) >= 10
        ]

    return final_chunks


# ============================================================
# CHECK WHETHER URL ALREADY EXISTS
# ============================================================

def url_already_indexed(url):

    normalized_url = normalize_url(
        url
    )


    try:

        result = qdrant.scroll(

            collection_name=
                QDRANT_COLLECTION_NAME,

            scroll_filter=Filter(

                must=[

                    FieldCondition(

                        key="url",

                        match=MatchValue(

                            value=
                                normalized_url

                        )

                    )

                ]

            ),

            limit=1,

            with_payload=False,

            with_vectors=False

        )


        points = result[0]


        return len(points) > 0


    except Exception as e:

        print(

            "URL lookup error:",

            e

        )

        return False


# ============================================================
# STORE DOCUMENT IN QDRANT
# ============================================================

def store_document(
    source,
    text
):

    normalized_url = normalize_url(
        source.url
    )


    # --------------------------------------------------------
    # DUPLICATE CHECK
    # --------------------------------------------------------

    if url_already_indexed(
        normalized_url
    ):

        print(

            "Already indexed:",

            normalized_url

        )

        return 0


    # --------------------------------------------------------
    # CREATE CHUNKS
    # --------------------------------------------------------

    chunks = create_chunks(
        text
    )


    if not chunks:

        print(

            "No useful chunks:",

            normalized_url

        )

        return 0


    print(

        f"Creating {len(chunks)} chunks..."

    )


    # --------------------------------------------------------
    # CREATE EMBEDDINGS
    # --------------------------------------------------------

    vectors = embedding_model.encode(

        chunks,

        normalize_embeddings=True,

        show_progress_bar=False

    )


    # --------------------------------------------------------
    # TRUST
    # --------------------------------------------------------

    trust_level, trust_weight = (

        get_source_trust(
            normalized_url
        )

    )


    # --------------------------------------------------------
    # CREATE POINTS
    # --------------------------------------------------------

    points = []


    for index, chunk in enumerate(
        chunks
    ):

        point_id = str(
            uuid.uuid4()
        )


        points.append(

            PointStruct(

                id=point_id,

                vector=
                    vectors[index].tolist(),

                payload={

                    "text":
                        chunk,

                    "title":
                        source.title,

                    "url":
                        normalized_url,

                    "source_type":
                        source.source_type,

                    "domain":
                        get_domain(
                            normalized_url
                        ),

                    "trust_score":
                        trust_weight,

                    "trust_weight":
                        trust_weight,

                    "trust_level":
                        trust_level
                        or "unknown",

                    "indexed_at":
                        datetime.utcnow()
                        .isoformat()

                }

            )

        )


    # --------------------------------------------------------
    # INSERT INTO QDRANT
    # --------------------------------------------------------

    qdrant.upsert(

        collection_name=
            QDRANT_COLLECTION_NAME,

        points=points

    )


    return len(points)


# ============================================================
# INDEX SOURCES
# ============================================================

def index_sources(sources):
    """
    Parallel webpage fetching + single batched embedding & Qdrant upsert
    for all unindexed sources.
    """
    pending_sources = []
    seen_urls = set()

    for source in sources:
        normalized_url = normalize_url(source.url)
        if not normalized_url or normalized_url in seen_urls:
            continue
        seen_urls.add(normalized_url)

        with _CACHE_LOCK:
            already_cached = normalized_url in _INDEXED_URLS_CACHE
        if already_cached or url_already_indexed(normalized_url):
            with _CACHE_LOCK:
                _INDEXED_URLS_CACHE.add(normalized_url)
            continue
        pending_sources.append((source, normalized_url))

    if not pending_sources:
        return 0

    # Cap per-request scraping so multi-claim answers never stall on dozens of slow URLs
    pending_sources = pending_sources[:15]

    def _fetch_and_chunk(pair):
        src, norm_url = pair
        page_text = fetch_webpage(norm_url)
        if not page_text:
            snippet_text = clean_text(getattr(src, "snippet", ""), preserve_newlines=False)
            if len(snippet_text.split()) >= 10:
                page_text = snippet_text
            else:
                return None
        chunks = create_chunks(page_text)
        if not chunks:
            return None
        return (src, norm_url, chunks)

    fetched_items = []
    pool = ThreadPoolExecutor(max_workers=min(8, len(pending_sources)))
    try:
        futures = [pool.submit(_fetch_and_chunk, pair) for pair in pending_sources]
        for fut in as_completed(futures, timeout=20):
            try:
                res = fut.result()
                if res is not None:
                    fetched_items.append(res)
            except Exception:
                pass
    except Exception as e:
        print("Batch page fetch timeout/warning:", e)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    if not fetched_items:
        return 0

    flat_chunks = []
    meta_records = []
    for src, norm_url, chunks in fetched_items:
        trust_level, trust_weight = get_source_trust(norm_url)
        domain = get_domain(norm_url)
        now_iso = datetime.utcnow().isoformat()
        for ch in chunks:
            flat_chunks.append(ch)
            meta_records.append((src, norm_url, trust_level, trust_weight, domain, now_iso, ch))

    vectors = embedding_model.encode(
        flat_chunks,
        normalize_embeddings=True,
        show_progress_bar=False,
    )

    points = []
    for idx, (src, norm_url, trust_level, trust_weight, domain, now_iso, ch) in enumerate(meta_records):
        points.append(
            PointStruct(
                id=str(uuid.uuid4()),
                vector=vectors[idx].tolist(),
                payload={
                    "text": ch,
                    "title": src.title,
                    "url": norm_url,
                    "source_type": src.source_type,
                    "domain": domain,
                    "trust_score": trust_weight,
                    "trust_weight": trust_weight,
                    "trust_level": trust_level or "unknown",
                    "indexed_at": now_iso,
                },
            )
        )

    if points:
        qdrant.upsert(collection_name=QDRANT_COLLECTION_NAME, points=points)
        with _CACHE_LOCK:
            for _, norm_url, _ in fetched_items:
                _INDEXED_URLS_CACHE.add(norm_url)

    print(f"Batch indexed {len(points)} chunks across {len(fetched_items)} sources.")
    return len(points)


# ============================================================
# RETRIEVE EVIDENCE FROM QDRANT
# ============================================================

def retrieve_evidence(
    claim,
    top_k=TOP_K,
    allowed_urls: Optional[List[str]] = None,
    query_vector: Optional[List[float]] = None,
):

    # --------------------------------------------------------
    # CREATE CLAIM EMBEDDING (unless pre-batched)
    # --------------------------------------------------------

    if query_vector is None:
        query_vector = embedding_model.encode(
            claim,
            normalize_embeddings=True
        ).tolist()


    # --------------------------------------------------------
    # QDRANT SEARCH (Scoped to retrieved sources first!)
    # --------------------------------------------------------

    results = []
    normalized_allowed = [
        normalize_url(u) for u in (allowed_urls or []) if normalize_url(u)
    ]

    if normalized_allowed:
        try:
            results = (
                qdrant.query_points(
                    collection_name=QDRANT_COLLECTION_NAME,
                    query=query_vector,
                    query_filter=Filter(
                        must=[
                            FieldCondition(
                                key="url",
                                match=MatchAny(any=normalized_allowed),
                            )
                        ]
                    ),
                    limit=top_k * 4,
                    with_payload=True,
                ).points
            )
        except Exception as e:
            print("Scoped Qdrant search warning:", e)
            results = []

    if len(results) < 2:
        try:
            fallback_results = (
                qdrant.query_points(
                    collection_name=QDRANT_COLLECTION_NAME,
                    query=query_vector,
                    limit=top_k * 3,
                    with_payload=True,
                ).points
            )
            seen_ids = {getattr(r, "id", None) for r in results}
            for r in fallback_results:
                if getattr(r, "id", None) not in seen_ids:
                    results.append(r)
        except Exception as e:
            print("Qdrant search error:", e)
            if not results:
                return []


    evidence = []


    # --------------------------------------------------------
    # PROCESS RESULTS
    # --------------------------------------------------------

    for result in results:

        payload = (

            result.payload

            or {}

        )


        semantic_score = float(result.score)
        if semantic_score < 0.25:
            continue


        trust_weight = float(

            payload.get(

                "trust_weight",

                0.5

            )

        )


        trust_level = payload.get(

            "trust_level",

            "unknown"

        )


        # ----------------------------------------------------
        # COMBINED SCORE
        # ----------------------------------------------------

        combined_score = (

            semantic_score
            * trust_weight

        )


        evidence.append({

            "cosine_similarity":
                round(semantic_score, 4),

            "semantic_score":

                round(

                    semantic_score,

                    4

                ),

            "trust_score":
                round(trust_weight, 4),

            "trust_weight":

                round(

                    trust_weight,

                    2

                ),

            "combined_score":

                round(

                    combined_score,

                    4

                ),

            "trust_level":

                trust_level,

            "text":

                payload.get(

                    "text",

                    ""

                ),

            "title":

                payload.get(

                    "title",

                    ""

                ),

            "url":

                payload.get(

                    "url",

                    ""

                ),

            "source_type":

                payload.get(

                    "source_type",

                    "web"

                )

        })


    # --------------------------------------------------------
    # SORT BY COMBINED SCORE
    # --------------------------------------------------------

    evidence.sort(

        key=lambda item:

            item[
                "combined_score"
            ],

        reverse=True

    )


    # --------------------------------------------------------
    # SOURCE DIVERSITY
    #
    # Up to 2 best chunks per URL so authoritative articles
    # can supply the exact matching passage.
    # --------------------------------------------------------

    selected = []

    url_counts: Dict[str, int] = {}

    for item in evidence:

        url = item["url"]

        if not url:

            continue

        if url_counts.get(url, 0) >= 2:

            continue

        selected.append(
            item
        )

        url_counts[url] = url_counts.get(url, 0) + 1

        if len(selected) >= top_k:

            break

    return selected


# ============================================================
# GROUP EVIDENCE BY SOURCE
# ============================================================

def group_evidence_by_source(
    evidence
):

    grouped = {}


    for item in evidence:

        url = item["url"]


        if not url:

            continue


        if url not in grouped:

            grouped[url] = {

                "title":
                    item["title"],

                "url":
                    url,

                "trust_level":
                    item["trust_level"],

                "trust_weight":
                    item["trust_weight"],

                "best_score":
                    item["combined_score"],

                "chunks": []

            }


        grouped[url][
            "chunks"
        ].append({

            "text":
                item["text"],

            "semantic_score":
                item[
                    "semantic_score"
                ],

            "combined_score":
                item[
                    "combined_score"
                ]

        })


        if (

            item["combined_score"]

            >

            grouped[url][
                "best_score"
            ]

        ):

            grouped[url][
                "best_score"
            ] = item[
                "combined_score"
            ]


    sources = list(
        grouped.values()
    )


    sources.sort(

        key=lambda source:

            source[
                "best_score"
            ],

        reverse=True

    )


    return sources


# ============================================================
# SOURCE AGREEMENT
# ============================================================

def calculate_source_agreement(
    source_groups
):

    if not source_groups:

        return 0.0


    source_count = len(
        source_groups
    )


    total_weight = sum(

        source[
            "trust_weight"
        ]

        for source
        in source_groups

    )


    average_trust = (

        total_weight
        /
        source_count

    )


    if source_count >= 3:

        diversity_score = 1.0

    elif source_count == 2:

        diversity_score = 0.75

    else:

        diversity_score = 0.50


    agreement = (

        average_trust
        *
        diversity_score

    )


    return round(

        agreement,

        4

    )


# ============================================================
# CONVERT SOURCE OBJECTS TO JSON
# ============================================================

def source_to_dict(source):

    trust_level, trust_weight = (

        get_source_trust(
            source.url
        )

    )


    return {

        "title":
            source.title,

        "url":
            source.url,

        "snippet":
            source.snippet,

        "source_type":
            source.source_type,

        "trust_level":
            trust_level,

        "trust_weight":
            trust_weight

    }


# ============================================================
# VERIFY CLAIM
# ============================================================

def _build_contextual_query(
    claim_text: str,
    context_keywords: Optional[List[str]] = None,
) -> str:
    stripped = re.sub(r"^\s*(?:no|yes)[,!\s]+", "", claim_text, flags=re.IGNORECASE)
    stripped = re.sub(r"\b(?:is|are|was|were)\s+not\b", "", stripped, flags=re.IGNORECASE)
    base_query = sanitize_search_query(stripped or claim_text, max_chars=140)
    if not context_keywords:
        return base_query

    low_words = set(base_query.lower().split())
    has_pronoun = any(w in low_words for w in ("it", "its", "they", "their", "this", "these", "that", "those", "he", "she"))
    has_top_topic = any(kw.lower() in base_query.lower() for kw in context_keywords[:2])
    if has_pronoun or len(low_words) < 7 or not has_top_topic:
        extras = [
            kw for kw in context_keywords[:4]
            if kw.lower() not in base_query.lower()
        ]
        if extras:
            return sanitize_search_query(f"{base_query} {' '.join(extras[:2])}", max_chars=180)
    return base_query


def _claim_cache_key(verif_claim: str) -> str:
    return " ".join(verif_claim.lower().split())


def verify_claim(
    claim,
    context_keywords: Optional[List[str]] = None,
    claim_meta: Optional[Dict[str, Any]] = None,
    search_cache: Optional[Dict[str, List[Any]]] = None,
    session_urls: Optional[List[str]] = None,
    prefetched_sources: Optional[List[Any]] = None,
    precomputed_vector: Optional[List[float]] = None,
    skip_index: bool = False,
):
    display_claim = claim
    verif_claim = (
        claim_meta.get("verification_text")
        if claim_meta and claim_meta.get("verification_text")
        else (strip_markdown_formatting(claim) or claim)
    )
    claim_keywords = (
        claim_meta.get("claim_keywords")
        if claim_meta and claim_meta.get("claim_keywords")
        else extract_claim_keywords(verif_claim)
    )
    needs_context = bool(claim_meta.get("needs_context", False)) if claim_meta else False

    cache_key = _claim_cache_key(verif_claim)
    cached_result = _cache_get(_CLAIM_CACHE, cache_key)
    if cached_result is not None:
        cloned = dict(cached_result)
        cloned["claim"] = display_claim
        cloned["chunk_index"] = claim_meta.get("chunk_index", 0) if claim_meta else 0
        cloned["total_chunks"] = claim_meta.get("total_chunks", 1) if claim_meta else 1
        cloned["section_title"] = claim_meta.get("section_title", "") if claim_meta else ""
        cloned["matched_keywords"] = claim_meta.get("matched_keywords", []) if claim_meta else []
        cloned["prev_sentence"] = claim_meta.get("prev_sentence", "") if claim_meta else ""
        cloned["next_sentence"] = claim_meta.get("next_sentence", "") if claim_meta else ""
        cloned["cache_hit"] = True
        return cloned

    complexity = determine_complexity(verif_claim)
    search_query = _build_contextual_query(verif_claim, context_keywords=context_keywords)

    if prefetched_sources is not None:
        sources = prefetched_sources
    elif search_cache is not None and search_query in search_cache:
        sources = search_cache[search_query]
    else:
        sources = retrieve_sources(search_query or verif_claim, complexity)
        if search_cache is not None:
            search_cache[search_query] = sources

    newly_indexed_chunks = 0 if skip_index else index_sources(sources)

    allowed_urls = list(dict.fromkeys(
        [normalize_url(s.url) for s in sources if getattr(s, "url", None)]
        + [normalize_url(u) for u in (session_urls or []) if u]
    ))
    if session_urls is not None:
        for s in sources:
            u = normalize_url(getattr(s, "url", ""))
            if u and u not in session_urls:
                session_urls.append(u)

    evidence = retrieve_evidence(
        verif_claim,
        TOP_K,
        allowed_urls=allowed_urls,
        query_vector=precomputed_vector,
    )

    source_groups = group_evidence_by_source(evidence)
    source_agreement = calculate_source_agreement(source_groups)

    best_score = 0.0
    if evidence:
        best_score = max(item["semantic_score"] for item in evidence)

    with _INFERENCE_LOCK:
        nli_result = verify_claim_against_evidence(
            verif_claim,
            evidence,
            embed_fn=embed_texts_batch,
            claim_keywords=claim_keywords,
            needs_context=needs_context,
        )

    status = nli_result["verdict"]
    verification_status = nli_result.get("verification_status", "UNVERIFIED")
    indexed_chunks = len(evidence)

    if status == "SUPPORTED":
        confidence = round(nli_result["entailment"] * 100, 2)
    elif status == "CONTRADICTED":
        confidence = round(nli_result["contradiction"] * 100, 2)
    elif status == "PARTIALLY SUPPORTED":
        confidence = round(max(nli_result["entailment"], nli_result["contradiction"]) * 100, 2)
    else:
        confidence = round((1 - nli_result["neutral"]) * 100, 2)

    evidence_for_response = []
    for item in evidence:
        evidence_for_response.append({
            "cosine_similarity": item.get("cosine_similarity", item["semantic_score"]),
            "semantic_score": item["semantic_score"],
            "trust_score": item.get("trust_score", item["trust_weight"]),
            "trust_weight": item["trust_weight"],
            "combined_score": item["combined_score"],
            "trust_level": item["trust_level"],
            "text": item["text"],
            "title": item["title"],
            "url": item["url"],
            "source_type": item["source_type"]
        })

    nli_evidence = nli_result.get("evidence_details", [])
    cosine_sim = nli_result.get("cosine_similarity", round(best_score, 4))

    result_obj = {
        "claim": display_claim,
        "contextualized_claim": verif_claim,
        "status": status,
        "verification_status": verification_status,
        "confidence": confidence,
        "similarity_score": round(cosine_sim, 4),
        "cosine_similarity": round(cosine_sim, 4),
        "avg_cosine_similarity": nli_result.get("avg_cosine_similarity", round(cosine_sim, 4)),
        "keyword_overlap": nli_result.get("keyword_overlap", 0.0),
        "lexical_overlap": nli_result.get("lexical_overlap", 0.0),
        "numeric_consistency": nli_result.get("numeric_consistency"),
        "numeric_conflict": nli_result.get("numeric_conflict", False),
        "hallucination_score": nli_result.get("hallucination_score", 50.0),
        "hallucination_level": nli_result.get("hallucination_level", "UNVERIFIED"),
        "evidence_reason": nli_result.get("evidence_reason", ""),
        "prev_sentence": claim_meta.get("prev_sentence", "") if claim_meta else "",
        "next_sentence": claim_meta.get("next_sentence", "") if claim_meta else "",
        "needs_context": needs_context,
        "chunk_index": claim_meta.get("chunk_index", 0) if claim_meta else 0,
        "total_chunks": claim_meta.get("total_chunks", 1) if claim_meta else 1,
        "section_title": claim_meta.get("section_title", "") if claim_meta else "",
        "importance_score": claim_meta.get("importance_score", 1.0) if claim_meta else 1.0,
        "matched_keywords": claim_meta.get("matched_keywords", []) if claim_meta else [],
        "claim_keywords": claim_keywords,
        "complexity": complexity,
        "indexed_chunks": indexed_chunks,
        "newly_indexed_chunks": newly_indexed_chunks,
        "evidence_count": len(evidence),
        "source_count": len(source_groups),
        "source_agreement": nli_result.get("source_agreement", source_agreement),
        "cache_hit": False,
        "nli": {
            "entailment": nli_result["entailment"],
            "contradiction": nli_result["contradiction"],
            "neutral": nli_result["neutral"],
            "verdict": nli_result["verdict"],
            "verification_status": verification_status,
            "evidence_used": nli_result.get("evidence_used", 0),
            "evidence_ignored": nli_result.get("evidence_ignored", 0)
        },
        "evidence": evidence_for_response,
        "nli_evidence": nli_evidence,
        "source_groups": source_groups,
        "sources": [source_to_dict(source) for source in sources]
    }

    _cache_set(_CLAIM_CACHE, cache_key, result_obj)
    return result_obj


# ============================================================
# ANALYZE ENDPOINT
# ============================================================

@app.post("/analyze")
def analyze_response(request: AnalyzeRequest):
    started_at = time.time()
    print("\n" + "=" * 70)
    print("ANALYZE REQUEST RECEIVED")
    print("=" * 70)
    print(f"Platform: {request.platform}")
    print(f"Website: {request.website}")
    print(f"Answer length: {len(request.answer)}")
    print("=" * 70)

    # Preserve Unicode, emojis, symbols, and line breaks for whole-content chunking
    answer = clean_text(request.answer, preserve_newlines=True)

    extracted = extract_claims_from_response(
        answer,
        max_claims=MAX_CLAIMS_TO_VERIFY,
        randomize_selection=RANDOM_CLAIM_SAMPLING,
    )
    chunks = extracted["chunks"]
    important_keywords = extracted["important_keywords"]
    claim_items = extracted["claims"]
    total_candidates = extracted["total_candidates"]

    print(f"\nWhole-content chunks: {len(chunks)}")
    print(f"Important keywords captured ({len(important_keywords)}): {important_keywords}")
    print(f"Selected {len(claim_items)}/{total_candidates} claims across whole content...")

    if not claim_items:
        return {
            "status": "NO_CLAIMS",
            "completion_status": "COMPLETE",
            "reliability": 0,
            "factual_accuracy": None,
            "evidence_confidence": 0.0,
            "source_reliability": 0.0,
            "verification_coverage": 0.0,
            "hallucination_rate": 0.0,
            "avg_cosine_similarity": 0.0,
            "total_chunks": len(chunks),
            "total_candidate_claims": total_candidates,
            "important_keywords": important_keywords,
            "total_claims": 0,
            "verified_claims": 0,
            "incorrect_claims": 0,
            "partially_correct_claims": 0,
            "unverified_claims": 0,
            "context_required_claims": 0,
            "supported_claims": 0,
            "contradicted_claims": 0,
            "partially_supported_claims": 0,
            "insufficient_evidence_claims": 0,
            "cache_hits": 0,
            "duration_ms": int((time.time() - started_at) * 1000),
            "claims": [],
            "sources": [],
            "platform": request.platform,
            "timestamp": datetime.utcnow().isoformat()
        }

    # --------------------------------------------------------
    # STAGE 1: CHECK CLAIM CACHE FIRST (Incremental/Duplicate speed-up)
    # --------------------------------------------------------
    results: List[Optional[Dict[str, Any]]] = [None] * len(claim_items)
    uncached_indices: List[int] = []
    cache_hits = 0

    for idx, item in enumerate(claim_items):
        verif_claim = item.get("verification_text") or strip_markdown_formatting(item["claim"]) or item["claim"]
        cached = _cache_get(_CLAIM_CACHE, _claim_cache_key(verif_claim))
        if cached is not None:
            cloned = dict(cached)
            cloned["claim"] = item["claim"]
            cloned["chunk_index"] = item.get("chunk_index", 0)
            cloned["total_chunks"] = item.get("total_chunks", 1)
            cloned["section_title"] = item.get("section_title", "")
            cloned["matched_keywords"] = item.get("matched_keywords", [])
            cloned["prev_sentence"] = item.get("prev_sentence", "")
            cloned["next_sentence"] = item.get("next_sentence", "")
            cloned["cache_hit"] = True
            results[idx] = cloned
            cache_hits += 1
        else:
            uncached_indices.append(idx)

    search_cache: Dict[str, List[Any]] = {}
    session_urls: List[str] = []

    if uncached_indices:
        # ----------------------------------------------------
        # STAGE 2: PARALLEL SEARCH FOR UNIQUE QUERIES + TOPIC
        # ----------------------------------------------------
        query_map: Dict[int, str] = {}
        unique_queries: List[str] = []

        for idx in uncached_indices:
            item = claim_items[idx]
            verif_claim = item.get("verification_text") or item["claim"]
            sq = _build_contextual_query(verif_claim, context_keywords=important_keywords) or verif_claim
            query_map[idx] = sq
            if sq not in unique_queries:
                unique_queries.append(sq)

        if important_keywords:
            topic_query = sanitize_search_query(" ".join(important_keywords[:6]), max_chars=140)
            if topic_query and topic_query not in unique_queries:
                unique_queries.append(topic_query)

        search_queries = unique_queries[:8]
        search_pool = ThreadPoolExecutor(max_workers=min(5, max(1, len(search_queries))))
        try:
            future_to_q = {search_pool.submit(retrieve_sources, q, "complex"): q for q in search_queries}
            for fut in as_completed(future_to_q, timeout=20):
                q = future_to_q[fut]
                try:
                    search_cache[q] = fut.result()
                except Exception as e:
                    print(f"Parallel search error for '{q[:40]}': {e}")
                    search_cache[q] = []
        except Exception as e:
            print("Parallel search timeout/warning:", e)
        finally:
            search_pool.shutdown(wait=False, cancel_futures=True)

        # Round-robin across claim queries so every claim gets trusted sources indexed
        all_batch_sources = []
        query_lists = [search_cache.get(q, []) for q in search_queries]
        max_len = max((len(lst) for lst in query_lists), default=0)
        for pos in range(max_len):
            for lst in query_lists:
                if pos < len(lst):
                    src = lst[pos]
                    u = normalize_url(getattr(src, "url", ""))
                    if u and u not in session_urls:
                        session_urls.append(u)
                    all_batch_sources.append(src)

        index_sources(all_batch_sources)

        # ----------------------------------------------------
        # STAGE 3: BATCH-EMBED UNCACHED CLAIMS ONCE
        # ----------------------------------------------------
        uncached_texts = [
            claim_items[idx].get("verification_text") or claim_items[idx]["claim"]
            for idx in uncached_indices
        ]
        batch_vectors = embed_texts_batch(uncached_texts)

        # ----------------------------------------------------
        # STAGE 4: VERIFY UNCACHED CLAIMS (Bounded Concurrency)
        # ----------------------------------------------------
        def _verify_one(pos: int, vec: List[float]):
            item = claim_items[pos]
            sq = query_map[pos]
            return pos, verify_claim(
                item["claim"],
                context_keywords=important_keywords,
                claim_meta=item,
                search_cache=search_cache,
                session_urls=list(session_urls),
                prefetched_sources=search_cache.get(sq, []),
                precomputed_vector=vec,
                skip_index=True,
            )

        with ThreadPoolExecutor(max_workers=min(4, max(1, len(uncached_indices)))) as pool:
            futures = [
                pool.submit(_verify_one, idx, vec)
                for idx, vec in zip(uncached_indices, batch_vectors)
            ]
            for fut in as_completed(futures):
                try:
                    pos, res = fut.result()
                    results[pos] = res
                except Exception as e:
                    print(f"Parallel verify warning: {e}")

        # Fill any unexpected error slot cleanly
        for idx in uncached_indices:
            if results[idx] is None:
                item = claim_items[idx]
                results[idx] = {
                    "claim": item["claim"],
                    "status": "ERROR",
                    "verification_status": "UNVERIFIED",
                    "confidence": 0,
                    "similarity_score": 0.0,
                    "cosine_similarity": 0.0,
                    "avg_cosine_similarity": 0.0,
                    "keyword_overlap": 0.0,
                    "lexical_overlap": 0.0,
                    "numeric_consistency": None,
                    "numeric_conflict": False,
                    "hallucination_score": 50.0,
                    "hallucination_level": "UNVERIFIED",
                    "evidence_reason": "Verification failed due to an internal error.",
                    "chunk_index": item.get("chunk_index", 0),
                    "total_chunks": item.get("total_chunks", 1),
                    "section_title": item.get("section_title", ""),
                    "matched_keywords": item.get("matched_keywords", []),
                    "claim_keywords": item.get("claim_keywords", []),
                    "complexity": determine_complexity(item["claim"]),
                    "indexed_chunks": 0,
                    "evidence_count": 0,
                    "source_count": 0,
                    "source_agreement": 0.0,
                    "cache_hit": False,
                    "nli": {
                        "entailment": 0.0,
                        "contradiction": 0.0,
                        "neutral": 1.0,
                        "verdict": "ERROR",
                        "verification_status": "UNVERIFIED",
                        "evidence_used": 0,
                        "evidence_ignored": 0
                    },
                    "evidence": [],
                    "nli_evidence": [],
                    "source_groups": [],
                    "sources": [],
                }

    final_results: List[Dict[str, Any]] = [r for r in results if r is not None]

    # --------------------------------------------------------
    # TRANSPARENT 4-DIMENSION SCORING BREAKDOWN
    # --------------------------------------------------------
    supported = sum(1 for r in final_results if r["status"] == "SUPPORTED")
    contradicted = sum(1 for r in final_results if r["status"] == "CONTRADICTED")
    partially_supported = sum(1 for r in final_results if r["status"] == "PARTIALLY SUPPORTED")
    insufficient = sum(1 for r in final_results if r["status"] == "INSUFFICIENT EVIDENCE")
    context_required = sum(1 for r in final_results if r.get("verification_status") == "CONTEXT REQUIRED")
    unverified_only = max(0, insufficient - context_required)
    total = len(final_results)

    verifiable_results = [
        r for r in final_results
        if r.get("status") in ("SUPPORTED", "PARTIALLY SUPPORTED", "CONTRADICTED")
    ]
    verification_coverage = round((len(verifiable_results) / total) * 100, 2) if total > 0 else 0.0

    # Factual accuracy uses ONLY verifiable claims weighted by importance (never treats unverified as wrong)
    if verifiable_results:
        weighted_sum = 0.0
        total_imp = 0.0
        for r in verifiable_results:
            imp = max(1.0, float(r.get("importance_score", 1.0)))
            total_imp += imp
            if r["status"] == "SUPPORTED":
                weighted_sum += imp * 1.0
            elif r["status"] == "PARTIALLY SUPPORTED":
                contra_val = float((r.get("nli") or {}).get("contradiction", 0.0))
                weighted_sum += imp * (0.75 if contra_val < 0.20 else 0.50)
        factual_accuracy = round((weighted_sum / total_imp) * 100, 2) if total_imp > 0 else 0.0
        reliability = factual_accuracy
        evidence_confidence = round(
            sum(float(r.get("confidence", 0.0)) for r in verifiable_results) / len(verifiable_results),
            2,
        )
        avg_hallucination = sum(float(r.get("hallucination_score", 0.0)) for r in verifiable_results) / len(verifiable_results)
    else:
        factual_accuracy = None
        reliability = 0.0
        evidence_confidence = 0.0
        avg_hallucination = 0.0

    avg_cosine = sum(float(r.get("cosine_similarity", 0.0)) for r in final_results) / total if total > 0 else 0.0

    source_map = {}
    trust_scores = []
    for result in final_results:
        for source in result.get("sources", []):
            url = source.get("url", "")
            if not url:
                continue
            if url not in source_map:
                source_map[url] = source
                if source.get("trust_weight") is not None:
                    trust_scores.append(float(source["trust_weight"]) * 100.0)

    all_sources = list(source_map.values())
    source_reliability = round(sum(trust_scores) / len(trust_scores), 2) if trust_scores else 0.0
    duration_ms = int((time.time() - started_at) * 1000)

    print("\n" + "=" * 70)
    print("ANALYSIS SUMMARY")
    print("=" * 70)
    print(f"Duration: {duration_ms} ms | Cache hits: {cache_hits}/{total}")
    print(f"Verified: {supported} | Partial: {partially_supported} | Incorrect: {contradicted} | Unverified: {unverified_only} | Context Required: {context_required}")
    print(f"Factual Accuracy: {factual_accuracy}% | Coverage: {verification_coverage}% | Source Reliability: {source_reliability}%")
    print("=" * 70)

    return {
        "status": "ANALYZED",
        "completion_status": "COMPLETE",
        "platform": request.platform,
        "website": request.website,
        "url": request.url,
        "timestamp": datetime.utcnow().isoformat(),
        "duration_ms": duration_ms,
        "cache_hits": cache_hits,
        "reliability": round(reliability, 2),
        "factual_accuracy": factual_accuracy,
        "evidence_confidence": evidence_confidence,
        "source_reliability": source_reliability,
        "verification_coverage": verification_coverage,
        "hallucination_rate": round(avg_hallucination, 2),
        "avg_cosine_similarity": round(avg_cosine, 4),
        "total_chunks": len(chunks),
        "total_candidate_claims": total_candidates,
        "important_keywords": important_keywords,
        "total_claims": total,
        "verified_claims": supported,
        "incorrect_claims": contradicted,
        "partially_correct_claims": partially_supported,
        "unverified_claims": unverified_only,
        "context_required_claims": context_required,
        "supported_claims": supported,
        "contradicted_claims": contradicted,
        "partially_supported_claims": partially_supported,
        "insufficient_evidence_claims": insufficient,
        "sources_found": len(all_sources),
        "claims": final_results,
        "sources": all_sources[:20]
    }

# ============================================================
# ROOT
# ============================================================

@app.get("/")
def root():

    return {

        "project":
            "Adaptive RAG AI Hallucination Detector",

        "version":
            "6.0",

        "status":
            "running",

        "rag":
            "enabled",

        "vector_database":
            "Qdrant",

        "collection":
            QDRANT_COLLECTION_NAME,

        "embedding_model":
            EMBEDDING_MODEL_NAME,

        "features": [

            "Web Search",

            "Trusted Source Filtering",

            "Web Page Extraction",

            "Paragraph Aware Chunking",

            "Local Embeddings",

            "Qdrant Vector Search",

            "Duplicate Prevention",

            "Source Trust Ranking",

            "Multi-Source Retrieval",

            "Source Diversity",

            "Source Agreement",

            "Semantic Relevance Filtering",

            "NLI Verification",

            "NLI Based Verdict"

        ]

    }


# ============================================================
# QDRANT STATUS
# ============================================================

@app.get("/qdrant-status")
def qdrant_status():

    try:

        collections = (

            qdrant
            .get_collections()

        )


        collection_names = [

            collection.name

            for collection
            in collections.collections

        ]


        return {

            "status":
                "connected",

            "collection":
                QDRANT_COLLECTION_NAME,

            "collections":
                collection_names

        }


    except Exception as e:

        return {

            "status":
                "error",

            "message":
                str(e)

        }


# ============================================================
# QDRANT INFO
# ============================================================

@app.get("/qdrant-info")
def qdrant_info():

    try:

        collection_info = (

            qdrant
            .get_collection(

                QDRANT_COLLECTION_NAME

            )

        )


        return {

            "collection":
                QDRANT_COLLECTION_NAME,

            "points_count":
                collection_info.points_count,

            "status":
                str(
                    collection_info.status
                )

        }


    except Exception as e:

        return {

            "status":
                "error",

            "message":
                str(e)

        }


# ============================================================
# RESET QDRANT
# ============================================================

@app.delete("/reset-qdrant")
def reset_qdrant():

    try:

        qdrant.delete_collection(

            QDRANT_COLLECTION_NAME

        )

        with _CACHE_LOCK:
            _INDEXED_URLS_CACHE.clear()
            _CLAIM_CACHE.clear()
            _SEARCH_CACHE.clear()
            _PAGE_CACHE.clear()

        initialize_qdrant()


        return {

            "status":
                "success",

            "message":
                "Qdrant collection reset successfully",

            "collection":
                QDRANT_COLLECTION_NAME

        }


    except Exception as e:

        return {

            "status":
                "error",

            "message":
                str(e)

        }