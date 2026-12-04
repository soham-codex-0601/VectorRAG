import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
import torch
from sentence_transformers import CrossEncoder

try:
    from .config import (
        NLI_MODEL,
        MIN_TRUST_SCORE,
        NLI_MIN_SEMANTIC_SCORE,
        NLI_MAX_EVIDENCE,
    )
    from .text_processor import (
        STOPWORDS,
        extract_claim_keywords,
        extract_numbers_and_entities,
        normalize_unicode_text,
        strip_markdown_formatting,
        tokenize_unicode_words,
        _split_unicode_sentences,
    )
except ImportError:
    from config import (
        NLI_MODEL,
        MIN_TRUST_SCORE,
        NLI_MIN_SEMANTIC_SCORE,
        NLI_MAX_EVIDENCE,
    )
    from text_processor import (
        STOPWORDS,
        extract_claim_keywords,
        extract_numbers_and_entities,
        normalize_unicode_text,
        strip_markdown_formatting,
        tokenize_unicode_words,
        _split_unicode_sentences,
    )


def get_device() -> str:
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


DEVICE = get_device()

print("=" * 60)
print("NLI VERIFIER")
print("=" * 60)
print("Model:", NLI_MODEL)
print("Device:", DEVICE)
print("Minimum semantic score:", NLI_MIN_SEMANTIC_SCORE)
print("Minimum trust score:", MIN_TRUST_SCORE)
print("Maximum NLI evidence:", NLI_MAX_EVIDENCE)
print("=" * 60)

print("Loading NLI model...")
model = CrossEncoder(NLI_MODEL, device=DEVICE)
print("NLI model loaded.")
print("=" * 60)

DEFAULT_LABEL_MAPPING = {
    0: "contradiction",
    1: "entailment",
    2: "neutral",
}


def _resolve_label_mapping() -> Dict[int, str]:
    """Read id2label from the loaded CrossEncoder model when available."""
    try:
        inner_model = getattr(model, "model", None)
        config = getattr(inner_model, "config", None)
        id2label = getattr(config, "id2label", None)
        if isinstance(id2label, dict) and len(id2label) == 3:
            resolved = {}
            for k, v in id2label.items():
                idx = int(k)
                lbl = str(v).strip().lower()
                if "contra" in lbl or lbl == "label_0":
                    resolved[idx] = "contradiction"
                elif "entail" in lbl or lbl == "label_1":
                    resolved[idx] = "entailment"
                elif "neutral" in lbl or lbl == "label_2":
                    resolved[idx] = "neutral"
            if set(resolved.values()) == {"contradiction", "entailment", "neutral"}:
                return resolved
    except Exception:
        pass
    return dict(DEFAULT_LABEL_MAPPING)


LABEL_MAPPING = _resolve_label_mapping()

TRUST_LEVEL_FALLBACK = {
    "very_high": 1.00,
    "high": 0.90,
    "medium": 0.75,
    "reference": 0.75,
    "general": 0.55,
    "low": 0.30,
}

NEGATION_WORDS = {
    "not", "no", "never", "neither", "nor", "cannot", "can't", "won't",
    "didn't", "doesn't", "isn't", "aren't", "wasn't", "weren't", "without",
    "false", "untrue"
}

CITATION_BRACKET_RE = re.compile(r"\[\s*\d+(?:\s*,\s*\d+)*\s*\]")
UNIT_NUMBER_RE = re.compile(
    r"(?<![A-Za-z])(\d+(?:,\d{3})*(?:\.\d+)?)\s*"
    r"(%|percent|days?|hours?|minutes?|seconds?|years?|months?|weeks?|"
    r"km|kilometers?|miles?|m|meters?|cm|mm|kg|grams?|lbs?|tons?|"
    r"°[cf]?|degrees?|million|billion|trillion|dollars?|usd|eur|inr)\b",
    re.IGNORECASE,
)
YEAR_RE = re.compile(r"\b(1[0-9]{3}|20[0-9]{2})\b")


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def normalize_text(text: Any) -> str:
    """Unicode-safe lowercase normalization preserving emojis, symbols, and scripts."""
    if not text:
        return ""
    cleaned = strip_markdown_formatting(normalize_unicode_text(str(text), preserve_newlines=False))
    return " ".join(cleaned.lower().split())


def get_semantic_score(evidence: Dict[str, Any]) -> float:
    """
    Prefer the true cosine / semantic similarity score BEFORE combined_score,
    so source trust weighting does not falsely drop semantically relevant evidence.
    """
    for key in ("cosine_similarity", "semantic_score", "similarity", "evidence_score", "combined_score"):
        if key in evidence and evidence.get(key) is not None:
            return safe_float(evidence.get(key))
    return 0.0


def get_evidence_trust(evidence: Dict[str, Any]) -> float:
    for key in ("trust_score", "trust_weight"):
        if key in evidence and evidence.get(key) is not None:
            return safe_float(evidence.get(key))
    level = str(evidence.get("trust_level", "")).lower().strip()
    if level in TRUST_LEVEL_FALLBACK:
        return TRUST_LEVEL_FALLBACK[level]
    return 0.0


def get_trust_level(trust_score: float) -> str:
    if trust_score >= 0.90:
        return "very_high"
    if trust_score >= 0.75:
        return "high"
    if trust_score >= 0.50:
        return "medium"
    return "low"


def cosine_similarity_vectors(vec_a: Any, vec_b: Any) -> float:
    """Compute bounded cosine similarity [0.0, 1.0] between two vectors."""
    a = np.asarray(vec_a, dtype=np.float32)
    b = np.asarray(vec_b, dtype=np.float32)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 1e-12:
        return 0.0
    sim = float(np.dot(a, b) / denom)
    return max(0.0, min(1.0, sim))


def lexical_overlap(claim: str, evidence: str) -> float:
    claim_tokens = [t.lower() for t in tokenize_unicode_words(claim) if t.lower() not in STOPWORDS]
    evidence_tokens = {t.lower() for t in tokenize_unicode_words(evidence) if t.lower() not in STOPWORDS}

    if not claim_tokens:
        claim_words = set(normalize_text(claim).split())
        evidence_words = set(normalize_text(evidence).split())
        if not claim_words:
            return 0.0
        return len(claim_words & evidence_words) / len(claim_words)

    claim_set = set(claim_tokens)
    common = claim_set & evidence_tokens
    return len(common) / len(claim_set)


def phrase_match_score(
    claim: str,
    evidence: str,
    claim_keywords: Optional[List[str]] = None,
) -> float:
    """
    Dynamic important-keyword and keyphrase overlap score between claim and evidence.
    Uses non-stopword unigrams as the core denominator and gives a bonus for
    matched multi-word phrases so paraphrased or contradicted claims still align topically.
    """
    claim_text = normalize_text(claim)
    evidence_text = normalize_text(evidence)

    if not claim_text or not evidence_text:
        return 0.0

    if claim_text in evidence_text:
        return 1.0

    keywords = claim_keywords if claim_keywords else extract_claim_keywords(claim, max_keywords=10)
    unigrams = [kw.lower().strip() for kw in keywords if " " not in kw.strip() and kw.strip()]
    bigrams = [kw.lower().strip() for kw in keywords if " " in kw.strip()]

    if not unigrams:
        return lexical_overlap(claim, evidence)

    ev_tokens = {t.lower() for t in tokenize_unicode_words(evidence_text)}
    matched_weight = 0.0
    total_weight = 0.0

    for kw in unigrams:
        w = 1.25 if any(c.isdigit() for c in kw) else 1.0
        total_weight += w
        if kw in ev_tokens or kw in evidence_text:
            matched_weight += w

    base_score = (matched_weight / total_weight) if total_weight > 0 else 0.0
    bigram_hits = sum(1 for bg in bigrams if bg in evidence_text)
    bigram_bonus = min(0.15, bigram_hits * 0.075)

    return max(0.0, min(1.0, base_score + bigram_bonus))


def _canonical_unit(unit: str) -> str:
    u = unit.lower().strip()
    if u in ("%", "percent"):
        return "%"
    if u.startswith("day"):
        return "day"
    if u.startswith("hour"):
        return "hour"
    if u.startswith("minute"):
        return "minute"
    if u.startswith("second"):
        return "second"
    if u.startswith("year"):
        return "year"
    if u.startswith("month"):
        return "month"
    if u.startswith("week"):
        return "week"
    if u in ("km", "kilometer", "kilometers"):
        return "km"
    if u.startswith("mile"):
        return "mile"
    if u in ("m", "meter", "meters"):
        return "m"
    if u in ("kg", "kilogram", "kilograms"):
        return "kg"
    if u.startswith("degree") or u.startswith("°"):
        return "deg"
    return u


def analyze_factual_consistency(claim: str, evidence_text: str) -> Dict[str, Any]:
    """
    Compare numbers, unit-bearing values, 4-digit years, entities, and negation
    between a claim and an evidence passage WITHOUT false-flagging citations or
    unrelated version/count digits.
    """
    clean_ev = CITATION_BRACKET_RE.sub(" ", evidence_text or "")
    claim_ne = extract_numbers_and_entities(claim)
    ev_ne = extract_numbers_and_entities(clean_ev)

    claim_nums = claim_ne["numbers"]
    ev_nums = ev_ne["numbers"]
    claim_ents = claim_ne["entities"]
    ev_ents = ev_ne["entities"]

    numeric_consistency: Optional[float] = None
    numeric_conflict = False

    if claim_nums:
        matched_nums = 0
        for num in claim_nums:
            base_num = num.rstrip("%")
            if num in ev_nums or base_num in [e.rstrip("%") for e in ev_nums]:
                matched_nums += 1
        numeric_consistency = matched_nums / len(claim_nums)

        # Check ONLY comparable unit-bearing values (e.g. "30 days" vs "365 days")
        claim_units = {
            _canonical_unit(u): val.replace(",", "")
            for val, u in UNIT_NUMBER_RE.findall(claim)
        }
        ev_unit_map: Dict[str, List[str]] = {}
        for val, u in UNIT_NUMBER_RE.findall(clean_ev):
            cu = _canonical_unit(u)
            ev_unit_map.setdefault(cu, []).append(val.replace(",", ""))

        for cu, c_val in claim_units.items():
            if cu in ev_unit_map and c_val not in ev_unit_map[cu]:
                numeric_conflict = True
                break

        # Check 4-digit years only when BOTH cite 1 specific year in matching event context
        if not numeric_conflict:
            claim_years = set(YEAR_RE.findall(claim))
            ev_years = set(YEAR_RE.findall(clean_ev))
            if len(claim_years) == 1 and len(ev_years) == 1 and claim_years != ev_years:
                def _year_ctx(txt: str, yr: str) -> set:
                    toks = [t.lower() for t in tokenize_unicode_words(txt)]
                    for idx, tok in enumerate(toks):
                        if yr in tok:
                            win = toks[max(0, idx - 3) : idx] + toks[idx + 1 : idx + 4]
                            return {w for w in win if w not in STOPWORDS and len(w) >= 3}
                    return set()
                c_yr, e_yr = next(iter(claim_years)), next(iter(ev_years))
                c_ctx, e_ctx = _year_ctx(claim, c_yr), _year_ctx(clean_ev, e_yr)
                if not c_ctx or not e_ctx or (c_ctx & e_ctx):
                    numeric_conflict = True

    entity_overlap: Optional[float] = None
    if claim_ents:
        matched_ents = sum(1 for ent in claim_ents if ent in ev_ents or ent in clean_ev.lower())
        entity_overlap = matched_ents / len(claim_ents)

    claim_neg = bool(set(normalize_text(claim).split()) & NEGATION_WORDS)
    ev_neg = bool(set(normalize_text(clean_ev).split()) & NEGATION_WORDS)
    negation_mismatch = claim_neg != ev_neg

    return {
        "numeric_consistency": round(numeric_consistency, 4) if numeric_consistency is not None else None,
        "numeric_conflict": numeric_conflict,
        "entity_overlap": round(entity_overlap, 4) if entity_overlap is not None else None,
        "negation_mismatch": negation_mismatch,
        "claim_numbers": claim_nums,
        "evidence_numbers": ev_nums[:8],
    }


def select_best_evidence_passage(
    claim: str,
    chunk_text: str,
    claim_keywords: Optional[List[str]] = None,
    embed_fn: Optional[Callable[[List[str]], List[List[float]]]] = None,
    claim_vector: Optional[List[float]] = None,
) -> Tuple[str, Optional[float]]:
    """
    Within a retrieved multi-sentence chunk, locate the most relevant 2-sentence
    window (preserving surrounding context) for focused NLI & cosine similarity.
    """
    cleaned_chunk = strip_markdown_formatting(normalize_unicode_text(chunk_text, preserve_newlines=True))
    cleaned_chunk = CITATION_BRACKET_RE.sub("", cleaned_chunk).strip()
    if not cleaned_chunk:
        return "", None

    sentences = _split_unicode_sentences(cleaned_chunk)
    if len(sentences) <= 2:
        if embed_fn is not None and claim_vector is not None:
            try:
                vecs = embed_fn([cleaned_chunk])
                return cleaned_chunk, cosine_similarity_vectors(claim_vector, vecs[0])
            except Exception:
                pass
        return cleaned_chunk, None

    windows: List[str] = []
    for i, sent in enumerate(sentences):
        if i + 1 < len(sentences):
            pair = f"{sent} {sentences[i + 1]}".strip()
            if len(pair.split()) <= 110:
                windows.append(pair)
        if len(sent.split()) >= 5:
            windows.append(sent)

    if not windows:
        return cleaned_chunk, None

    scored_windows = []
    for w in windows:
        lex = lexical_overlap(claim, w)
        kw = phrase_match_score(claim, w, claim_keywords=claim_keywords)
        scored_windows.append((w, 0.55 * kw + 0.45 * lex))

    scored_windows.sort(key=lambda x: x[1], reverse=True)
    top_candidates = [w for w, _ in scored_windows[:6]]

    if embed_fn is not None and claim_vector is not None:
        try:
            cand_vecs = embed_fn(top_candidates)
            best_idx = 0
            best_combined = -1.0
            cos_scores = []
            for idx, (win, vec) in enumerate(zip(top_candidates, cand_vecs)):
                cos = cosine_similarity_vectors(claim_vector, vec)
                cos_scores.append(cos)
                kw = phrase_match_score(claim, win, claim_keywords=claim_keywords)
                combined = 0.80 * cos + 0.20 * kw
                if combined > best_combined:
                    best_combined = combined
                    best_idx = idx
            return top_candidates[best_idx], round(cos_scores[best_idx], 4)
        except Exception:
            pass

    return top_candidates[0], None


def calculate_evidence_weight(
    claim: str,
    evidence: Dict[str, Any],
    claim_keywords: Optional[List[str]] = None,
) -> float:
    semantic = get_semantic_score(evidence)
    trust = get_evidence_trust(evidence)
    text = evidence.get("focused_text") or evidence.get("text", "")
    lexical = lexical_overlap(claim, text)
    phrase = phrase_match_score(claim, text, claim_keywords=claim_keywords)

    weight = (
        semantic * 0.45
        + trust * 0.25
        + lexical * 0.15
        + phrase * 0.15
    )
    return max(0.0, min(weight, 1.0))


def softmax(values: Any) -> np.ndarray:
    values = np.asarray(values, dtype=np.float32)
    values = values - np.max(values)
    exponentials = np.exp(values)
    total = np.sum(exponentials)
    if total == 0:
        return np.array([0.0, 0.0, 1.0], dtype=np.float32)
    return exponentials / total


def convert_nli_output(prediction: Any) -> Dict[str, float]:
    prediction = np.asarray(prediction, dtype=np.float32)
    prediction = np.squeeze(prediction)

    if prediction.ndim == 1 and len(prediction) == 3:
        total = float(np.sum(prediction))
        if np.all(prediction >= 0) and np.all(prediction <= 1) and abs(total - 1.0) < 0.01:
            probabilities = prediction
        else:
            probabilities = softmax(prediction)

        mapped = {"contradiction": 0.0, "entailment": 0.0, "neutral": 0.0}
        for idx, label_name in LABEL_MAPPING.items():
            mapped[label_name] = float(probabilities[idx])

        probability_total = mapped["contradiction"] + mapped["entailment"] + mapped["neutral"]
        if probability_total <= 0:
            return {"contradiction": 0.0, "entailment": 0.0, "neutral": 1.0}

        return {
            "contradiction": mapped["contradiction"] / probability_total,
            "entailment": mapped["entailment"] / probability_total,
            "neutral": mapped["neutral"] / probability_total,
        }

    return {"contradiction": 0.0, "entailment": 0.0, "neutral": 1.0}


def remove_duplicate_evidence(evidence_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    unique = []
    seen = set()
    for item in evidence_items:
        text = normalize_text(item.get("text", ""))
        url = normalize_text(item.get("url", ""))
        key = (url, text)
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def filter_evidence(
    claim: str,
    evidence_items: List[Dict[str, Any]],
    claim_keywords: Optional[List[str]] = None,
    embed_fn: Optional[Callable[[List[str]], List[List[float]]]] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    relevant = []
    ignored = []

    claim_vector = None
    if embed_fn is not None:
        try:
            claim_vector = embed_fn([strip_markdown_formatting(claim)])[0]
        except Exception:
            claim_vector = None

    for evidence in evidence_items:
        semantic_score = get_semantic_score(evidence)
        trust_score = get_evidence_trust(evidence)

        if semantic_score < NLI_MIN_SEMANTIC_SCORE:
            print("Evidence rejected:", "semantic score too low", semantic_score)
            ignored.append({**evidence, "ignore_reason": "semantic_score_too_low"})
            continue

        if trust_score < MIN_TRUST_SCORE:
            print("Evidence rejected:", "trust score too low", trust_score)
            ignored.append({**evidence, "ignore_reason": "trust_score_too_low"})
            continue

        item = dict(evidence)
        raw_text = item.get("text", "")
        focused_text, sent_cos = select_best_evidence_passage(
            claim,
            raw_text,
            claim_keywords=claim_keywords,
            embed_fn=embed_fn,
            claim_vector=claim_vector,
        )
        effective_text = focused_text or raw_text
        effective_cos = max(semantic_score, sent_cos) if sent_cos is not None else semantic_score

        lexical_score = lexical_overlap(claim, effective_text)
        phrase_bonus = phrase_match_score(claim, effective_text, claim_keywords=claim_keywords)
        factual_check = analyze_factual_consistency(claim, effective_text)

        item["focused_text"] = effective_text
        item["cosine_similarity"] = round(effective_cos, 4)
        item["sentence_cosine_similarity"] = round(sent_cos, 4) if sent_cos is not None else round(semantic_score, 4)
        item["semantic_score"] = round(effective_cos, 4)
        item["trust_score"] = round(trust_score, 4)
        item["trust_level"] = item.get("trust_level", get_trust_level(trust_score))
        item["lexical_score"] = round(lexical_score, 4)
        item["phrase_bonus"] = round(phrase_bonus, 4)
        item["factual_check"] = factual_check
        item["evidence_weight"] = round(
            calculate_evidence_weight(claim, item, claim_keywords=claim_keywords), 4
        )

        relevant.append(item)

    relevant.sort(
        key=lambda x: (
            x.get("evidence_weight", 0.0),
            x.get("cosine_similarity", 0.0),
        ),
        reverse=True,
    )

    relevant = relevant[:NLI_MAX_EVIDENCE]
    return relevant, ignored


def compute_hallucination_metrics(
    verdict: str,
    entailment: float,
    contradiction: float,
    neutral: float,
    cosine_similarity: float,
    keyword_overlap: float,
    numeric_consistency: Optional[float],
    numeric_conflict: bool,
    source_agreement: float,
    evidence_used: int,
) -> Tuple[float, str]:
    """
    Compute calibrated Hallucination Score (0-100%) and Risk Level.
    Distinguishes verified hallucinations (CONTRADICTED) from unverified claims
    (INSUFFICIENT EVIDENCE) and grounded claims (SUPPORTED / PARTIALLY SUPPORTED).
    """
    if evidence_used == 0 or verdict == "INSUFFICIENT EVIDENCE":
        return 50.0, "UNVERIFIED"

    if verdict == "SUPPORTED":
        # Grounded claim: low hallucination risk bounded cleanly
        raw_risk = (
            contradiction * 0.60
            + max(0.0, 1.0 - max(entailment, cosine_similarity)) * 0.25
            + max(0.0, 1.0 - keyword_overlap) * 0.15
        )
        if source_agreement >= 0.70:
            raw_risk *= 0.85
        hallucination_score = round(max(1.0, min(18.0, raw_risk * 100.0)), 2)
        level = "NONE" if hallucination_score < 15.0 else "LOW"
        return hallucination_score, level

    if verdict == "PARTIALLY SUPPORTED":
        raw_risk = (
            contradiction * 0.55
            + (1.0 - max(entailment, cosine_similarity * 0.85)) * 0.30
            + (1.0 - keyword_overlap) * 0.15
        )
        if contradiction < 0.20:
            hallucination_score = round(max(12.0, min(28.0, raw_risk * 85.0)), 2)
            return hallucination_score, "LOW"
        hallucination_score = round(max(22.0, min(48.0, raw_risk * 100.0)), 2)
        level = "LOW" if hallucination_score < 35.0 else "MODERATE"
        return hallucination_score, level

    # CONTRADICTED
    raw_risk = (
        contradiction * 0.65
        + (1.0 - entailment) * 0.25
        + (1.0 - max(0.0, min(1.0, cosine_similarity))) * 0.10
    )
    if numeric_conflict:
        raw_risk = max(raw_risk, 0.78)
    hallucination_score = round(max(65.0, min(99.5, raw_risk * 100.0)), 2)
    return hallucination_score, "HIGH"


STATUS_DISPLAY_MAP = {
    "SUPPORTED": "VERIFIED",
    "CONTRADICTED": "INCORRECT",
    "PARTIALLY SUPPORTED": "PARTIALLY CORRECT",
    "INSUFFICIENT EVIDENCE": "UNVERIFIED",
}


def map_verdict_to_status(verdict: str, needs_context: bool = False) -> str:
    if verdict == "INSUFFICIENT EVIDENCE" and needs_context:
        return "CONTEXT REQUIRED"
    return STATUS_DISPLAY_MAP.get(verdict, "UNVERIFIED")


def verify_claim_against_evidence(
    claim: str,
    evidence_items: List[Dict[str, Any]],
    embed_fn: Optional[Callable[[List[str]], List[List[float]]]] = None,
    claim_keywords: Optional[List[str]] = None,
    needs_context: bool = False,
) -> Dict[str, Any]:
    default_status = "CONTEXT REQUIRED" if needs_context else "UNVERIFIED"
    default_reason = (
        "This claim contains unresolved references and requires surrounding context to verify."
        if needs_context
        else "Insufficient reliable evidence was found to verify this claim."
    )
    empty_response = {
        "contradiction": 0.0,
        "entailment": 0.0,
        "neutral": 1.0,
        "verdict": "INSUFFICIENT EVIDENCE",
        "verification_status": default_status,
        "evidence_used": 0,
        "evidence_ignored": 0,
        "evidence_details": [],
        "nli_evidence": [],
        "source_agreement": 0.0,
        "supporting_sources": 0,
        "contradicting_sources": 0,
        "cosine_similarity": 0.0,
        "avg_cosine_similarity": 0.0,
        "keyword_overlap": 0.0,
        "lexical_overlap": 0.0,
        "numeric_consistency": None,
        "numeric_conflict": False,
        "hallucination_score": 50.0,
        "hallucination_level": "UNVERIFIED",
        "evidence_reason": default_reason,
    }

    if not claim or not evidence_items:
        return empty_response

    clean_claim = strip_markdown_formatting(normalize_unicode_text(claim, preserve_newlines=False)) or claim
    effective_keywords = claim_keywords if claim_keywords else extract_claim_keywords(clean_claim, max_keywords=8)

    evidence_items = remove_duplicate_evidence(evidence_items)
    relevant, ignored = filter_evidence(
        clean_claim,
        evidence_items,
        claim_keywords=effective_keywords,
        embed_fn=embed_fn,
    )

    print()
    print("NLI EVIDENCE FILTER")
    print("Input evidence:", len(evidence_items))
    print("Relevant evidence:", len(relevant))
    print("Ignored evidence:", len(ignored))

    if not relevant:
        res = dict(empty_response)
        res["evidence_ignored"] = len(ignored)
        return res

    pairs = [
        [item.get("focused_text") or item.get("text", ""), clean_claim]
        for item in relevant
    ]

    raw_predictions = model.predict(pairs, apply_softmax=False)
    claim_has_neg = bool(set(normalize_text(clean_claim).split()) & NEGATION_WORDS)
    aff_claim = ""
    if claim_has_neg:
        aff_claim = re.sub(r"^\s*(?:no|yes)[,!\s]+", "", clean_claim, flags=re.IGNORECASE)
        aff_claim = re.sub(r"\b(?:not|never|no)\b\s*", "", aff_claim, flags=re.IGNORECASE).strip()

    details = []
    for item, prediction in zip(relevant, raw_predictions):
        probabilities = convert_nli_output(prediction)
        fc = item.get("factual_check", {})

        c_prob = probabilities["contradiction"]
        e_prob = probabilities["entailment"]
        n_prob = probabilities["neutral"]

        cos_sim = item["cosine_similarity"]
        kw_score = item["phrase_bonus"]
        topical_overlap = max(kw_score, item["lexical_score"])

        # Guard 1: Off-topic / low-overlap or ungrounded NLI contradiction damping.
        if (cos_sim < 0.55 or topical_overlap < 0.30) and c_prob > 0.25:
            damp = c_prob * 0.70
            c_prob -= damp
            n_prob += damp
        elif not fc.get("numeric_conflict") and not fc.get("negation_mismatch") and cos_sim < 0.65 and c_prob > 0.35 and e_prob < 0.35:
            damp = c_prob * 0.45
            c_prob -= damp
            n_prob += damp

        # Guard 1b: For negated/corrective claims ("No, X is not Y"), only accept high contradiction
        # if the evidence actually entails the affirmative ("X is Y")
        if claim_has_neg and aff_claim and c_prob > 0.35 and not fc.get("numeric_conflict"):
            ev_txt = item.get("focused_text") or item.get("text", "")
            aff_probs = convert_nli_output(model.predict([[ev_txt, aff_claim]], apply_softmax=False)[0])
            if aff_probs["entailment"] < 0.50:
                damp = c_prob * 0.80
                c_prob -= damp
                n_prob += damp

        # Guard 2: Only reinforce contradiction for genuine unit/year conflicts on high-alignment evidence
        if (
            fc.get("numeric_conflict")
            and cos_sim >= 0.60
            and topical_overlap >= 0.40
            and e_prob < 0.45
        ):
            boost = min(0.30, n_prob * 0.60)
            c_prob = min(1.0, c_prob + boost)
            n_prob = max(0.0, n_prob - boost)

        tot = c_prob + e_prob + n_prob
        if tot > 0:
            c_prob, e_prob, n_prob = c_prob / tot, e_prob / tot, n_prob / tot

        detail = {
            "cosine_similarity": round(cos_sim, 4),
            "sentence_cosine_similarity": round(item.get("sentence_cosine_similarity", cos_sim), 4),
            "semantic_score": round(item["semantic_score"], 4),
            "trust_score": round(item["trust_score"], 4),
            "lexical_score": round(item["lexical_score"], 4),
            "phrase_bonus": round(kw_score, 4),
            "keyword_overlap": round(kw_score, 4),
            "topical_overlap": round(topical_overlap, 4),
            "evidence_weight": round(item["evidence_weight"], 4),
            "numeric_consistency": fc.get("numeric_consistency"),
            "numeric_conflict": bool(fc.get("numeric_conflict", False) and cos_sim >= 0.55 and topical_overlap >= 0.35),
            "negation_mismatch": bool(fc.get("negation_mismatch", False)),
            "contradiction": round(c_prob, 4),
            "entailment": round(e_prob, 4),
            "neutral": round(n_prob, 4),
            "focused_text": item.get("focused_text", item.get("text", "")),
            "text": item.get("text", ""),
            "title": item.get("title", ""),
            "url": item.get("url", ""),
            "domain": item.get("domain", ""),
            "trust_level": item.get("trust_level", ""),
            "source_type": item.get("source_type", ""),
        }
        details.append(detail)

    # Only count evidence with meaningful topical overlap when deciding contradiction vs support
    topical_details = [
        d for d in details
        if d["cosine_similarity"] >= 0.48 and d["topical_overlap"] >= 0.28
    ]
    eval_details = topical_details if topical_details else details

    total_weight = sum(max(d["evidence_weight"], 0.01) for d in eval_details) or 1.0
    contradiction = sum(d["contradiction"] * max(d["evidence_weight"], 0.01) for d in eval_details) / total_weight
    entailment = sum(d["entailment"] * max(d["evidence_weight"], 0.01) for d in eval_details) / total_weight
    neutral = sum(d["neutral"] * max(d["evidence_weight"], 0.01) for d in eval_details) / total_weight

    total_probability = contradiction + entailment + neutral
    if total_probability > 0:
        contradiction /= total_probability
        entailment /= total_probability
        neutral /= total_probability

    strong_support = [
        d for d in eval_details
        if (d["entailment"] >= 0.55 and d["evidence_weight"] >= 0.45 and d["contradiction"] < 0.22)
        or (d["cosine_similarity"] >= 0.68 and d["topical_overlap"] >= 0.45 and d["contradiction"] < 0.22)
    ]
    strong_contradiction = [
        d for d in topical_details
        if d["contradiction"] >= 0.72
        and d["cosine_similarity"] >= 0.58
        and d["topical_overlap"] >= 0.38
        and d["contradiction"] > d["entailment"] + 0.20
    ]

    best_entail = max(d["entailment"] for d in eval_details)
    best_cos = max(d["cosine_similarity"] for d in details)
    avg_cos = sum(d["cosine_similarity"] * max(d["evidence_weight"], 0.01) for d in eval_details) / total_weight
    best_kw = max(d["topical_overlap"] for d in details)
    best_lex = max(d["lexical_score"] for d in details)
    num_vals = [d["numeric_consistency"] for d in eval_details if d["numeric_consistency"] is not None]
    best_num_consistency = max(num_vals) if num_vals else None
    any_num_conflict = any(
        d["numeric_conflict"] and d["cosine_similarity"] >= 0.60 and d["topical_overlap"] >= 0.40 and d["entailment"] < 0.45
        for d in eval_details
    ) and (best_num_consistency is None or best_num_consistency < 0.5)

    # Calibrated verdict logic combining NLI + Semantic Cosine + Keyword/Numeric grounding
    if strong_contradiction and (not strong_support or contradiction >= entailment + 0.15):
        verdict = "CONTRADICTED"
    elif contradiction >= 0.65 and contradiction > entailment + 0.15 and bool(topical_details):
        verdict = "CONTRADICTED"
    elif any_num_conflict and contradiction >= 0.25 and entailment < 0.25:
        verdict = "CONTRADICTED"
    elif strong_support and not strong_contradiction:
        verdict = "SUPPORTED"
    elif (entailment >= 0.48 or best_entail >= 0.55) and entailment >= contradiction + 0.08 and contradiction < 0.22:
        verdict = "SUPPORTED"
    elif (
        best_cos >= 0.60
        and best_kw >= 0.40
        and contradiction < 0.18
        and (entailment >= 0.20 or best_entail >= 0.30)
        and entailment >= contradiction
        and not any_num_conflict
    ):
        verdict = "SUPPORTED"
    elif (
        best_cos >= 0.70
        and best_kw >= 0.50
        and contradiction < 0.18
        and not any_num_conflict
    ):
        verdict = "SUPPORTED"
    elif strong_support and strong_contradiction:
        verdict = "PARTIALLY SUPPORTED"
    elif entailment >= 0.25 and contradiction >= 0.25:
        verdict = "PARTIALLY SUPPORTED"
    elif (
        best_cos >= 0.45
        and best_kw >= 0.28
        and contradiction < 0.30
        and (entailment >= 0.15 or best_cos >= 0.54)
    ):
        verdict = "PARTIALLY SUPPORTED"
    else:
        verdict = "INSUFFICIENT EVIDENCE"

    supporting_sources = set()
    contradicting_sources = set()
    for detail in eval_details:
        source = detail.get("domain") or detail.get("url")
        if not source:
            continue
        if detail["entailment"] >= 0.50 or (
            detail["cosine_similarity"] >= 0.65 and detail["keyword_overlap"] >= 0.45 and detail["contradiction"] < 0.20
        ):
            supporting_sources.add(source)
        if detail["contradiction"] >= 0.60 and detail["cosine_similarity"] >= 0.55 and detail["keyword_overlap"] >= 0.35:
            contradicting_sources.add(source)

    total_sources = len(supporting_sources) + len(contradicting_sources)
    if total_sources > 0:
        if len(contradicting_sources) > len(supporting_sources):
            source_agreement = len(contradicting_sources) / total_sources
        elif len(supporting_sources) > len(contradicting_sources):
            source_agreement = len(supporting_sources) / total_sources
        else:
            source_agreement = 0.5
    else:
        source_agreement = 0.0

    contradiction = round(contradiction, 4)
    entailment = round(entailment, 4)
    neutral = round(neutral, 4)
    source_agreement = round(source_agreement, 4)

    hallucination_score, hallucination_level = compute_hallucination_metrics(
        verdict=verdict,
        entailment=entailment,
        contradiction=contradiction,
        neutral=neutral,
        cosine_similarity=best_cos,
        keyword_overlap=best_kw,
        numeric_consistency=best_num_consistency,
        numeric_conflict=any_num_conflict,
        source_agreement=source_agreement,
        evidence_used=len(details),
    )

    verification_status = map_verdict_to_status(verdict, needs_context=needs_context)

    top_detail = eval_details[0] if eval_details else details[0]
    excerpt = (top_detail.get("focused_text") or top_detail.get("text") or "").strip()
    if len(excerpt) > 180:
        excerpt = excerpt[:177].rstrip() + "..."
    source_label = top_detail.get("title") or top_detail.get("domain") or "Trusted source"
    if verdict == "CONTRADICTED" and any_num_conflict:
        evidence_reason = f"Contradicted by {source_label} (numeric/date mismatch, cos {best_cos:.2f}): \"{excerpt}\""
    elif verdict == "CONTRADICTED":
        evidence_reason = f"Contradicted by {source_label} (contra {contradiction:.0%}, cos {best_cos:.2f}): \"{excerpt}\""
    elif verdict == "SUPPORTED":
        evidence_reason = f"Supported by {source_label} (entail {entailment:.0%}, cos {best_cos:.2f}): \"{excerpt}\""
    elif verdict == "PARTIALLY SUPPORTED":
        evidence_reason = f"Partially supported by {source_label} (cos {best_cos:.2f}): \"{excerpt}\""
    elif needs_context:
        evidence_reason = f"Requires additional surrounding context; closest match in {source_label} (cos {best_cos:.2f}): \"{excerpt}\""
    else:
        evidence_reason = f"Insufficient direct evidence in {source_label} (cos {best_cos:.2f}): \"{excerpt}\""

    print()
    print("NLI SCORES:")
    print("Contradiction:", contradiction)
    print("Entailment:", entailment)
    print("Neutral:", neutral)
    print("Cosine similarity:", round(best_cos, 4))
    print("Hallucination score:", hallucination_score, f"({hallucination_level})")
    print("FINAL VERDICT:", verdict, f"[{verification_status}]")

    return {
        "contradiction": contradiction,
        "entailment": entailment,
        "neutral": neutral,
        "verdict": verdict,
        "verification_status": verification_status,
        "evidence_used": len(details),
        "evidence_ignored": len(ignored),
        "evidence_details": details,
        "nli_evidence": details,
        "source_agreement": source_agreement,
        "supporting_sources": len(supporting_sources),
        "contradicting_sources": len(contradicting_sources),
        "cosine_similarity": round(best_cos, 4),
        "avg_cosine_similarity": round(avg_cos, 4),
        "keyword_overlap": round(best_kw, 4),
        "lexical_overlap": round(best_lex, 4),
        "numeric_consistency": round(best_num_consistency, 4) if best_num_consistency is not None else None,
        "numeric_conflict": any_num_conflict,
        "hallucination_score": hallucination_score,
        "hallucination_level": hallucination_level,
        "evidence_reason": evidence_reason,
    }


def classify_verdict(entailment: Any, contradiction: Any, neutral: Any) -> str:
    entailment = safe_float(entailment)
    contradiction = safe_float(contradiction)
    _ = safe_float(neutral)

    if contradiction >= 0.70:
        return "CONTRADICTED"
    if entailment >= 0.70:
        return "SUPPORTED"
    if entailment >= 0.35 and contradiction >= 0.35:
        return "PARTIALLY SUPPORTED"
    if contradiction >= 0.55 and contradiction > entailment:
        return "CONTRADICTED"
    if entailment >= 0.55 and entailment > contradiction:
        return "SUPPORTED"
    return "INSUFFICIENT EVIDENCE"
