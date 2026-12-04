from urllib.parse import urlparse


# =========================================================
# TRUSTED DOMAINS
# =========================================================

TRUSTED_DOMAINS = {
    # Very High Trust (Official / Government / Medical / Space / Standards)
    "nasa.gov": 1.00,
    "science.nasa.gov": 1.00,
    "solarsystem.nasa.gov": 1.00,
    "jpl.nasa.gov": 1.00,
    "who.int": 1.00,
    "un.org": 1.00,
    "unesco.org": 0.98,
    "worldbank.org": 1.00,
    "imf.org": 1.00,
    "oecd.org": 0.96,
    "europa.eu": 0.96,
    "esa.int": 1.00,
    "noaa.gov": 1.00,
    "usgs.gov": 1.00,
    "nist.gov": 0.98,
    "loc.gov": 0.98,
    "cdc.gov": 1.00,
    "fda.gov": 1.00,
    "nih.gov": 1.00,
    "medlineplus.gov": 0.98,
    "cancer.gov": 0.98,
    "ncbi.nlm.nih.gov": 1.00,
    "pubmed.ncbi.nlm.nih.gov": 1.00,
    "nhs.uk": 0.95,
    "isro.gov.in": 0.98,
    "rbi.org.in": 0.96,
    "gov": 1.00,

    # High Trust (Peer-reviewed / Scientific / Medical / Technical Standards)
    "nature.com": 0.92,
    "science.org": 0.92,
    "sciencedirect.com": 0.90,
    "springer.com": 0.90,
    "wiley.com": 0.88,
    "oup.com": 0.90,
    "cambridge.org": 0.90,
    "thelancet.com": 0.92,
    "nejm.org": 0.92,
    "jamanetwork.com": 0.92,
    "bmj.com": 0.90,
    "cell.com": 0.92,
    "pnas.org": 0.92,
    "plos.org": 0.88,
    "jstor.org": 0.88,
    "semanticscholar.org": 0.86,
    "mayoclinic.org": 0.90,
    "clevelandclinic.org": 0.88,
    "hopkinsmedicine.org": 0.90,
    "ieee.org": 0.90,
    "acm.org": 0.90,
    "arxiv.org": 0.88,
    "edu": 0.88,
    "python.org": 0.90,
    "docs.python.org": 0.92,
    "developer.mozilla.org": 0.90,
    "w3.org": 0.90,
    "ietf.org": 0.90,
    "rfc-editor.org": 0.90,

    # Official Tech / Cloud / AI / Developer Docs (cited by ChatGPT & Gemini)
    "openai.com": 0.84,
    "ai.google": 0.84,
    "ai.google.dev": 0.86,
    "deepmind.google": 0.84,
    "blog.google": 0.82,
    "cloud.google.com": 0.85,
    "support.google.com": 0.82,
    "anthropic.com": 0.84,
    "microsoft.com": 0.82,
    "learn.microsoft.com": 0.86,
    "aws.amazon.com": 0.85,
    "ibm.com": 0.80,
    "developer.apple.com": 0.86,
    "developer.android.com": 0.86,
    "kubernetes.io": 0.86,
    "docker.com": 0.84,
    "react.dev": 0.86,
    "nodejs.org": 0.86,
    "typescriptlang.org": 0.86,
    "rust-lang.org": 0.86,
    "go.dev": 0.86,
    "pytorch.org": 0.86,
    "tensorflow.org": 0.86,
    "huggingface.co": 0.82,
    "scikit-learn.org": 0.86,
    "numpy.org": 0.86,
    "pandas.pydata.org": 0.86,
    "fastapi.tiangolo.com": 0.86,
    "qdrant.tech": 0.84,
    "linux.org": 0.82,
    "kernel.org": 0.88,
    "apache.org": 0.85,
    "github.com": 0.74,
    "stackoverflow.com": 0.72,

    # Reference / Data / Reputable Knowledge & News (cited by ChatGPT & Gemini)
    "britannica.com": 0.86,
    "wikipedia.org": 0.78,
    "plato.stanford.edu": 0.90,
    "merriam-webster.com": 0.82,
    "khanacademy.org": 0.84,
    "nationalgeographic.com": 0.84,
    "smithsonianmag.com": 0.84,
    "ourworldindata.org": 0.88,
    "pewresearch.org": 0.86,
    "investopedia.com": 0.80,
    "wolfram.com": 0.86,
    "reuters.com": 0.85,
    "apnews.com": 0.85,
    "bbc.com": 0.82,
    "bbc.co.uk": 0.82,
    "npr.org": 0.82,
    "pbs.org": 0.82,
    "theguardian.com": 0.80,
    "nytimes.com": 0.80,
    "washingtonpost.com": 0.80,
    "economist.com": 0.82,
    "bloomberg.com": 0.80,
    "cnbc.com": 0.78,
    "time.com": 0.78,
    "dw.com": 0.80,
    "thehindu.com": 0.80,
    "indianexpress.com": 0.78,
}

# Low-quality / social / SEO-spam domains excluded from evidence verification
BLOCKED_DOMAINS = {
    "pinterest.com",
    "quora.com",
    "reddit.com",
    "facebook.com",
    "instagram.com",
    "tiktok.com",
    "x.com",
    "twitter.com",
    "youtube.com",
    "linkedin.com",
    "medium.com",
}

# Strict trusted-only web scraping: untrusted/unknown domains score 0.0
DEFAULT_WEB_TRUST_SCORE = 0.0


def get_domain(url: str) -> str:
    if not url:
        return ""
    try:
        parsed = urlparse(url)
        domain = parsed.netloc.lower()
        if domain.startswith("www."):
            domain = domain[4:]
        return domain
    except Exception:
        return ""


def _is_blocked(domain: str) -> bool:
    for blocked in BLOCKED_DOMAINS:
        if domain == blocked or domain.endswith("." + blocked):
            return True
    return False


def get_trust_score(url: str) -> float:
    domain = get_domain(url)
    if not domain or _is_blocked(domain):
        return 0.0

    if domain in TRUSTED_DOMAINS:
        return TRUSTED_DOMAINS[domain]

    for trusted_domain, score in TRUSTED_DOMAINS.items():
        if trusted_domain in ("gov", "edu"):
            continue
        if domain.endswith("." + trusted_domain):
            return score

    if domain.endswith((".gov", ".gov.in", ".gov.uk", ".gov.au", ".gov.ca")) or ".gov." in domain:
        return 1.00
    if domain.endswith(".int"):
        return 0.95
    if domain.endswith((".edu", ".ac.in", ".edu.in", ".ac.uk", ".edu.au")):
        return 0.88
    if domain.endswith(".org"):
        return 0.70

    return DEFAULT_WEB_TRUST_SCORE


def is_trusted(url: str) -> bool:
    return get_trust_score(url) >= 0.50


def get_source_type(url: str) -> str:
    domain = get_domain(url)
    if not domain:
        return "unknown"

    if domain == "wikipedia.org" or domain.endswith(".wikipedia.org"):
        return "wikipedia"

    if domain.endswith((".gov", ".gov.in", ".gov.uk", ".gov.au", ".gov.ca")) or ".gov." in domain:
        return "government"

    if domain.endswith((".edu", ".ac.in", ".edu.in", ".ac.uk", ".edu.au")):
        return "academic"

    if domain.endswith(".int") or any(
        domain == d or domain.endswith("." + d)
        for d in ("nasa.gov", "who.int", "un.org", "esa.int", "noaa.gov", "usgs.gov", "cdc.gov", "nih.gov", "europa.eu", "oecd.org")
    ):
        return "official"

    if any(
        domain == d or domain.endswith("." + d)
        for d in (
            "nature.com", "science.org", "sciencedirect.com", "springer.com", "wiley.com",
            "oup.com", "cambridge.org", "thelancet.com", "nejm.org", "jamanetwork.com",
            "bmj.com", "cell.com", "pnas.org", "plos.org", "ieee.org", "acm.org", "arxiv.org",
            "mayoclinic.org", "clevelandclinic.org", "hopkinsmedicine.org",
        )
    ):
        return "research"

    if any(
        domain == d or domain.endswith("." + d)
        for d in (
            "britannica.com", "merriam-webster.com", "docs.python.org", "developer.mozilla.org",
            "w3.org", "learn.microsoft.com", "ai.google.dev", "docs.aws.amazon.com",
            "ourworldindata.org", "pewresearch.org", "khanacademy.org",
        )
    ):
        return "reference"

    if any(
        domain == d or domain.endswith("." + d)
        for d in (
            "reuters.com", "apnews.com", "bbc.com", "bbc.co.uk", "npr.org", "pbs.org",
            "theguardian.com", "nytimes.com", "washingtonpost.com", "economist.com",
            "bloomberg.com", "cnbc.com", "dw.com", "thehindu.com", "indianexpress.com",
        )
    ):
        return "news"

    return "web_search"
