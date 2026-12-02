from urllib.parse import urlparse


# =========================================================
# TRUSTED DOMAINS
# =========================================================

TRUSTED_DOMAINS = {
    # Very High Trust (Official / Government / Medical / Space)
    "nasa.gov": 1.00,
    "science.nasa.gov": 1.00,
    "solarsystem.nasa.gov": 1.00,
    "jpl.nasa.gov": 1.00,
    "who.int": 1.00,
    "un.org": 1.00,
    "worldbank.org": 1.00,
    "imf.org": 1.00,
    "esa.int": 1.00,
    "noaa.gov": 1.00,
    "usgs.gov": 1.00,
    "cdc.gov": 1.00,
    "fda.gov": 1.00,
    "nih.gov": 1.00,
    "ncbi.nlm.nih.gov": 1.00,
    "pubmed.ncbi.nlm.nih.gov": 1.00,
    "gov": 1.00,

    # High Trust (Peer-reviewed / Scientific / Technical Standards)
    "nature.com": 0.92,
    "science.org": 0.92,
    "sciencedirect.com": 0.90,
    "springer.com": 0.90,
    "ieee.org": 0.90,
    "acm.org": 0.90,
    "arxiv.org": 0.88,
    "edu": 0.88,
    "python.org": 0.90,
    "docs.python.org": 0.92,
    "developer.mozilla.org": 0.90,
    "w3.org": 0.90,
    "ietf.org": 0.90,

    # Reference / Reputable Knowledge & News
    "britannica.com": 0.82,
    "wikipedia.org": 0.78,
    "reuters.com": 0.82,
    "apnews.com": 0.82,
    "bbc.com": 0.80,
    "bbc.co.uk": 0.80,
    "merriam-webster.com": 0.80,
    "openai.com": 0.78,
    "ai.google": 0.78,
    "deepmind.google": 0.78,
    "microsoft.com": 0.78,
    "learn.microsoft.com": 0.82,
    "ibm.com": 0.78,
    "github.com": 0.72,
    "stackoverflow.com": 0.70,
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

DEFAULT_WEB_TRUST_SCORE = 0.58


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

    if domain.endswith(".gov") or domain.endswith(".gov.in") or domain.endswith(".gov.uk"):
        return 1.00
    if domain.endswith(".edu") or domain.endswith(".ac.in") or domain.endswith(".edu.in") or domain.endswith(".ac.uk"):
        return 0.88
    if domain.endswith(".org"):
        return 0.70

    # General public web page (not blocked): moderate baseline trust so non-encyclopedic
    # claims (tech, recent events, products, etc.) can still be verified!
    return DEFAULT_WEB_TRUST_SCORE


def is_trusted(url: str) -> bool:
    return get_trust_score(url) >= 0.50


def get_source_type(url: str) -> str:
    domain = get_domain(url)
    if not domain:
        return "unknown"

    if domain == "wikipedia.org" or domain.endswith(".wikipedia.org"):
        return "wikipedia"

    if domain.endswith(".gov") or domain.endswith(".gov.in") or domain.endswith(".gov.uk"):
        return "government"

    if domain.endswith(".edu") or domain.endswith(".ac.in") or domain.endswith(".edu.in") or domain.endswith(".ac.uk"):
        return "academic"

    if any(
        domain == d or domain.endswith("." + d)
        for d in ("nasa.gov", "who.int", "un.org", "esa.int", "noaa.gov", "usgs.gov", "cdc.gov", "nih.gov")
    ):
        return "official"

    if any(
        domain == d or domain.endswith("." + d)
        for d in ("nature.com", "science.org", "sciencedirect.com", "springer.com", "ieee.org", "acm.org", "arxiv.org")
    ):
        return "research"

    if any(
        domain == d or domain.endswith("." + d)
        for d in ("britannica.com", "merriam-webster.com", "docs.python.org", "developer.mozilla.org", "w3.org")
    ):
        return "reference"

    if any(domain == d or domain.endswith("." + d) for d in ("reuters.com", "apnews.com", "bbc.com", "bbc.co.uk")):
        return "news"

    return "web_search"
