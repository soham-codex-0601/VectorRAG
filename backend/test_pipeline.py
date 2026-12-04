import sys
import types
import unittest
from unittest.mock import MagicMock

from backend.text_processor import (
    chunk_response_content,
    extract_claims_from_response,
    extract_important_keywords,
    normalize_unicode_text,
    sanitize_search_query,
)
from backend.trusted_sources import get_trust_score, is_trusted


class TestTextProcessorAndCoverage(unittest.TestCase):
    def test_preserves_emojis_unicode_and_formatting(self):
        sample = (
            "# Overview 🌍\n"
            "• Café culture in Paris dates back to 1686 ☕.\n"
            "• The temperature reaches 100°C at sea level 🔥.\n"
            "• Price is €50 or ₹4,500 💰.\n"
            "• भारत में विज्ञान और प्रौद्योगिकी का तेजी से विकास हुआ है। 🚀\n"
        )
        normalized = normalize_unicode_text(sample, preserve_newlines=True)
        self.assertIn("🌍", normalized)
        self.assertIn("☕", normalized)
        self.assertIn("°C", normalized)
        self.assertIn("€50", normalized)
        self.assertIn("₹4,500", normalized)
        self.assertIn("भारत", normalized)
        self.assertIn("\n", normalized)

        extracted = extract_claims_from_response(sample, max_claims=10, randomize_selection=False)
        joined_claims = " ".join(c["claim"] for c in extracted["claims"])
        self.assertIn("☕", joined_claims)
        self.assertIn("100°C", joined_claims)
        self.assertIn("€50", joined_claims)
        self.assertIn("भारत", joined_claims)

        query = sanitize_search_query("The temperature reaches 100°C at sea level 🔥")
        self.assertIn("100", query)
        self.assertIn("temperature", query)

    def test_whole_content_coverage_beyond_top_8_sentences(self):
        # Build a 30-sentence response spanning 5 distinct sections (beginning, middle, end)
        sections = [
            "## Section 1: Astronomy 🪐\n"
            "Mercury is the closest planet to the Sun in the Solar System.\n"
            "Venus has a dense carbon dioxide atmosphere that traps heat.\n"
            "Earth orbits the Sun once every 365.256 days.\n"
            "Mars has two small moons named Phobos and Deimos.\n"
            "Jupiter is the largest planet by mass in the Solar System.\n"
            "Saturn is famous for its icy planetary ring system.\n",

            "## Section 2: Biology 🧬\n"
            "DNA carries genetic instructions inside living organisms.\n"
            "Mitochondria generate most of the cell's supply of adenosine triphosphate.\n"
            "Photosynthesis converts sunlight into chemical energy in plants.\n"
            "Hemoglobin transports oxygen in human red blood cells.\n"
            "Enzymes act as biological catalysts to speed up reactions.\n"
            "Ribosomes synthesize proteins from messenger RNA templates.\n",

            "## Section 3: Computing 💻\n"
            "Python was created by Guido van Rossum and released in 1991.\n"
            "TCP/IP provides end-to-end data communication across networks.\n"
            "Solid-state drives store data using non-volatile flash memory.\n"
            "Public-key cryptography uses paired public and private keys.\n"
            "HTTP status code 404 indicates that a requested resource was not found.\n"
            "Docker packages applications into isolated lightweight containers.\n",

            "## Section 4: History 🏛️\n"
            "The printing press was introduced in Europe by Johannes Gutenberg around 1440.\n"
            "The Apollo 11 mission landed astronauts on the Moon in July 1969.\n"
            "The Magna Carta was sealed in England in 1215.\n"
            "Marie Curie won Nobel Prizes in both Physics and Chemistry.\n"
            "The Rosetta Stone helped scholars decipher Egyptian hieroglyphs.\n"
            "Alan Turing formalized computation with the Turing machine in 1936.\n",

            "## Section 5: Geography 🗺️\n"
            "The Nile and Amazon are among the longest rivers on Earth.\n"
            "Mount Everest rises 8,848.86 meters above sea level.\n"
            "The Pacific Ocean is the largest and deepest oceanic division.\n"
            "Antarctica contains roughly 90 percent of the world's ice.\n"
            "Tokyo is the capital and most populous metropolitan area of Japan.\n"
            "The Sahara is the largest hot desert in the world.\n",
        ]
        full_response = "\n".join(sections)

        chunks = chunk_response_content(full_response, target_words=70, max_words=110)
        self.assertGreaterEqual(len(chunks), 4)

        # Even if max_claims=12 (< 30 sentences), claims must come from ALL chunks (start, middle, end)
        extracted = extract_claims_from_response(
            full_response,
            max_claims=12,
            randomize_selection=True,
            seed=42,
        )
        chunk_indices = {c["chunk_index"] for c in extracted["claims"]}
        self.assertEqual(chunk_indices, set(range(len(chunks))))
        self.assertEqual(len(extracted["claims"]), 12)

        # Ensure keywords are captured from across the whole document
        keywords = extract_important_keywords(full_response, chunks=chunks, max_keywords=18, seed=42)
        self.assertGreaterEqual(len(keywords), 10)
        joined_kw = " ".join(keywords)
        self.assertTrue(
            any(k in joined_kw for k in ("1969", "apollo", "turing", "everest", "mitochondria", "python")),
            f"Expected whole-document keywords, got: {keywords}",
        )


class TestTrustedSources(unittest.TestCase):
    def test_domain_trust_tiers(self):
        self.assertEqual(get_trust_score("https://science.nasa.gov/earth/"), 1.0)
        self.assertGreaterEqual(get_trust_score("https://en.wikipedia.org/wiki/Earth"), 0.75)
        self.assertTrue(is_trusted("https://docs.python.org/3/library/"))
        self.assertTrue(is_trusted("https://www.britannica.com/science/Earth"))
        self.assertTrue(is_trusted("https://www.reuters.com/world/"))
        self.assertTrue(is_trusted("https://www.mayoclinic.org/diseases-conditions"))
        self.assertTrue(is_trusted("https://developer.mozilla.org/en-US/docs/Web"))
        self.assertTrue(is_trusted("https://arxiv.org/abs/2301.00001"))
        self.assertFalse(is_trusted("https://example.com/article"))
        self.assertFalse(is_trusted("https://www.reddit.com/r/science/"))


class TestVerifierWithMockModel(unittest.TestCase):
    def setUp(self):
        # Provide a stub sentence_transformers module if not installed in this Python env
        self._orig_st = sys.modules.get("sentence_transformers")
        if "sentence_transformers" not in sys.modules:
            stub_mod = types.ModuleType("sentence_transformers")

            class StubCrossEncoder:
                def __init__(self, *args, **kwargs):
                    pass

                def predict(self, pairs, apply_softmax=False):
                    # Deterministic logits: [contradiction, entailment, neutral]
                    out = []
                    for ev, cl in pairs:
                        if "30 days" in cl and "365" in ev:
                            out.append([4.0, -2.0, -1.0])
                        elif "off-topic" in ev.lower():
                            # Simulate MNLI false contradiction on an off-topic chunk
                            out.append([3.5, -2.0, -1.0])
                        elif "paraphrase" in cl.lower() or "chlorophyll" in cl.lower():
                            # Simulate NLI neutral-leaning output on a valid paraphrased claim
                            out.append([-1.2, 0.7, 1.1])
                        elif "revolves around the sun" in cl.lower() and "orbit" in ev.lower():
                            out.append([-2.0, 4.0, -1.0])
                        elif "python 3" in cl.lower() and "python" in ev.lower():
                            out.append([-1.5, 2.2, 0.2])
                        else:
                            out.append([-1.0, -1.0, 3.0])
                    return out

            stub_mod.CrossEncoder = StubCrossEncoder
            sys.modules["sentence_transformers"] = stub_mod

        import importlib
        import backend.verifier as verifier_mod
        importlib.reload(verifier_mod)
        self.verifier = verifier_mod

    def tearDown(self):
        if self._orig_st is None:
            sys.modules.pop("sentence_transformers", None)
        else:
            sys.modules["sentence_transformers"] = self._orig_st

    def test_supported_contradicted_and_hallucination_parameters(self):
        res_ok = self.verifier.verify_claim_against_evidence(
            "The Earth revolves around the Sun.",
            [{
                "text": "Earth revolves in orbit around the Sun and completes one orbit in approximately 365 days.",
                "semantic_score": 0.82,
                "trust_score": 1.0,
                "trust_level": "very_high",
                "title": "NASA",
                "url": "https://science.nasa.gov/",
            }],
        )
        self.assertEqual(res_ok["verdict"], "SUPPORTED")
        self.assertGreaterEqual(res_ok["cosine_similarity"], 0.80)
        self.assertLess(res_ok["hallucination_score"], 25.0)
        self.assertEqual(res_ok["hallucination_level"], "NONE")

        res_bad = self.verifier.verify_claim_against_evidence(
            "The Earth takes 30 days to revolve around the Sun.",
            [{
                "text": "Earth revolves around the Sun and takes approximately 365 days to complete one orbit.",
                "semantic_score": 0.78,
                "trust_score": 1.0,
                "trust_level": "very_high",
                "title": "NASA",
                "url": "https://science.nasa.gov/",
            }],
        )
        self.assertEqual(res_bad["verdict"], "CONTRADICTED")
        self.assertTrue(res_bad["numeric_conflict"])
        self.assertGreaterEqual(res_bad["hallucination_score"], 65.0)
        self.assertEqual(res_bad["hallucination_level"], "HIGH")

        res_low = self.verifier.verify_claim_against_evidence(
            "The Earth revolves around the Sun.",
            [{
                "text": "The Earth has one natural satellite called the Moon.",
                "semantic_score": 0.25,
                "trust_level": "very_high",
                "title": "NASA",
                "url": "https://science.nasa.gov/",
            }],
        )
        self.assertEqual(res_low["verdict"], "INSUFFICIENT EVIDENCE")
        self.assertEqual(res_low["evidence_ignored"], 1)

        # Also test sentence-level window extraction + embed_fn cosine similarity
        def fake_embed_fn(texts):
            vecs = []
            for t in texts:
                if "365" in t or "revolve" in t.lower() or "orbit" in t.lower():
                    vecs.append([1.0, 0.0, 0.0])
                else:
                    vecs.append([0.0, 1.0, 0.0])
            return vecs

        res_window = self.verifier.verify_claim_against_evidence(
            "The Earth revolves around the Sun.",
            [{
                "text": (
                    "Mars is the fourth planet from the Sun. "
                    "Venus is very hot. "
                    "Earth revolves in orbit around the Sun and completes one orbit in approximately 365 days. "
                    "Jupiter has many moons."
                ),
                "semantic_score": 0.45,
                "trust_score": 1.0,
                "trust_level": "very_high",
                "title": "NASA",
                "url": "https://science.nasa.gov/",
            }],
            embed_fn=fake_embed_fn,
        )
        self.assertEqual(res_window["verdict"], "SUPPORTED")
        self.assertGreaterEqual(res_window["cosine_similarity"], 0.99)

    def test_no_false_hallucinations_on_valid_claims(self):
        # 1. Valid claim alongside an off-topic chunk that triggers high NLI contradiction
        res_noisy = self.verifier.verify_claim_against_evidence(
            "The Earth revolves around the Sun.",
            [
                {
                    "text": "Earth revolves in orbit around the Sun and completes one orbit in 365 days.",
                    "semantic_score": 0.85,
                    "trust_score": 1.0,
                    "title": "NASA",
                    "url": "https://science.nasa.gov/earth",
                },
                {
                    "text": "Off-topic chunk about ocean tides and lunar phases.",
                    "semantic_score": 0.35,
                    "trust_score": 0.78,
                    "title": "Wiki",
                    "url": "https://en.wikipedia.org/wiki/Tide",
                },
            ],
        )
        self.assertEqual(res_noisy["verdict"], "SUPPORTED")
        self.assertLess(res_noisy["hallucination_score"], 25.0)

        # 2. Valid claim with version number + Wikipedia citations [1][2] should NOT trigger numeric_conflict
        res_nums = self.verifier.verify_claim_against_evidence(
            "Python 3 supports asynchronous programming with asyncio.",
            [{
                "text": "Python [1] was created in 1991 [2] and modern Python 3 includes the asyncio library for asynchronous programming.",
                "semantic_score": 0.80,
                "trust_score": 0.90,
                "title": "Python Docs",
                "url": "https://docs.python.org/3/",
            }],
        )
        self.assertEqual(res_nums["verdict"], "SUPPORTED")
        self.assertFalse(res_nums["numeric_conflict"])

        # 3. Valid paraphrased claim with high cosine similarity + neutral-leaning NLI should NOT be 0% / hallucinated
        res_para = self.verifier.verify_claim_against_evidence(
            "Plants convert sunlight into energy using chlorophyll.",
            [{
                "text": "Chlorophyll allows plants to absorb energy from sunlight during photosynthesis.",
                "semantic_score": 0.78,
                "trust_score": 0.82,
                "title": "Britannica",
                "url": "https://www.britannica.com/science/photosynthesis",
            }],
        )
        self.assertEqual(res_para["verdict"], "SUPPORTED")
        self.assertEqual(res_para["verification_status"], "VERIFIED")
        self.assertLess(res_para["hallucination_score"], 25.0)

    def test_compound_claims_opinions_and_context_resolution(self):
        # Test Case 7 & 9: Multi-claim sentences + opinions mixed with factual statements
        mixed_text = (
            "I think Python is the most enjoyable programming language to learn.\n"
            "You should consider trying dark mode in your editor.\n"
            "Python was created by Guido van Rossum in 1991, whereas Java was released by Sun Microsystems in 1995.\n"
            "It is widely used for web development and data science.\n"
        )
        extracted = extract_claims_from_response(mixed_text, max_claims=15, randomize_selection=False)
        claims = extracted["claims"]
        plain_list = [c["claim"] for c in claims]

        # Opinions/advice should be excluded from factual claims
        self.assertFalse(any("enjoyable" in c for c in plain_list))
        self.assertFalse(any("dark mode" in c for c in plain_list))

        # Compound sentence should split into 2 independent factual claims
        self.assertTrue(any("Guido van Rossum" in c for c in plain_list))
        self.assertTrue(any("Sun Microsystems" in c for c in plain_list))

        # Test Case 5: Pronoun resolution from preceding sentence
        it_claim = next((c for c in claims if c["claim"].startswith("It is widely used")), None)
        self.assertIsNotNone(it_claim)
        self.assertFalse(it_claim["needs_context"])
        self.assertNotEqual(it_claim["verification_text"], it_claim["original_plain"])

        # Standalone unresolved pronoun with no antecedent triggers CONTEXT REQUIRED
        orphan = extract_claims_from_response("It takes about 30 days to complete.", max_claims=5)
        self.assertEqual(len(orphan["claims"]), 1)
        self.assertTrue(orphan["claims"][0]["needs_context"])

        res_ctx = self.verifier.verify_claim_against_evidence(
            orphan["claims"][0]["verification_text"],
            [],
            needs_context=orphan["claims"][0]["needs_context"],
        )
        self.assertEqual(res_ctx["verification_status"], "CONTEXT REQUIRED")

        # Test Case 4: Outdated/wrong year check
        res_outdated = self.verifier.verify_claim_against_evidence(
            "Python was released in 1980.",
            [{
                "text": "Python was first released in 1991 by Guido van Rossum.",
                "semantic_score": 0.78,
                "trust_score": 0.90,
                "title": "Python Docs",
                "url": "https://docs.python.org/",
            }],
        )
        self.assertTrue(res_outdated["numeric_conflict"])
        self.assertEqual(res_outdated["verification_status"], "INCORRECT")

        # Multi-year timeline evidence should not falsely trigger numeric_conflict
        res_timeline = self.verifier.verify_claim_against_evidence(
            "Python 3 supports asynchronous programming with asyncio.",
            [{
                "text": "Python 3 evolved rapidly across 2020 and 2023 releases with improved asyncio support.",
                "semantic_score": 0.78,
                "trust_score": 0.90,
                "title": "Python Docs",
                "url": "https://docs.python.org/3/",
            }],
        )
        self.assertFalse(res_timeline["numeric_conflict"])
        self.assertEqual(res_timeline["verdict"], "SUPPORTED")


if __name__ == "__main__":
    unittest.main()
