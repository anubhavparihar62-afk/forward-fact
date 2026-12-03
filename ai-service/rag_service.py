"""
rag_service.py — Forward Fact — The Narrative
=============================================

Retrieval-Augmented Generation retrieval layer.

Stage 1: MongoDB Atlas $vectorSearch over knowledge_corpus
  - numCandidates = 50, limit = 3, cosine similarity
  - Returns top matching official documents with scores

Stage 2 (Fallback): Google Fact Check Tools API
  - Triggered when the best vector search score < SIMILARITY_THRESHOLD (0.68)
  - Queries the Google Fact Check API for external fact-check articles

Auto-caching: retrieved results for a query are cached in MongoDB so that
identical or near-identical subsequent queries return instantly.
"""

import hashlib
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import List, Optional

import requests

from config import get_mongo_db, get_settings
from schemas import RetrievedDocument

log = logging.getLogger("forwardfact.rag")

settings = get_settings()

# Secondary citations must sit within this cosine/keyword-score window of the top hit.
CITATION_SCORE_WINDOW = 0.12
# Treat the top document as a confident scheme match above this score
# (or when it comes from an official source with an explicit verdict).
STRONG_SCHEME_SCORE = 0.55
_OFFICIAL_SOURCES = {"PIB Fact Check", "myScheme.gov.in", "india.gov.in"}
_CONTRADICTING_VERDICTS = {
    "TRUE": {"FALSE", "MISLEADING"},
    "FALSE": {"TRUE"},
    "MISLEADING": {"TRUE"},
    "PARTIALLY_TRUE": {"FALSE"},
}


def _verdicts_contradict(top_verdict: Optional[str], other_verdict: Optional[str]) -> bool:
    if not top_verdict or not other_verdict:
        return False
    top = str(top_verdict).upper().strip()
    other = str(other_verdict).upper().strip()
    if top == other:
        return False
    return other in _CONTRADICTING_VERDICTS.get(top, set())


def _is_strong_scheme_match(doc: RetrievedDocument) -> bool:
    score = float(doc.score or 0.0)
    if score >= STRONG_SCHEME_SCORE:
        return True
    if doc.source in _OFFICIAL_SOURCES and doc.verdict:
        return True
    return False


def filter_relevant_documents(
    docs: List[RetrievedDocument],
    score_window: float = CITATION_SCORE_WINDOW,
) -> List[RetrievedDocument]:
    """
    Keep the top hit always. Include later hits only when they are close in
    similarity AND (if the top hit is a strong scheme match) do not carry a
    contradicting verdict — so PM Vishwakarma is not cited under Sukanya.
    """
    if not docs:
        return docs
    top = docs[0]
    kept = [top]
    top_score = float(top.score or 0.0)
    strong = _is_strong_scheme_match(top)
    for doc in docs[1:]:
        other_score = float(doc.score or 0.0)
        if abs(other_score - top_score) > score_window:
            log.info(
                "  [cite-filter] drop score-gap  Δ=%.3f  title=%s",
                abs(other_score - top_score), (doc.title or "")[:50],
            )
            continue
        if strong and _verdicts_contradict(top.verdict, doc.verdict):
            log.info(
                "  [cite-filter] drop contradict  top=%s other=%s  title=%s",
                top.verdict, doc.verdict, (doc.title or "")[:50],
            )
            continue
        kept.append(doc)
    if len(kept) != len(docs):
        log.info("Citation filter: kept %d of %d documents", len(kept), len(docs))
    return kept


def filter_citation_payloads(
    citations: List[dict],
    evidence: List[RetrievedDocument],
    score_window: float = CITATION_SCORE_WINDOW,
) -> List[dict]:
    """Filter LLM / rule-based citation dicts using evidence scores and verdicts."""
    if not citations:
        return []
    kept_evidence = filter_relevant_documents(evidence, score_window=score_window)
    allowed_urls = {
        (d.source_url or "").strip().lower()
        for d in kept_evidence if d.source_url
    }
    allowed_titles = {
        (d.title or "").strip().lower()
        for d in kept_evidence if d.title
    }
    score_by_key = {}
    verdict_by_key = {}
    for d in evidence:
        for key in ((d.source_url or "").strip().lower(), (d.title or "").strip().lower()):
            if key:
                score_by_key[key] = float(d.score or 0.0)
                verdict_by_key[key] = d.verdict

    top = citations[0]
    out = [top]
    top_url = (top.get("url") or "").strip().lower()
    top_title = (top.get("title") or "").strip().lower()
    top_score = float(
        top.get("score")
        or score_by_key.get(top_url)
        or score_by_key.get(top_title)
        or (evidence[0].score if evidence else 0.0)
        or 0.0
    )
    top_verdict = (
        top.get("verdict")
        or verdict_by_key.get(top_url)
        or verdict_by_key.get(top_title)
        or (evidence[0].verdict if evidence else None)
    )
    strong = True
    if evidence:
        strong = _is_strong_scheme_match(evidence[0])

    for cit in citations[1:]:
        url = (cit.get("url") or "").strip().lower()
        title = (cit.get("title") or "").strip().lower()
        if url in allowed_urls or title in allowed_titles:
            out.append(cit)
            continue
        other_score = float(
            cit.get("score") or score_by_key.get(url) or score_by_key.get(title) or -1.0
        )
        if other_score < 0 or abs(other_score - top_score) > score_window:
            continue
        other_verdict = cit.get("verdict") or verdict_by_key.get(url) or verdict_by_key.get(title)
        if strong and _verdicts_contradict(top_verdict, other_verdict):
            continue
        out.append(cit)
    return out


# ──────────────────────────────────────────────────────────────
# Vector Search via MongoDB Atlas
# ──────────────────────────────────────────────────────────────

def vector_search(query_embedding: List[float],
                  language: str = "en") -> List[RetrievedDocument]:
    """
    Perform a MongoDB Atlas $vectorSearch on knowledge_corpus.
    Returns the top matching documents ranked by cosine similarity.
    """
    db = get_mongo_db()
    if db is None:
        log.warning("MongoDB unavailable — skipping vector search")
        return []

    collection = db[settings.KNOWLEDGE_COLLECTION]

    # Build the $vectorSearch aggregation pipeline
    pipeline = [
        {
            "$vectorSearch": {
                "index": settings.VECTOR_INDEX_NAME,
                "path": settings.VECTOR_SEARCH_PATH,
                "queryVector": query_embedding,
                "numCandidates": settings.VECTOR_NUM_CANDIDATES,
                "limit": settings.VECTOR_LIMIT,
            }
        },
        {
            "$project": {
                "title": 1,
                "text": 1,
                "source": 1,
                "source_url": 1,
                "category": 1,
                "sub_category": 1,
                "language": 1,
                "claim": 1,
                "verdict": 1,
                "explanation": 1,
                "title_hi": 1,
                "explanation_hi": 1,
                "published_date": 1,
                "score": {"$meta": "vectorSearchScore"},
            }
        },
    ]

    try:
        results = list(collection.aggregate(pipeline))
    except Exception as exc:
        log.error("Vector search failed: %s", exc)
        log.info("Hint: Ensure a vector search index named '%s' exists on the "
                 "'%s' collection with path '%s' (cosine, %d-dim).",
                 settings.VECTOR_INDEX_NAME,
                 settings.KNOWLEDGE_COLLECTION,
                 settings.VECTOR_SEARCH_PATH,
                 settings.EMBEDDING_DIM)
        return []

    docs = []
    for r in results:
        score = r.get("score", 0.0)
        doc = RetrievedDocument(
            title=r.get("title", ""),
            text=r.get("text", ""),
            source=r.get("source", "Unknown"),
            source_url=r.get("source_url", ""),
            score=score,
            category=r.get("category"),
            sub_category=r.get("sub_category"),
            language=r.get("language", "en"),
            verdict=r.get("verdict"),
            explanation=r.get("explanation"),
            claim=r.get("claim"),
            title_hi=r.get("title_hi"),
            explanation_hi=r.get("explanation_hi"),
            published_date=r.get("published_date"),
            fallback=False,
        )
        docs.append(doc)
        log.info("  [vector] score=%.4f  source=%s  title=%s",
                 score, doc.source, doc.title[:60])

    return docs


# ──────────────────────────────────────────────────────────────
# Keyword / Regex Search Fallback
# ──────────────────────────────────────────────────────────────

# English stop words to exclude during keyword extraction
_STOP_WORDS_EN = {
    "the", "is", "are", "was", "were", "a", "an", "to", "of", "in",
    "on", "at", "by", "for", "and", "or", "not", "has", "have", "had",
    "been", "being", "this", "that", "these", "those", "under", "from",
    "with", "about", "into", "through", "during", "every", "all", "any",
    "some", "no", "nor", "only", "own", "same", "so", "than", "too",
    "very", "can", "will", "just", "should", "now", "given", "government",
    "india", "scheme", "yojana",
}

# Hindi Devanagari stop words (function words, particles, postpositions,
# AND generic government/scheme words that appear in almost every corpus doc
# and would pollute ranking by matching unrelated FALSE documents)
_STOP_WORDS_HI = {
    # grammatical function words
    "की", "के", "का", "में", "से", "को", "पर", "है", "हैं", "था", "थे",
    "थी", "और", "या", "भी", "ने", "एक", "यह", "वह", "इस", "उस", "कि",
    "जो", "तो", "नहीं", "हो", "कर", "रहा", "रही", "रहे", "गया", "गई",
    "द्वारा", "लिए", "तक", "बाद", "पहले", "जा", "आ", "हुआ", "हुई", "हुए",
    "गई", "है।",
    # generic nouns present in almost every corpus document — stop-wording
    # these prevents FALSE hoax docs from outranking the specific TRUE match
    "भारत", "सरकार", "योजना", "खाते", "खाता",
    # generic financial/temporal adjectives that match many documents
    "वार्षिक", "निर्धारित", "प्रतिवर्ष",
}

# Hindi Devanagari → English scheme keyword transliteration map.
# Keys are Devanagari tokens that appear in common viral messages about
# Government of India schemes. Values are the English corpus search terms.
# Ordering matters: more specific entries are matched first because we
# iterate from longest key to shortest during substitution.
_HI_TO_EN: dict = {
    # Schemes & programmes
    "सुकन्या": "sukanya",
    "समृद्धि": "samriddhi",
    "किसान": "kisan",
    "पीएम-किसान": "pm-kisan",
    "आयुष्मान": "ayushman",
    "विश्वकर्मा": "vishwakarma",
    "मुद्रा": "mudra",
    "पेंशन": "pension",
    "आवास": "awas",
    "उज्ज्वला": "ujjwala",
    "जनधन": "jandhan",
    "मनरेगा": "mnrega",
    "नरेगा": "nrega",
    "फसल": "fasal",
    "बीमा": "bima",
    # Topics that appear in viral messages
    "छात्रवृत्ति": "scholarship",
    "छात्रों": "student",
    "छात्र": "student",
    "विद्यार्थी": "student",
    "लैपटॉप": "laptop",
    "रिचार्ज": "recharge",
    "डेटा": "data",
    "राशन": "ration",
    "भोजन": "food",
    "अनाज": "food grains",
    "नौकरी": "job",
    "भर्ती": "recruitment",
    "बेटी": "girl",
    "बेटियों": "girl",
    "महिला": "women",
    "किसानों": "farmer",
    "किसानों": "farmer",
    "कृषि": "agriculture",
    "ऋण": "loan",
    "कर्ज": "loan",
    # Financial / numeric — only kept if truly specific to a named scheme
    # NOTE: generic terms like "rate", "annual", "per annum" are intentionally
    # EXCLUDED here because they appear in many corpus documents (Mudra loans,
    # KCC, SSY, PM-KISAN interest rates) and cause non-specific documents to
    # outrank the specific TRUE match for a Hindi Sukanya/interest-rate query.
    "करोड़": "crore",
    "लाख": "lakh",
    "हजार": "thousand",
    # Scheme name fragments
    "प्रधानमंत्री": "pradhan mantri",
    "राष्ट्रीय": "national",
    "केंद्र": "central",
    "राज्य": "state",
    "स्वास्थ्य": "health",
    "शिक्षा": "education",
    "आवासीय": "housing",
    "सौर": "solar",
    "सूर्य": "solar",
    "बुजुर्ग": "senior citizen",
    "वृद्धावस्था": "old age",
}


def _is_devanagari(text: str) -> bool:
    """Return True if the text contains any Devanagari Unicode characters."""
    return bool(re.search(r'[\u0900-\u097F]', text))


def _extract_and_translate_keywords(query: str) -> tuple:
    """
    Extract search keywords from a query in any language and return
    (en_keywords, hi_keywords) where:

      en_keywords — Latin/ASCII terms ready to match against English corpus
                    fields (title, claim, explanation, text).
      hi_keywords — original Devanagari tokens for matching Hindi corpus
                    fields if they ever exist (future-proofing).

    For Hindi/Devanagari input the transliteration map converts key scheme
    terms into their English equivalents so the $regex search hits the
    all-English knowledge_corpus.
    """
    en_keywords: list = []
    hi_keywords: list = []

    if _is_devanagari(query):
        # ── Devanagari path ──────────────────────────────────────
        # 1. Tokenise on whitespace and punctuation (keep Devanagari chars)
        raw_tokens = re.findall(r'[\u0900-\u097F\w₹]+', query)

        for tok in raw_tokens:
            tok_stripped = tok.strip()
            if not tok_stripped or tok_stripped in _STOP_WORDS_HI:
                continue
            # Try exact map lookup first
            en_equiv = _HI_TO_EN.get(tok_stripped)
            if en_equiv:
                en_keywords.append(en_equiv)
            elif _is_devanagari(tok_stripped):
                # Keep Devanagari token for potential Hindi-field matching
                hi_keywords.append(tok_stripped)
            else:
                # Mixed token with Latin chars (e.g. "8.2%") — keep as-is
                cleaned = tok_stripped.lower()
                if len(cleaned) > 1 and cleaned not in _STOP_WORDS_EN:
                    en_keywords.append(cleaned)

        # 2. Also extract any Latin/ASCII substrings from the query (numbers,
        #    percentages, scheme abbreviations like "PMKISAN")
        latin_tokens = re.findall(r'[A-Za-z0-9₹%\.]+', query)
        for tok in latin_tokens:
            cleaned = tok.lower().strip('.')
            if len(cleaned) > 1 and cleaned not in _STOP_WORDS_EN:
                en_keywords.append(cleaned)

    else:
        # ── Latin/English path (unchanged behaviour) ─────────────
        words = re.findall(r'[\w₹]+', query.lower())
        en_keywords = [w for w in words
                       if len(w) > 2 and w not in _STOP_WORDS_EN]

    # Deduplicate while preserving order, sort by length (longest = most specific)
    seen: set = set()
    unique_en: list = []
    for kw in sorted(en_keywords, key=len, reverse=True):
        if kw not in seen:
            seen.add(kw)
            unique_en.append(kw)

    seen_hi: set = set()
    unique_hi: list = []
    for kw in hi_keywords:
        if kw not in seen_hi:
            seen_hi.add(kw)
            unique_hi.append(kw)

    return unique_en[:6], unique_hi[:4]


def keyword_search(query: str, language: str = "en",
                   limit: int = None) -> list:
    """
    Fall back to MongoDB keyword/regex search when $vectorSearch returns
    no results or is unavailable (embedding model not loaded, vector index
    not built, etc.).

    Hindi / Devanagari queries are transliterated to English scheme keywords
    via _HI_TO_EN before searching, so they match the all-English
    knowledge_corpus correctly.

    Search order:
      1. MongoDB $text search (requires a text index — fast, stemmed)
      2. MongoDB $regex search on title, claim, explanation, text
         — always available, no index required.

    Results are ranked by keyword hit count across high-value fields.
    """
    db = get_mongo_db()
    if db is None:
        log.warning("MongoDB unavailable — skipping keyword search")
        return []

    collection = db[settings.KNOWLEDGE_COLLECTION]
    if limit is None:
        limit = settings.VECTOR_LIMIT

    # ── Extract keywords (with Hindi→English translation if needed) ──
    en_keywords, hi_keywords = _extract_and_translate_keywords(query)
    all_keywords = en_keywords  # corpus is English; hi_keywords for future use

    if not all_keywords:
        log.info("No keywords extracted from query — skipping keyword search")
        return []

    log.info("Keyword search: en=%s hi=%s", en_keywords, hi_keywords)

    # Fields to project (same as vector search)
    projection = {
        "title": 1, "text": 1, "source": 1, "source_url": 1,
        "category": 1, "sub_category": 1, "language": 1,
        "claim": 1, "verdict": 1, "explanation": 1,
        "title_hi": 1, "explanation_hi": 1,
        "published_date": 1,
    }

    results = []

    # ── Attempt 1: $text search ───────────────────────────────────
    try:
        results = list(collection.find(
            {"$text": {"$search": " ".join(all_keywords)}},
            {**projection, "score": {"$meta": "textScore"}},
        ).sort([("score", {"$meta": "textScore"})]).limit(limit))
        log.info("  [keyword] $text search returned %d results", len(results))
    except Exception as text_exc:
        log.debug("  [keyword] $text search failed (%s) — trying $regex",
                  str(text_exc)[:80])

    # ── Attempt 2: $regex search (no index required) ─────────────
    if not results:
        or_conditions = []
        for kw in all_keywords:
            escaped = re.escape(kw)
            # Search English corpus fields
            or_conditions.append({"title":       {"$regex": escaped, "$options": "i"}})
            or_conditions.append({"claim":       {"$regex": escaped, "$options": "i"}})
            or_conditions.append({"explanation": {"$regex": escaped, "$options": "i"}})
            or_conditions.append({"text":        {"$regex": escaped, "$options": "i"}})
            # Future Hindi corpus fields (no-ops when absent)
            or_conditions.append({"title_hi":       {"$regex": escaped, "$options": "i"}})
            or_conditions.append({"claim_hi":       {"$regex": escaped, "$options": "i"}})
            or_conditions.append({"explanation_hi": {"$regex": escaped, "$options": "i"}})

        # Also search with the original Devanagari tokens against any Hindi fields
        for kw_hi in hi_keywords:
            escaped_hi = re.escape(kw_hi)
            or_conditions.append({"title_hi":       {"$regex": escaped_hi}})
            or_conditions.append({"claim_hi":       {"$regex": escaped_hi}})
            or_conditions.append({"explanation_hi": {"$regex": escaped_hi}})
            or_conditions.append({"tags":           {"$regex": escaped_hi}})

        try:
            results = list(collection.find(
                {"$or": or_conditions}, projection,
            ).limit(limit))
            log.info("  [keyword] $regex search returned %d results", len(results))
        except Exception as regex_exc:
            log.error("  [keyword] $regex search also failed: %s", regex_exc)
            return []

    # ── Rank by keyword hit count across high-value fields ───────
    docs = []
    for r in results:
        title_lower    = (r.get("title")       or "").lower()
        claim_lower    = (r.get("claim")        or "").lower()
        expl_lower     = (r.get("explanation")  or "").lower()
        text_lower     = (r.get("text")         or "").lower()

        kw_hits_title = sum(1 for kw in all_keywords if kw in title_lower)
        kw_hits_claim = sum(1 for kw in all_keywords if kw in claim_lower)
        kw_hits_expl  = sum(1 for kw in all_keywords if kw in expl_lower)
        kw_hits_text  = sum(1 for kw in all_keywords if kw in text_lower)
        kw_total = kw_hits_title * 3 + kw_hits_claim * 2 + kw_hits_expl + kw_hits_text

        raw_score = r.get("score")
        if raw_score and isinstance(raw_score, (int, float)) and raw_score > 0:
            # $text textScore → normalise to 0.50–0.65
            doc_score = min(0.50 + float(raw_score) / 20.0, 0.65)
        elif kw_total > 0:
            # $regex: scale by hit count, cap at 0.70
            doc_score = min(0.50 + kw_total * 0.04, 0.70)
        else:
            doc_score = 0.60

        doc = RetrievedDocument(
            title=r.get("title", ""),
            text=r.get("text", ""),
            source=r.get("source", "Unknown"),
            source_url=r.get("source_url", ""),
            score=doc_score,
            category=r.get("category"),
            sub_category=r.get("sub_category"),
            language=r.get("language", "en"),
            verdict=r.get("verdict"),
            explanation=r.get("explanation"),
            claim=r.get("claim"),
            title_hi=r.get("title_hi"),
            explanation_hi=r.get("explanation_hi"),
            published_date=r.get("published_date"),
            fallback=False,
        )
        docs.append((kw_total, doc))

    # Sort by descending hit count so the best-matching doc is first
    docs.sort(key=lambda x: x[0], reverse=True)
    docs = [d for _, d in docs]

    for d in docs:
        log.info("  [keyword] score=%.4f  source=%s  title=%s",
                 d.score, d.source, d.title[:60])

    return docs


# ──────────────────────────────────────────────────────────────
# Google Fact Check Tools API Fallback
# ──────────────────────────────────────────────────────────────

def google_fact_check_fallback(query: str,
                               language: str = "en") -> List[RetrievedDocument]:
    """
    Query the Google Fact Check Tools API as a fallback when vector search
    returns no strong matches (score < threshold).
    """
    if not settings.GOOGLE_FACT_CHECK_API_KEY:
        log.warning("Google Fact Check API key not set — skipping fallback")
        return []

    params = {
        "query": query,
        "key": settings.GOOGLE_FACT_CHECK_API_KEY,
        "languageCode": language,
    }

    try:
        log.info("Querying Google Fact Check API...")
        resp = requests.get(
            settings.FACT_CHECK_API_URL,
            params=params,
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as exc:
        log.error("Google Fact Check API request failed: %s", exc)
        return []

    docs = []
    claims = data.get("claims", [])

    for claim in claims[:settings.VECTOR_LIMIT]:
        claim_text = claim.get("text", "")
        claim_review = claim.get("claimReview", [{}])[0] if claim.get("claimReview") else {}
        publisher = claim_review.get("publisher", {}).get("name", "Google Fact Check")
        title = claim_review.get("title", claim_text[:80])
        url = claim_review.get("url", "")
        verdict_str = claim_review.get("textualRating", "")
        snippet = claim_review.get("text", "")
        review_date = claim_review.get("reviewDate", "")

        doc = RetrievedDocument(
            title=title,
            text=f"{claim_text}\n\nVerdict: {verdict_str}\n\n{snippet}",
            source=publisher,
            source_url=url,
            score=0.0,  # No similarity score from API
            category="Fact Check",
            language=language,
            verdict=_normalize_google_verdict(verdict_str),
            explanation=snippet,
            fallback=True,
        )
        docs.append(doc)
        log.info("  [fallback] source=%s  rating=%s  title=%s",
                 publisher, verdict_str[:20], title[:60])

    if not docs:
        log.info("Google Fact Check API returned no results for this query.")

    return docs


def _normalize_google_verdict(rating: str) -> Optional[str]:
    """Map Google Fact Check textual rating to our verdict taxonomy."""
    if not rating:
        return None
    r = rating.lower().strip()
    # ORDER MATTERS: "partly true"/"partially true"/"mostly true" all contain
    # the substring "true", so the partial-match checks MUST run before the
    # bare "true" check, otherwise every partial rating maps to TRUE.
    if "partially" in r or "partly" in r or "half true" in r:
        return "PARTIALLY_TRUE"
    if "mostly true" in r:
        return "PARTIALLY_TRUE"
    if "misleading" in r:
        return "MISLEADING"
    if "true" in r:
        return "TRUE"
    if "false" in r or "fake" in r or "fabricated" in r or "scam" in r:
        return "FALSE"
    if "unverified" in r or "unverifiable" in r:
        return "UNVERIFIABLE"
    return None


# ──────────────────────────────────────────────────────────────
# Combined Retrieval
# ──────────────────────────────────────────────────────────────

def retrieve(query: str,
             query_embedding: Optional[List[float]] = None,
             language: str = "en") -> List[RetrievedDocument]:
    """
    Full retrieval pipeline:
      1. Vector search on knowledge_corpus (if embedding available)
      2. Keyword/regex search fallback if vector search returns 0 docs
      3. Google Fact Check API fallback if best score < threshold
      4. Auto-cache results in MongoDB
    """
    log.info("── Retrieval Stage ──")
    log.info("Query: %s (language: %s)", query[:80], language)

    # Check cache first
    cached = _get_cached_results(query, language)
    if cached is not None:
        log.info("✓ Cache hit — returning %d cached documents", len(cached))
        return cached

    # Stage 1: Vector search (if embedding available)
    docs: List[RetrievedDocument] = []
    if query_embedding is not None:
        docs = vector_search(query_embedding, language)

    # Stage 1b: Keyword search fallback if vector search returned nothing
    if not docs:
        log.info("Vector search returned no results — trying keyword search...")
        docs = keyword_search(query, language)

    # Check if best score meets threshold
    best_score = docs[0].score if docs else 0.0
    log.info("Best score: %.4f (threshold: %.2f)",
             best_score, settings.SIMILARITY_THRESHOLD)

    # Stage 2: Google Fact Check API fallback if score too low
    if best_score < settings.SIMILARITY_THRESHOLD:
        log.info("Score below threshold — attempting Google Fact Check fallback...")
        fallback_docs = google_fact_check_fallback(query, language)

        if fallback_docs:
            # Merge: if we have some results but low score, combine both.
            # If no results at all, use only fallback.
            if docs:
                docs = docs + fallback_docs
            else:
                docs = fallback_docs

    if not docs:
        log.info("No documents retrieved from any source.")
    else:
        docs = filter_relevant_documents(docs)

    # Cache the results
    _cache_results(query, language, docs)

    return docs


# ──────────────────────────────────────────────────────────────
# Auto-Caching
# ──────────────────────────────────────────────────────────────

CACHE_COLLECTION = "rag_cache"


def _cache_key(query: str, language: str) -> str:
    """Generate a deterministic cache key from query + language."""
    raw = f"{language}:{query.strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _get_cached_results(query: str, language: str) -> Optional[List[RetrievedDocument]]:
    """Check the cache for previously retrieved results."""
    if not settings.CACHE_ENABLED:
        return None

    db = get_mongo_db()
    if db is None:
        return None

    key = _cache_key(query, language)
    ttl_cutoff = datetime.now(timezone.utc) - timedelta(hours=settings.CACHE_TTL_HOURS)

    try:
        cached = db[CACHE_COLLECTION].find_one({
            "_id": key,
            "cached_at": {"$gte": ttl_cutoff},
        })
        if cached:
            return [
                RetrievedDocument(**doc_data)
                for doc_data in cached.get("documents", [])
            ]
    except Exception as exc:
        log.debug("Cache read failed: %s", exc)

    return None


def _cache_results(query: str, language: str, docs: List[RetrievedDocument]) -> None:
    """Store retrieved results in the cache collection."""
    if not settings.CACHE_ENABLED:
        return

    db = get_mongo_db()
    if db is None or not docs:
        return

    key = _cache_key(query, language)

    try:
        doc_data = [d.model_dump() for d in docs]
        db[CACHE_COLLECTION].update_one(
            {"_id": key},
            {"$set": {
                "query": query,
                "language": language,
                "documents": doc_data,
                "document_count": len(doc_data),
                "cached_at": datetime.now(timezone.utc),
            }},
            upsert=True,
        )
    except Exception as exc:
        log.debug("Cache write failed: %s", exc)
