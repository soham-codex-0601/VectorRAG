import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


def get_env_str(name: str, default: str) -> str:
    return os.getenv(name, default).strip()


def get_env_int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def get_env_float(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


def get_env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


# ============================================================
# QDRANT
# ============================================================
QDRANT_URL = get_env_str(
    "QDRANT_URL",
    "http://127.0.0.1:6333",
)

QDRANT_COLLECTION = get_env_str(
    "QDRANT_COLLECTION",
    "trusted_web_knowledge",
)


# ============================================================
# EMBEDDING MODEL
# ============================================================
EMBEDDING_MODEL = get_env_str(
    "EMBEDDING_MODEL",
    "sentence-transformers/all-MiniLM-L6-v2",
)


# ============================================================
# NLI MODEL
# ============================================================
NLI_MODEL = get_env_str(
    "NLI_MODEL",
    "cross-encoder/nli-MiniLM2-L6-H768",
)


# ============================================================
# WEB SEARCH
# ============================================================
MAX_WEB_RESULTS = get_env_int(
    "MAX_WEB_RESULTS",
    10,
)


# ============================================================
# QDRANT RETRIEVAL
# ============================================================
TOP_K_QDRANT = get_env_int(
    "TOP_K_QDRANT",
    15,
)

MIN_RETRIEVAL_SIMILARITY = get_env_float(
    "MIN_RETRIEVAL_SIMILARITY",
    0.30,
)

MAX_FINAL_EVIDENCE = get_env_int(
    "MAX_FINAL_EVIDENCE",
    5,
)


# ============================================================
# TRUST
# ============================================================
MIN_TRUST_SCORE = get_env_float(
    "MIN_TRUST_SCORE",
    0.50,
)


# ============================================================
# NLI EVIDENCE FILTERING
# ============================================================
NLI_MIN_SEMANTIC_SCORE = get_env_float(
    "NLI_MIN_SEMANTIC_SCORE",
    0.30,
)

NLI_MAX_EVIDENCE = get_env_int(
    "NLI_MAX_EVIDENCE",
    5,
)


# ============================================================
# WHOLE-CONTENT CLAIM COVERAGE
# ============================================================
MAX_CLAIMS_TO_VERIFY = get_env_int(
    "MAX_CLAIMS_TO_VERIFY",
    25,
)

RANDOM_CLAIM_SAMPLING = get_env_bool(
    "RANDOM_CLAIM_SAMPLING",
    True,
)


# ============================================================
# CHUNKING
# ============================================================
CHUNK_SIZE = get_env_int(
    "CHUNK_SIZE",
    900,
)

CHUNK_OVERLAP = get_env_int(
    "CHUNK_OVERLAP",
    150,
)


# ============================================================
# EVIDENCE RELEVANCE
# ============================================================
MIN_LEXICAL_RELEVANCE = get_env_float(
    "MIN_LEXICAL_RELEVANCE",
    0.15,
)

MIN_PHRASE_RELEVANCE = get_env_float(
    "MIN_PHRASE_RELEVANCE",
    0.10,
)

MIN_FINAL_RELEVANCE = get_env_float(
    "MIN_FINAL_RELEVANCE",
    0.40,
)


# ============================================================
# FINAL RELEVANCE WEIGHTS
# ============================================================
FINAL_SEMANTIC_WEIGHT = get_env_float(
    "FINAL_SEMANTIC_WEIGHT",
    0.40,
)

FINAL_LEXICAL_WEIGHT = get_env_float(
    "FINAL_LEXICAL_WEIGHT",
    0.25,
)

FINAL_PHRASE_WEIGHT = get_env_float(
    "FINAL_PHRASE_WEIGHT",
    0.15,
)

FINAL_TRUST_WEIGHT = get_env_float(
    "FINAL_TRUST_WEIGHT",
    0.20,
)


# ============================================================
# CONFIGURATION VALIDATION
# ============================================================
if TOP_K_QDRANT < 1:
    raise ValueError("TOP_K_QDRANT must be at least 1.")

if MAX_FINAL_EVIDENCE < 1:
    raise ValueError("MAX_FINAL_EVIDENCE must be at least 1.")

if NLI_MAX_EVIDENCE < 1:
    raise ValueError("NLI_MAX_EVIDENCE must be at least 1.")

if CHUNK_SIZE < 1:
    raise ValueError("CHUNK_SIZE must be at least 1.")

if CHUNK_OVERLAP < 0 or CHUNK_OVERLAP >= CHUNK_SIZE:
    raise ValueError(
        "CHUNK_OVERLAP must be non-negative "
        "and smaller than CHUNK_SIZE."
    )

if not 0.0 <= MIN_TRUST_SCORE <= 1.0:
    raise ValueError("MIN_TRUST_SCORE must be between 0 and 1.")

if not 0.0 <= NLI_MIN_SEMANTIC_SCORE <= 1.0:
    raise ValueError(
        "NLI_MIN_SEMANTIC_SCORE must be between 0 and 1."
    )

if not 0.0 <= MIN_RETRIEVAL_SIMILARITY <= 1.0:
    raise ValueError(
        "MIN_RETRIEVAL_SIMILARITY must be between 0 and 1."
    )

if not 0.0 <= MIN_FINAL_RELEVANCE <= 1.0:
    raise ValueError(
        "MIN_FINAL_RELEVANCE must be between 0 and 1."
    )

print("VectorRAG configuration loaded.")
print(f"Qdrant collection: {QDRANT_COLLECTION}")
print(f"Embedding model: {EMBEDDING_MODEL}")
print(f"NLI model: {NLI_MODEL}")
print(f"Top K Qdrant: {TOP_K_QDRANT}")
print(f"Maximum final evidence: {MAX_FINAL_EVIDENCE}")
print(f"Maximum NLI evidence: {NLI_MAX_EVIDENCE}")