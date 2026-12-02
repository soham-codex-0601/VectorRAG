import math
import random
import re
import unicodedata
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple


STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "also", "am", "an",
    "and", "any", "are", "aren't", "as", "at", "be", "because", "been", "before",
    "being", "below", "between", "both", "but", "by", "can", "cannot", "could",
    "couldn't", "did", "didn't", "do", "does", "doesn't", "doing", "don't", "down",
    "during", "each", "either", "enough", "especially", "etc", "even", "every",
    "few", "for", "from", "further", "generally", "had", "hadn't", "has", "hasn't",
    "have", "haven't", "having", "he", "her", "here", "hers", "herself", "him",
    "himself", "his", "how", "however", "i", "if", "in", "including", "into", "is",
    "isn't", "it", "its", "itself", "just", "known", "like", "made", "make", "many",
    "may", "me", "might", "more", "most", "much", "must", "my", "myself", "neither",
    "never", "no", "nor", "not", "now", "of", "off", "often", "on", "once", "only",
    "or", "other", "ought", "our", "ours", "ourselves", "out", "over", "own",
    "particularly", "per", "perhaps", "quite", "rather", "really", "same", "several",
    "she", "should", "shouldn't", "since", "so", "some", "someone", "something",
    "sometimes", "still", "such", "than", "that", "the", "their", "theirs", "them",
    "themselves", "then", "there", "these", "they", "this", "those", "though",
    "through", "thus", "to", "too", "typically", "under", "until", "up", "upon",
    "us", "use", "used", "using", "usually", "various", "very", "was", "wasn't",
    "we", "well", "were", "weren't", "what", "when", "where", "whether", "which",
    "while", "who", "whom", "whose", "why", "will", "with", "within", "without",
    "won't", "would", "wouldn't", "yet", "you", "your", "yours", "yourself",
    "yourselves", "one", "two", "three", "first", "second", "third", "new", "way",
    "ways", "thing", "things", "example", "examples", "called", "known", "help",
    "helps", "based", "around", "another", "among", "along", "across", "within"
}

FILLER_PREFIXES = (
    "sure,", "sure!", "certainly,", "certainly!", "of course,", "of course!",
    "here is ", "here's ", "here are ", "below is ", "below are ",
    "let's break ", "let me explain", "happy to help", "glad to help",
    "hope this helps", "let me know if", "feel free to ask",
    "in summary,", "to summarize,", "overall,"
)

ABBREVIATIONS = (
    "dr", "mr", "mrs", "ms", "prof", "sr", "jr", "vs", "etc", "e.g", "i.e",
    "fig", "al", "approx", "est", "inc", "ltd", "corp", "st", "no", "vol",
    "u.s", "u.k", "a.m", "p.m"
)

ZERO_WIDTH_RE = re.compile(r"[\u200B-\u200D\uFEFF\u2060]")
CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]")
LEADING_LIST_MARKER_RE = re.compile(
    r"^\s*(?:[-*+•●○◆◇■□▪▫▸▹►➤➜✔✅❌⚠🔹🔸📌🚀💡🔥⭐✨]+|\d+[.)]|[a-zA-Z][.)])\s+"
)
HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.+)$")


def normalize_unicode_text(text: str, preserve_newlines: bool = True) -> str:
    """
    Normalize Unicode text cleanly while preserving ALL characters:
    emojis, non-ASCII scripts, mathematical/currency symbols, and formatting.
    """
    if not text:
        return ""

    normalized = unicodedata.normalize("NFKC", str(text))
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    normalized = ZERO_WIDTH_RE.sub("", normalized)
    normalized = CONTROL_CHARS_RE.sub("", normalized)

    if preserve_newlines:
        lines = []
        for raw_line in normalized.split("\n"):
            line = re.sub(r"[ \t\u00A0]+", " ", raw_line).strip()
            lines.append(line)
        joined = "\n".join(lines)
        joined = re.sub(r"\n{3,}", "\n\n", joined)
        return joined.strip()

    return re.sub(r"\s+", " ", normalized).strip()


def strip_markdown_formatting(text: str) -> str:
    """
    Remove markdown wrappers (bold/italic/links/code backticks/heading hashes)
    while keeping all words, numbers, Unicode characters, and emojis intact.
    """
    if not text:
        return ""

    cleaned = str(text)
    cleaned = re.sub(r"^\s{0,3}#{1,6}\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"(`{1,3})([^`]+)\1", r"\2", cleaned)
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"__([^_]+)__", r"\1", cleaned)
    cleaned = re.sub(r"(?<!\w)\*([^*\n]+)\*(?!\w)", r"\1", cleaned)
    cleaned = re.sub(r"(?<!\w)_([^_\n]+)_(?!\w)", r"\1", cleaned)
    cleaned = re.sub(r"^\s*>\s?", "", cleaned, flags=re.MULTILINE)
    cleaned = LEADING_LIST_MARKER_RE.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def sanitize_search_query(text: str, max_chars: int = 180) -> str:
    """
    Build a clean search-engine query that keeps Unicode letters, digits,
    hyphens, and key symbols (%, $) while stripping decorative emojis/markdown.
    """
    cleaned = strip_markdown_formatting(normalize_unicode_text(text, preserve_newlines=False))
    # Keep letters, marks, numbers, whitespace, and basic query punctuation
    kept_chars = []
    for ch in cleaned:
        cat = unicodedata.category(ch)
        if cat[0] in ("L", "M", "N", "Z") or ch in "-./%$'+":
            kept_chars.append(ch)
        else:
            kept_chars.append(" ")
    query = re.sub(r"\s+", " ", "".join(kept_chars)).strip()
    if len(query) > max_chars:
        query = query[:max_chars].rsplit(" ", 1)[0]
    return query


def is_emoji_or_symbol_only(token: str) -> bool:
    """Return True if a token has no letter or digit characters."""
    for ch in token:
        cat = unicodedata.category(ch)
        if cat[0] in ("L", "N"):
            return False
    return True


def tokenize_unicode_words(text: str) -> List[str]:
    """
    Extract Unicode-aware word and number tokens (supports English, accented,
    CJK, Indic, Arabic, hyphenated technical words, numbers, percentages).
    """
    if not text:
        return []

    raw_tokens = re.findall(
        r"[\w]+(?:[.\-/'’][\w]+)*%?",
        normalize_unicode_text(text, preserve_newlines=False),
        flags=re.UNICODE,
    )
    tokens = []
    for tok in raw_tokens:
        tok = tok.strip("._-'’")
        if not tok or is_emoji_or_symbol_only(tok):
            continue
        tokens.append(tok)
    return tokens


def extract_numbers_and_entities(text: str) -> Dict[str, List[str]]:
    """
    Extract normalized numbers/years/percentages and capitalized entities
    from Unicode text for factual consistency checking.
    """
    cleaned = strip_markdown_formatting(normalize_unicode_text(text, preserve_newlines=False))
    if not cleaned:
        return {"numbers": [], "entities": []}

    # Numbers, decimals, years, percentages (e.g. 365, 365.256, 99.5%, 1,000)
    raw_nums = re.findall(r"(?<![A-Za-z])\d+(?:,\d{3})*(?:\.\d+)?%?", cleaned)
    numbers = []
    for num in raw_nums:
        norm = num.replace(",", "")
        if norm not in numbers:
            numbers.append(norm)

    # Capitalized entities / acronyms (skip sentence-initial single common word if lowercased elsewhere)
    raw_entities = re.findall(
        r"\b(?:[A-Z][A-Za-z0-9\-]+(?:\s+[A-Z][A-Za-z0-9\-]+)*|[A-Z]{2,}[0-9]*)\b",
        cleaned,
    )
    entities = []
    for ent in raw_entities:
        low = ent.lower()
        if low in STOPWORDS or len(ent) < 2:
            continue
        if low not in entities:
            entities.append(low)

    return {"numbers": numbers, "entities": entities}


def _split_unicode_sentences(text: str) -> List[str]:
    """
    Split a paragraph into sentences without breaking decimals (3.14),
    abbreviations (Dr., U.S., e.g.), or URLs, while supporting Unicode
    sentence punctuation (., !, ?, ।, 。, ！, ？).
    """
    if not text:
        return []

    # Protect decimal numbers and common abbreviations temporarily
    protected = text
    protected = re.sub(r"(\d)\.(\d)", r"\1<DOT>\2", protected)
    protected = re.sub(r"(https?://\S+)", lambda m: m.group(0).replace(".", "<DOT>"), protected)

    abbr_pattern = r"\b(" + "|".join(re.escape(a) for a in ABBREVIATIONS) + r")\."
    protected = re.sub(abbr_pattern, r"\1<DOT>", protected, flags=re.IGNORECASE)

    # Split after sentence-ending punctuation followed by whitespace or CJK/Indic boundaries
    parts = re.split(r"(?<=[.!?।。！？])\s+", protected)
    sentences = []
    for part in parts:
        restored = part.replace("<DOT>", ".").strip()
        if restored:
            sentences.append(restored)
    return sentences


def chunk_response_content(
    answer: str,
    target_words: int = 120,
    max_words: int = 180,
) -> List[Dict[str, Any]]:
    """
    Split the ENTIRE generated response from start to finish into structured chunks,
    preserving headings, bullet/numbered lines, paragraphs, emojis, and Unicode.
    """
    normalized = normalize_unicode_text(answer, preserve_newlines=True)
    if not normalized:
        return []

    raw_lines = [line.strip() for line in normalized.split("\n")]
    blocks: List[Dict[str, str]] = []
    current_section = ""

    for line in raw_lines:
        if not line:
            continue

        heading_match = HEADING_RE.match(line)
        if heading_match:
            current_section = strip_markdown_formatting(heading_match.group(1))
            continue

        # Short standalone header line ending with ':'
        if line.endswith(":") and len(line.split()) <= 10 and not LEADING_LIST_MARKER_RE.match(line):
            current_section = strip_markdown_formatting(line.rstrip(":"))
            continue

        # Handle markdown table rows: skip separator rows like |---|---|
        if line.startswith("|") and re.fullmatch(r"[\|\-\s:]+", line):
            continue

        blocks.append({
            "text": line,
            "section": current_section,
        })

    if not blocks:
        blocks = [{"text": normalized, "section": ""}]

    chunks: List[Dict[str, Any]] = []
    current_texts: List[str] = []
    current_words = 0
    chunk_section = blocks[0]["section"]

    for block in blocks:
        b_text = block["text"]
        b_section = block["section"]
        b_words = len(b_text.split())

        # If a single block is huge (e.g. a wall of text without newlines), split by sentences
        if b_words > max_words:
            if current_texts:
                chunks.append({
                    "chunk_index": len(chunks),
                    "section_title": chunk_section,
                    "text": "\n".join(current_texts).strip(),
                })
                current_texts = []
                current_words = 0

            sentences = _split_unicode_sentences(b_text)
            sub_texts: List[str] = []
            sub_words = 0
            for sent in sentences:
                s_words = len(sent.split())
                if sub_words + s_words > target_words and sub_texts:
                    chunks.append({
                        "chunk_index": len(chunks),
                        "section_title": b_section,
                        "text": " ".join(sub_texts).strip(),
                    })
                    sub_texts = [sent]
                    sub_words = s_words
                else:
                    sub_texts.append(sent)
                    sub_words += s_words
            if sub_texts:
                chunks.append({
                    "chunk_index": len(chunks),
                    "section_title": b_section,
                    "text": " ".join(sub_texts).strip(),
                })
            chunk_section = b_section
            continue

        # Flush when section changes and current chunk already has meaningful content
        section_changed = (
            b_section
            and b_section != chunk_section
            and current_texts
            and current_words >= 40
        )

        if (current_words + b_words > target_words and current_texts) or section_changed:
            chunks.append({
                "chunk_index": len(chunks),
                "section_title": chunk_section,
                "text": "\n".join(current_texts).strip(),
            })
            current_texts = [b_text]
            current_words = b_words
            chunk_section = b_section
        else:
            if not current_texts:
                chunk_section = b_section
            current_texts.append(b_text)
            current_words += b_words

    if current_texts:
        chunks.append({
            "chunk_index": len(chunks),
            "section_title": chunk_section,
            "text": "\n".join(current_texts).strip(),
        })

    return chunks


def extract_important_keywords(
    text: str,
    chunks: Optional[List[Dict[str, Any]]] = None,
    max_keywords: int = 18,
    randomize_pool: bool = True,
    seed: Optional[int] = None,
) -> List[str]:
    """
    Capture important keywords & keyphrases across the ENTIRE generated content.
    Combines TF, cross-chunk spread, entity/number salience, markdown emphasis,
    and controlled randomized selection from the high-salience keyword pool so
    keywords represent the full content rather than only the opening lines.
    """
    normalized = normalize_unicode_text(text, preserve_newlines=True)
    if not normalized:
        return []

    if chunks is None:
        chunks = chunk_response_content(normalized)

    # Detect emphasized phrases (**bold**, headings)
    emphasized_terms = set()
    for match in re.findall(r"\*\*([^*]+)\*\*|^\s{0,3}#{1,6}\s+(.+)$", normalized, flags=re.MULTILINE):
        phrase = match[0] or match[1]
        for tok in tokenize_unicode_words(phrase):
            emphasized_terms.add(tok.lower())

    unigram_counts: Counter = Counter()
    bigram_counts: Counter = Counter()
    chunk_presence: Counter = Counter()
    proper_or_numeric = set()

    for idx, ch in enumerate(chunks):
        ch_clean = strip_markdown_formatting(ch["text"])
        tokens = tokenize_unicode_words(ch_clean)
        seen_in_chunk = set()

        filtered = []
        for tok in tokens:
            low = tok.lower()
            if low in STOPWORDS:
                continue
            if len(low) < 2 and not low.isdigit():
                continue

            if any(c.isdigit() for c in tok) or (len(tok) > 1 and tok[0].isupper()):
                proper_or_numeric.add(low)

            unigram_counts[low] += 1
            seen_in_chunk.add(low)
            filtered.append(low)

        # Meaningful adjacent bigrams
        for i in range(len(filtered) - 1):
            w1, w2 = filtered[i], filtered[i + 1]
            if w1 != w2 and len(w1) > 2 and len(w2) > 2:
                bg = f"{w1} {w2}"
                bigram_counts[bg] += 1
                seen_in_chunk.add(bg)

        for term in seen_in_chunk:
            chunk_presence[term] += 1

    total_chunks = max(1, len(chunks))
    scored_terms: List[Tuple[str, float]] = []

    for term, freq in unigram_counts.items():
        spread = chunk_presence[term] / total_chunks
        score = math.log1p(freq) * (1.0 + 0.6 * spread)
        if term in proper_or_numeric:
            score *= 1.45
        if term in emphasized_terms:
            score *= 1.30
        if len(term) >= 6:
            score *= 1.10
        scored_terms.append((term, score))

    for bg, freq in bigram_counts.items():
        if freq >= 2 or any(part in proper_or_numeric for part in bg.split()):
            spread = chunk_presence[bg] / total_chunks
            score = math.log1p(freq) * 1.35 * (1.0 + 0.5 * spread)
            scored_terms.append((bg, score))

    scored_terms.sort(key=lambda item: item[1], reverse=True)

    # Deduplicate subsumed terms while keeping top anchors + diverse sampled important keywords
    if not scored_terms:
        return []

    anchor_count = max(1, min(max_keywords // 2, len(scored_terms)))
    anchors = [t for t, _ in scored_terms[:anchor_count]]

    remaining_pool = [t for t, _ in scored_terms[anchor_count : max_keywords * 3]]
    if randomize_pool and len(remaining_pool) > (max_keywords - len(anchors)):
        rng = random.Random(seed) if seed is not None else random.Random()
        needed = max_keywords - len(anchors)
        sampled = rng.sample(remaining_pool, min(needed, len(remaining_pool)))
        # Keep relative importance order
        order_map = {t: idx for idx, (t, _) in enumerate(scored_terms)}
        sampled.sort(key=lambda t: order_map.get(t, 9999))
        selected = anchors + sampled
    else:
        selected = [t for t, _ in scored_terms[:max_keywords]]

    return selected[:max_keywords]


def extract_claim_keywords(claim: str, max_keywords: int = 8) -> List[str]:
    """Extract important keywords and key bigrams from a single claim."""
    cleaned = strip_markdown_formatting(normalize_unicode_text(claim, preserve_newlines=False))
    tokens = tokenize_unicode_words(cleaned)

    keywords: List[str] = []
    filtered: List[str] = []

    for tok in tokens:
        low = tok.lower()
        if low in STOPWORDS:
            continue
        if len(low) < 2 and not low.isdigit():
            continue
        filtered.append(low)

    # Prioritize numbers/entities/longer terms first
    scored: List[Tuple[str, float]] = []
    seen = set()
    for tok in tokens:
        low = tok.lower()
        if low in STOPWORDS or (len(low) < 2 and not low.isdigit()) or low in seen:
            continue
        seen.add(low)
        w = 1.0
        if any(c.isdigit() for c in tok):
            w += 1.2
        if len(tok) > 1 and tok[0].isupper():
            w += 0.8
        if len(low) >= 6:
            w += 0.4
        scored.append((low, w))

    for i in range(len(filtered) - 1):
        bg = f"{filtered[i]} {filtered[i + 1]}"
        if bg not in seen:
            seen.add(bg)
            scored.append((bg, 1.35))

    scored.sort(key=lambda x: x[1], reverse=True)
    keywords = [t for t, _ in scored[:max_keywords]]
    return keywords


OPINION_PATTERNS = (
    re.compile(r"^\s*(?:in my opinion|personally|i think|i believe|i feel|i recommend|i suggest|we recommend|we suggest|you should|you can|you could|you might want|consider using|try using|it is best to|it's best to|it's worth|worth noting that)\b", re.IGNORECASE),
    re.compile(r"^\s*(?:please|note that|remember to|don't forget to|make sure to|feel free to)\b", re.IGNORECASE),
)

FACTUAL_CUE_WORDS = {
    "is", "are", "was", "were", "has", "have", "had", "takes", "contains",
    "means", "causes", "located", "founded", "invented", "discovered",
    "created", "released", "born", "died", "orbits", "revolves", "uses",
    "supports", "consists", "measures", "weighs", "runs", "produces",
    "converts", "generates", "stores", "includes", "became", "won", "built",
}

LEADING_PRONOUN_RE = re.compile(
    r"^\s*(it|its|they|their|them|this|these|that|those|he|his|she|her)\b",
    re.IGNORECASE,
)


def is_opinion_or_advice(sentence: str) -> bool:
    """
    Distinguish subjective opinions, recommendations, and imperative advice
    from verifiable factual statements.
    """
    plain = strip_markdown_formatting(sentence).strip()
    if not plain:
        return True
    for pat in OPINION_PATTERNS:
        if pat.search(plain):
            # Keep if it contains an explicit numeric/dated fact (e.g. "Note that Python 3.12 was released in 2023")
            ne = extract_numbers_and_entities(plain)
            has_year_or_stat = any(re.fullmatch(r"(1\d{3}|20\d{2}|\d+(?:\.\d+)?%)", n) for n in ne["numbers"])
            if not has_year_or_stat:
                return True
    return False


def _has_factual_clause(clause: str) -> bool:
    tokens = [t.lower() for t in tokenize_unicode_words(clause)]
    if len(tokens) < 4:
        return False
    return any(t in FACTUAL_CUE_WORDS for t in tokens)


def _split_compound_claims(sentence: str) -> List[str]:
    """
    Split a sentence containing multiple independent factual clauses
    (e.g., joined by ';', ', whereas ', ', while ', ', and ', ', but ')
    into separate verifiable claims while avoiding breaking list enumerations.
    """
    plain = strip_markdown_formatting(sentence).strip()
    if len(plain.split()) < 10:
        return [sentence]

    # Split on semicolons or explicit clause conjunctions
    parts = re.split(r"\s*;\s+|,\s+(?:whereas|while|but|and)\s+", sentence)
    if len(parts) <= 1:
        return [sentence]

    valid_parts = []
    for p in parts:
        p = p.strip(" ,;")
        if len(strip_markdown_formatting(p)) >= 15 and _has_factual_clause(p):
            valid_parts.append(p)
        else:
            # If any split piece isn't a standalone factual clause (e.g. list item), keep original intact
            return [sentence]

    return valid_parts if len(valid_parts) >= 2 else [sentence]


def _extract_primary_subject(sentence: str, section_title: str = "") -> str:
    """Extract the leading entity or topic noun phrase from a preceding sentence."""
    if sentence:
        plain = strip_markdown_formatting(sentence)
        # Prefer capitalized multi-word or single entity near the start of the previous sentence
        m = re.match(r"^\s*(?:The\s+)?([A-Z][A-Za-z0-9\-]+(?:\s+[A-Z][A-Za-z0-9\-]+){0,3})", plain)
        if m:
            candidate = m.group(1).strip()
            if candidate.lower() not in STOPWORDS and len(candidate) >= 2:
                return candidate
        ne = extract_numbers_and_entities(plain)
        if ne["entities"]:
            return ne["entities"][0].title()
    if section_title:
        return section_title.strip()
    return ""


def _resolve_context_reference(
    verif_text: str,
    prev_sentence: str = "",
    section_title: str = "",
    global_keywords: Optional[List[str]] = None,
) -> Tuple[str, bool]:
    """
    Resolve leading anaphoric pronouns using the preceding sentence or section context.
    Returns (contextualized_text, needs_context).
    """
    m = LEADING_PRONOUN_RE.match(verif_text)
    if not m:
        return verif_text, False

    subject = _extract_primary_subject(prev_sentence, section_title=section_title)
    if not subject:
        return verif_text, True

    pron = m.group(1).lower()
    if pron in ("its", "their", "his", "her"):
        replacement = f"{subject}'s"
    else:
        replacement = subject

    resolved = LEADING_PRONOUN_RE.sub(replacement, verif_text, count=1)
    return resolved, False


def _is_conversational_filler(sentence: str) -> bool:
    low = strip_markdown_formatting(sentence).lower().strip()
    if not low:
        return True
    if low.endswith("?"):
        return True
    for prefix in FILLER_PREFIXES:
        if low.startswith(prefix) and len(low.split()) <= 14:
            return True
    return False


def _extract_candidates_from_chunk(chunk_text: str) -> List[str]:
    """
    Extract all candidate claim statements from a single chunk while preserving
    all characters, emojis, numbers, and symbols, splitting multi-claim sentences,
    and skipping pure opinions/advice.
    """
    candidates: List[str] = []
    lines = [ln.strip() for ln in chunk_text.split("\n") if ln.strip()]

    for line in lines:
        # Handle markdown table row: turn "| Cell1 | Cell2 | Cell3 |" into readable claim
        if line.startswith("|") and "|" in line[1:]:
            cells = [strip_markdown_formatting(c.strip()) for c in line.strip("|").split("|")]
            cells = [c for c in cells if c]
            if len(cells) >= 2:
                joined_row = " — ".join(cells)
                if len(joined_row) >= 15 and len(joined_row.split()) >= 3:
                    candidates.append(joined_row)
            continue

        # Check if bullet or numbered item
        is_list_item = bool(LEADING_LIST_MARKER_RE.match(line))
        clean_line = LEADING_LIST_MARKER_RE.sub("", line).strip() if is_list_item else line

        sentences = _split_unicode_sentences(clean_line)
        if not sentences:
            continue

        for sent in sentences:
            for sub_claim in _split_compound_claims(sent.strip()):
                sub_claim = sub_claim.strip()
                plain = strip_markdown_formatting(sub_claim)
                if len(plain) < 15:
                    continue
                if len(tokenize_unicode_words(plain)) < 3:
                    continue
                if _is_conversational_filler(plain) or is_opinion_or_advice(plain):
                    continue
                candidates.append(sub_claim)

    return candidates


def _score_claim_salience(
    claim: str,
    global_keywords: List[str],
    section_title: str = "",
) -> Tuple[float, List[str]]:
    """
    Score how factually dense / important a candidate claim is based on:
    - Overlap with global important keywords extracted from the whole response
    - Presence of numbers, dates, percentages, and entities
    - Length / factual completeness
    """
    plain = strip_markdown_formatting(claim)
    low = plain.lower()
    tokens = tokenize_unicode_words(plain)
    token_set = {t.lower() for t in tokens}

    matched_keywords: List[str] = []
    for kw in global_keywords:
        if " " in kw:
            if kw in low:
                matched_keywords.append(kw)
        elif kw in token_set:
            matched_keywords.append(kw)

    num_ent = extract_numbers_and_entities(plain)
    score = 0.0
    score += len(matched_keywords) * 1.5
    score += len(num_ent["numbers"]) * 2.0
    score += len(num_ent["entities"]) * 1.0

    word_count = len(tokens)
    if 6 <= word_count <= 35:
        score += 1.5
    elif word_count > 35:
        score += 1.0

    # Factual / quantitative cue bonus
    if any(cue in low for cue in ("is ", "are ", "was ", "were ", "has ", "have ", "takes ", "contains ", "means ", "causes ", "located ", "founded ", "invented ", "discovered ", "percent", "%")):
        score += 0.75

    if section_title:
        score += 0.25

    return round(score, 4), matched_keywords


def extract_claims_from_response(
    answer: str,
    max_claims: int = 25,
    randomize_selection: bool = True,
    seed: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Process the ENTIRE generated response:
    1. Normalize Unicode while keeping emojis, symbols, and formatting.
    2. Chunk the whole content from start to finish (never just top-k lines).
    3. Extract important keywords across the whole content.
    4. Extract candidate claims from EVERY chunk.
    5. When candidate count exceeds max_claims, perform stratified chunk-balanced
       selection across ALL chunks (combining keyword/factual importance with
       randomized diversity) so beginning, middle, and end are all verified.
    """
    normalized = normalize_unicode_text(answer, preserve_newlines=True)
    if not normalized:
        return {
            "chunks": [],
            "important_keywords": [],
            "claims": [],
            "total_candidates": 0,
        }

    chunks = chunk_response_content(normalized)
    important_keywords = extract_important_keywords(
        normalized,
        chunks=chunks,
        max_keywords=18,
        randomize_pool=randomize_selection,
        seed=seed,
    )

    all_candidates: List[Dict[str, Any]] = []
    seen_plain = set()
    flat_items: List[Tuple[int, str, str]] = []

    for ch in chunks:
        chunk_idx = ch["chunk_index"]
        section = ch.get("section_title", "")
        for cand in _extract_candidates_from_chunk(ch["text"]):
            verif_text = strip_markdown_formatting(cand)
            key = verif_text.lower()
            if not verif_text or key in seen_plain:
                continue
            seen_plain.add(key)
            flat_items.append((chunk_idx, section, cand))

    for i, (chunk_idx, section, cand) in enumerate(flat_items):
        verif_text = strip_markdown_formatting(cand)
        prev_sent = strip_markdown_formatting(flat_items[i - 1][2]) if i > 0 else ""
        next_sent = strip_markdown_formatting(flat_items[i + 1][2]) if i + 1 < len(flat_items) else ""

        contextual_text, needs_context = _resolve_context_reference(
            verif_text,
            prev_sentence=prev_sent,
            section_title=section,
            global_keywords=important_keywords,
        )

        salience, matched_kw = _score_claim_salience(
            contextual_text,
            important_keywords,
            section_title=section,
        )

        all_candidates.append({
            "claim": cand,
            "verification_text": contextual_text,
            "original_plain": verif_text,
            "prev_sentence": prev_sent,
            "next_sentence": next_sent,
            "needs_context": needs_context,
            "chunk_index": chunk_idx,
            "total_chunks": len(chunks),
            "section_title": section,
            "importance_score": salience,
            "matched_keywords": matched_kw,
            "claim_keywords": extract_claim_keywords(contextual_text),
            "order": len(all_candidates),
        })

    # Fallback if response was a single short non-standard line
    if not all_candidates and len(strip_markdown_formatting(normalized)) > 15:
        verif_text = strip_markdown_formatting(normalized)
        salience, matched_kw = _score_claim_salience(normalized, important_keywords)
        all_candidates.append({
            "claim": normalized,
            "verification_text": verif_text,
            "original_plain": verif_text,
            "prev_sentence": "",
            "next_sentence": "",
            "needs_context": False,
            "chunk_index": 0,
            "total_chunks": max(1, len(chunks)),
            "section_title": "",
            "importance_score": salience,
            "matched_keywords": matched_kw,
            "claim_keywords": extract_claim_keywords(verif_text),
            "order": 0,
        })

    total_candidates = len(all_candidates)
    if total_candidates <= max_claims:
        selected = all_candidates
    else:
        # Stratified round-robin selection across ALL chunks (start, middle, end)
        by_chunk: Dict[int, List[Dict[str, Any]]] = {}
        for item in all_candidates:
            by_chunk.setdefault(item["chunk_index"], []).append(item)

        rng = random.Random(seed) if seed is not None else random.Random()
        for c_idx, items in by_chunk.items():
            if randomize_selection and len(items) > 1:
                # Slight jitter on salience so important claims across the chunk have diverse coverage
                items.sort(
                    key=lambda x: x["importance_score"] + rng.uniform(0.0, 0.75),
                    reverse=True,
                )
            else:
                items.sort(key=lambda x: x["importance_score"], reverse=True)

        selected = []
        chunk_keys = sorted(by_chunk.keys())
        round_idx = 0
        while len(selected) < max_claims:
            added_this_round = False
            for c_idx in chunk_keys:
                bucket = by_chunk[c_idx]
                if round_idx < len(bucket):
                    selected.append(bucket[round_idx])
                    added_this_round = True
                    if len(selected) >= max_claims:
                        break
            if not added_this_round:
                break
            round_idx += 1

        # Restore original document order
        selected.sort(key=lambda x: x["order"])

    return {
        "chunks": chunks,
        "important_keywords": important_keywords,
        "claims": selected,
        "total_candidates": total_candidates,
    }
