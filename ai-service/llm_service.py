"""
llm_service.py — Forward Fact — The Narrative
=============================================

Two-step LLM pipeline using structured JSON prompts:

  Prompt 1 — Claim Extraction & Entity Normalization:
      Breaks the user query into atomic claims and normalizes
      scheme names, monetary amounts, dates, and entity references.

  Prompt 2 — Grounded Verdict & Citation Synthesis:
      Grounds each extracted claim against the retrieved evidence
      documents and produces a verdict (TRUE / FALSE / PARTIALLY_TRUE /
      MISLEADING / UNVERIFIABLE), confidence score, summary, detailed
      explanation, and source citations.

Supports two LLM providers:
  - Google Gemini (strict JSON mode via response_mime_type)
  - Llama 3 (via Groq OpenAI-compatible endpoint, JSON instructed in prompt)

If no LLM API key is configured, falls back to a rule-based verdict
inferred from the retrieved documents' metadata.
"""

import json
import logging
import re
from typing import Any, Dict, List, Optional

import requests

from config import get_settings
from schemas import Claim, Citation, RetrievedDocument

log = logging.getLogger("forwardfact.llm")

settings = get_settings()


def _is_devanagari(text: str) -> bool:
    """Return True when the query contains Devanagari script."""
    return bool(re.search(r'[\u0900-\u097F]', text))


def _complete_sentences(text: str, max_chars: int = 220) -> str:
    """
    Return complete sentences up to ~max_chars.

    Splits on English ('. ') and Devanagari ('। ') sentence boundaries so
    summaries never cut mid-word (e.g. "Minimum deposit ₹250, ma").
    If the first sentence is longer than max_chars it is kept in full.
    """
    text = re.sub(r"\s+", " ", (text or "").strip())
    if not text:
        return ""
    if len(text) <= max_chars:
        return text

    parts = re.split(r"(?<=[.।])\s+", text)
    collected: List[str] = []
    size = 0
    for part in parts:
        piece = part.strip()
        if not piece:
            continue
        extra = len(piece) + (1 if collected else 0)
        if collected and size + extra > max_chars:
            break
        collected.append(piece)
        size += extra
        if size >= max_chars:
            break
    if collected:
        return " ".join(collected)
    # No sentence boundary found — fall back to last whole word
    cut = text[:max_chars].rsplit(" ", 1)[0]
    return cut or text[:max_chars]


# ──────────────────────────────────────────────────────────────
# LLM Provider Abstraction
# ──────────────────────────────────────────────────────────────

def _call_gemini(prompt: str, system_instruction: str = "") -> Optional[str]:
    """
    Call Google Gemini API (AI Studio) with strict JSON mode.
    Supports google-generativeai 0.3.x and 0.4.x+.

    IMPORTANT: This requires an AI Studio key (starts with "AIza...").
    A Vertex AI / Google Cloud OAuth token (starts with "AQ." or "ya29.")
    will be rejected immediately — the caller falls back to _rule_based_verdict.
    """
    if not settings.GEMINI_API_KEY:
        log.warning("Gemini: GEMINI_API_KEY is not set — skipping LLM call")
        return None

    # Fast-fail: Vertex AI / Cloud OAuth tokens start with "AQ." or "ya29."
    # and are NOT valid for the Gemini AI Studio endpoint.
    key_prefix = settings.GEMINI_API_KEY[:6]
    if not settings.GEMINI_API_KEY.startswith("AIza"):
        log.warning(
            "Gemini: GEMINI_API_KEY starts with %r — this looks like a "
            "Vertex AI / Google Cloud token, not an AI Studio key. "
            "AI Studio keys always start with 'AIza'. "
            "Get a valid key at https://aistudio.google.com/apikey. "
            "Skipping LLM call and using rule-based verdict.",
            key_prefix,
        )
        return None

    try:
        import google.generativeai as genai
        genai.configure(api_key=settings.GEMINI_API_KEY)

        try:
            import importlib.metadata
            genai_version = tuple(
                int(x) for x in
                importlib.metadata.version("google-generativeai").split(".")[:2]
            )
        except Exception:
            genai_version = (0, 3)

        if genai_version >= (0, 4) and system_instruction:
            model = genai.GenerativeModel(
                settings.GEMINI_MODEL,
                system_instruction=system_instruction,
            )
            full_prompt = prompt
        else:
            model = genai.GenerativeModel(settings.GEMINI_MODEL)
            if system_instruction:
                full_prompt = (
                    f"[SYSTEM INSTRUCTION]: {system_instruction}\n\n"
                    f"[USER REQUEST]:\n{prompt}"
                )
            else:
                full_prompt = prompt

        try:
            gen_cfg = genai.GenerationConfig(
                response_mime_type="application/json",
                temperature=0.1,
                max_output_tokens=2048,
            )
        except (TypeError, AttributeError):
            gen_cfg = genai.GenerationConfig(
                temperature=0.1,
                max_output_tokens=2048,
            )

        response = model.generate_content(full_prompt, generation_config=gen_cfg)
        result_text = response.text
        log.info("Gemini response (first 120 chars): %s", (result_text or "")[:120])
        return result_text
    except Exception as exc:
        log.error("Gemini API call failed (%s): %s", type(exc).__name__, exc)
        return None


def _call_llama(prompt: str, system_instruction: str = "") -> Optional[str]:
    """Call Llama 3 via Groq OpenAI-compatible API endpoint."""
    if not settings.GROQ_API_KEY:
        return None
    try:
        headers = {
            "Authorization": f"Bearer {settings.GROQ_API_KEY}",
            "Content-Type": "application/json",
        }

        messages = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": settings.GROQ_MODEL,
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": 2048,
            "response_format": {"type": "json_object"},
        }

        resp = requests.post(
            f"{settings.GROQ_BASE_URL}/chat/completions",
            headers=headers,
            json=payload,
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]
    except Exception as exc:
        log.error("Llama/Groq API call failed: %s", exc)
        return None


def _call_llm(prompt: str, system_instruction: str = "") -> Optional[str]:
    """Route to the configured LLM provider."""
    if settings.LLM_PROVIDER == "gemini":
        return _call_gemini(prompt, system_instruction)
    elif settings.LLM_PROVIDER == "llama":
        return _call_llama(prompt, system_instruction)
    else:
        log.error("Unknown LLM provider: %s", settings.LLM_PROVIDER)
        return None


def _parse_json_response(raw: str) -> Optional[Dict[str, Any]]:
    """Safely parse a JSON response from the LLM."""
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # Try to extract JSON from markdown code blocks
        import re
        match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1))
            except json.JSONDecodeError:
                pass
        # Try extracting any JSON object
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                pass
        log.error("Failed to parse LLM JSON response: %s", raw[:200])
        return None


# ──────────────────────────────────────────────────────────────
# Prompt 1: Claim Extraction & Entity Normalization
# ──────────────────────────────────────────────────────────────

CLAIM_EXTRACTION_SYSTEM = (
    "You are an expert fact-checking analyst for the Government of India. "
    "Your job is to extract atomic verifiable claims from viral messages "
    "and normalize entity references. You ALWAYS respond in valid JSON."
)

CLAIM_EXTRACTION_PROMPT_TEMPLATE = """
Analyze the following message and extract all atomic verifiable claims.
For each claim, normalize entity references (scheme names, monetary amounts,
dates, departments, eligibility criteria) into a canonical form.

MESSAGE:
"{query}"

Language: {language}

Instructions:
1. Break the message into individual atomic claims (one fact per claim).
2. For each claim, provide the original text and a normalized version.
3. Identify key entities: scheme_name, amount, date, department, eligibility, beneficiary_type.
4. If the message is a question rather than a claim, extract the implied claim.

Respond with ONLY this JSON structure (no markdown, no extra text):
{{
  "claims": [
    {{
      "original": "<original claim text from the message>",
      "normalized": "<normalized/canonical form of the claim>",
      "entities": {{
        "scheme_name": "<official scheme name or null>",
        "amount": "<monetary amount or null>",
        "date": "<date or time period or null>",
        "department": "<government department or null>",
        "eligibility": "<eligibility criteria or null>",
        "beneficiary_type": "<who benefits or null>"
      }}
    }}
  ]
}}
"""


def extract_claims(query: str, language: str = "en") -> List[Dict[str, Any]]:
    """
    Step 1: Extract atomic claims and normalize entities from the query.
    Returns a list of claim dicts.
    """
    log.info("── LLM Step 1: Claim Extraction ──")

    if not settings.llm_available:
        log.info("LLM not configured — using simple claim extraction fallback")
        return [{
            "original": query,
            "normalized": query.strip(),
            "entities": {},
        }]

    prompt = CLAIM_EXTRACTION_PROMPT_TEMPLATE.format(query=query, language=language)
    raw = _call_llm(prompt, CLAIM_EXTRACTION_SYSTEM)

    if raw is None:
        log.warning("LLM call failed — using fallback claim extraction")
        return [{
            "original": query,
            "normalized": query.strip(),
            "entities": {},
        }]

    parsed = _parse_json_response(raw)
    if parsed is None or "claims" not in parsed:
        log.warning("LLM returned invalid claim JSON — using fallback")
        return [{
            "original": query,
            "normalized": query.strip(),
            "entities": {},
        }]

    claims = parsed["claims"]
    log.info("Extracted %d claims", len(claims))
    for c in claims:
        log.info("  → %s", c.get("normalized", c.get("original", ""))[:70])

    return claims


# ──────────────────────────────────────────────────────────────
# Prompt 2: Grounded Verdict & Citation Synthesis
# ──────────────────────────────────────────────────────────────

VERDICT_SYSTEM = (
    "You are a fact-checking verdict engine for Forward Fact, a system that "
    "verifies viral messages about Government of India schemes and notifications. "
    "You ground your verdicts ONLY on the provided labeled evidence documents. "
    "You ALWAYS respond in valid JSON. Be precise, objective, and cite sources. "
    "CRITICAL: The verdict field must always be one of the five canonical English "
    "tokens (TRUE / FALSE / PARTIALLY_TRUE / MISLEADING / UNVERIFIABLE) regardless "
    "of the query language. Minor OCR typos, spelling noise, or phrasing "
    "differences must NEVER change a verdict. The 'summary' and 'explanation' "
    "fields should be written in the same language as the user's query when "
    "language is 'hi' (Hindi); otherwise use English."
)

VERDICT_PROMPT_TEMPLATE = """
You are verifying a claim about Government of India schemes and notifications.

USER MESSAGE:
"{query}"

Language: {language}
{language_note}
STEP 0 - INPUT NORMALIZATION (do this silently first):
The user message may come from OCR of a screenshot and contain typos, stray
characters, or repeated words (e.g. "Aadharar" -> "Aadhaar", "Verify Verify" -> "Verify",
"Rcetrv" -> "Retrieve"). Mentally normalize these artifacts BEFORE evaluating
the factual claim. OCR noise and phrasing differences must NEVER influence the verdict.

EXTRACTED CLAIMS:
{claims_json}

RETRIEVED EVIDENCE DOCUMENTS:
Each document below is labeled. Pay close attention to the label:
- [VERIFIED OFFICIAL SCHEME] = this document CONFIRMS official scheme facts. If the
  user's claim matches the scheme, figures, and beneficiaries in this document,
  the claim is TRUE.
- [DEBUNKED FAKE CLAIM] = this document DEBUNKS a fake/viral claim. It describes a
  hoax that circulates on WhatsApp. If the user's claim matches the claim field
  of this document, the user's claim is FALSE.
- [SCHEME INFORMATION] = neutral official scheme description.

{evidence_json}

STRICT VERDICT DECISION RULES (follow exactly):

1. TRUE - Assign TRUE when the core factual claims (scheme name, monetary benefit,
   target beneficiaries, official portal) are accurate according to the retrieved
   official context. Do NOT mark a true claim PARTIALLY_TRUE or MISLEADING just
   because of minor phrasing differences, OCR typos, or incomplete details that
   do not change the substance. Example: "PM-Kisan gives Rs 6,000 per year in
   three installments of Rs 2,000" = TRUE even if phrased informally.

2. FALSE - Assign FALSE when ANY of these hold:
   (a) The named scheme does not exist;
   (b) The message promises universal cash/laptops/scholarships to "every citizen"
       or "every student" (no genuine GoI scheme gives cash to every citizen);
   (c) The message asks the user to submit Aadhaar, OTP, or fees on a
       non-official link (this is phishing);
   (d) The claim directly matches a [DEBUNKED FAKE CLAIM] document above.
   A scam with an invented scheme name (e.g. "Universal Subsidy Program 2026")
   is FALSE - never PARTIALLY_TRUE or MISLEADING, even if it mentions real
   government terminology.

3. PARTIALLY_TRUE - Assign ONLY when a REAL, existing Government of India scheme
   is correctly named, BUT a key numerical figure, eligibility rule, or deadline
   in the user's claim is materially wrong or exaggerated (e.g. claiming
   Rs 20,000 per installment instead of Rs 2,000 for PM-Kisan, or Rs 50,000 for
   PM Scholarship when the real amount is Rs 2,500-3,000 per month). The scheme
   must be REAL and the figure must be WRONG for this verdict.

4. UNVERIFIABLE - Assign ONLY when the input is completely unrelated to public
   schemes/announcements or contains no verifiable factual claim at all.

EVIDENCE AUTHORITY RULE:
The evidence document that matches the SPECIFIC scheme named in the user's claim
is authoritative for that scheme. Documents about OTHER schemes (even if they
rank high) must NOT override it. Do NOT use a conflict-priority ordering; use
scheme-name matching.

SCAM PATTERN RULE:
If the message mentions ANY of: "every citizen will get", "all citizens receive",
"universal subsidy/program", "submit your Aadhaar", "enter OTP to claim",
"register on this link to receive money", or an amount of cash promised to
every Indian - and the scheme is NOT confirmed in a [VERIFIED OFFICIAL SCHEME]
document - the verdict is FALSE.

Respond with ONLY this JSON structure (no markdown, no extra text):
{{
  "verdict": "<TRUE|FALSE|PARTIALLY_TRUE|MISLEADING|UNVERIFIABLE>",
  "confidence": <0.0 to 1.0>,
  "summary": "<one-line summary in {response_language}>",
  "explanation": "<detailed 2-4 sentence explanation in {response_language} grounded in evidence>",
  "claims": [
    {{
      "claim": "<the normalized claim text>",
      "verdict": "<verdict for this claim>",
      "explanation": "<brief explanation in {response_language}>"
    }}
  ],
  "citations": [
    {{
      "source": "<source name from the evidence document>",
      "title": "<title from the evidence document>",
      "url": "<source_url from the evidence document or empty string>",
      "published_date": "<published_date from evidence or null>",
      "snippet": "<relevant excerpt from the evidence>"
    }}
  ],
  "categories": ["<category1>", "<category2>"]
}}
"""


def synthesize_verdict(
    query: str,
    language: str,
    extracted_claims: List[Dict[str, Any]],
    evidence: List[RetrievedDocument],
) -> Dict[str, Any]:
    """
    Step 2: Ground claims against evidence and produce the final verdict.
    Returns a dict with verdict, confidence, summary, explanation, claims, citations.
    """
    log.info("── LLM Step 2: Verdict Synthesis ──")

    # ── Build labeled evidence blocks ─────────────────────────────
    # Each doc gets a label so the LLM never confuses a debunk document
    # with a confirmation that the claim is true.
    def _evidence_label(doc: RetrievedDocument) -> str:
        if doc.verdict in ("FALSE", "MISLEADING"):
            return "[DEBUNKED FAKE CLAIM]"
        if doc.verdict in ("TRUE", "PARTIALLY_TRUE"):
            return "[VERIFIED OFFICIAL SCHEME]"
        if doc.source in ("myScheme.gov.in", "india.gov.in"):
            return "[VERIFIED OFFICIAL SCHEME]"
        return "[SCHEME INFORMATION]"

    evidence_blocks = []
    for doc in evidence:
        label = _evidence_label(doc)
        claim_field = (f"\n  claim: {doc.claim}" if doc.claim else "")
        verdict_field = (f"\n  verdict: {doc.verdict}" if doc.verdict else "")
        evidence_blocks.append(
            f"{label}\n"
            f"  title: {doc.title}\n"
            f"  source: {doc.source}\n"
            f"  url: {doc.source_url}\n"
            f"  category: {doc.category or 'General'}"
            f"{claim_field}"
            f"{verdict_field}\n"
            f"  explanation: {(doc.explanation or '')[:300]}\n"
            f"  score: {doc.score:.3f}"
        )
    evidence_json = "\n\n".join(evidence_blocks) if evidence_blocks else "[]"

    # Prepare claims JSON
    claims_json = json.dumps(extracted_claims, indent=2, ensure_ascii=False)

    # Determine response language for instructions
    # Always use Hindi when the query is in Devanagari, regardless of the
    # `language` parameter (users sometimes leave it on "en" by mistake).
    use_hindi = (language == "hi") or _is_devanagari(query)
    response_language = "Hindi (Devanagari)" if use_hindi else "English"
    language_note = (
        "NOTE: The user's message is in Hindi/Devanagari. The retrieved evidence "
        "documents are in English. Evaluate the claim's factual accuracy against "
        "the English evidence, then write your summary and explanation in Hindi.\n\n"
        if use_hindi else ""
    )

    if not settings.llm_available:
        log.info("LLM not configured — using rule-based verdict fallback")
        log.info("VERDICT SOURCE: Rule-based fallback (LLM not configured)")
        return _rule_based_verdict(query, language, extracted_claims, evidence,
                                   use_hindi=use_hindi)

    prompt = VERDICT_PROMPT_TEMPLATE.format(
        query=query,
        language=language,
        language_note=language_note,
        claims_json=claims_json,
        evidence_json=evidence_json if evidence_json else "[]",
        response_language=response_language,
    )

    raw = _call_llm(prompt, VERDICT_SYSTEM)

    if raw is None:
        log.warning("LLM call failed — using rule-based verdict fallback")
        log.info("VERDICT SOURCE: Rule-based fallback (LLM call returned None — "
                 "check GEMINI_API_KEY validity)")
        return _rule_based_verdict(query, language, extracted_claims, evidence,
                                   use_hindi=use_hindi)

    parsed = _parse_json_response(raw)
    if parsed is None:
        log.warning("LLM returned invalid verdict JSON — using rule-based fallback")
        log.info("VERDICT SOURCE: Rule-based fallback (unparseable LLM JSON)")
        return _rule_based_verdict(query, language, extracted_claims, evidence,
                                   use_hindi=use_hindi)

    # Validate and fill defaults
    result = {
        "verdict": parsed.get("verdict", "UNVERIFIABLE"),
        "confidence": float(parsed.get("confidence", 0.0)),
        "summary": parsed.get("summary", ""),
        "explanation": parsed.get("explanation", ""),
        "claims": parsed.get("claims", []),
        "citations": parsed.get("citations", []),
        "categories": parsed.get("categories", []),
        "verdict_source": "gemini_llm",
    }

    # Validate verdict is in taxonomy
    valid_verdicts = {"TRUE", "FALSE", "PARTIALLY_TRUE", "MISLEADING", "UNVERIFIABLE"}
    if result["verdict"] not in valid_verdicts:
        result["verdict"] = "UNVERIFIABLE"

    # Clamp confidence
    result["confidence"] = max(0.0, min(1.0, result["confidence"]))
    if result.get("summary"):
        result["summary"] = _complete_sentences(result["summary"], 220)

    from rag_service import filter_citation_payloads
    result["citations"] = filter_citation_payloads(
        result.get("citations") or [], evidence
    )

    log.info("VERDICT SOURCE: Gemini LLM (model=%s)", settings.GEMINI_MODEL)
    log.info("Verdict: %s (confidence: %.2f)", result["verdict"], result["confidence"])
    log.info("Summary: %s", result["summary"][:80])

    return result


# ──────────────────────────────────────────────────────────────
# Rule-Based Fallback (when LLM is unavailable)
# ──────────────────────────────────────────────────────────────

# ──────────────────────────────────────────────────────────────
# Scam-pattern heuristic (used by the rule-based fallback)
# ──────────────────────────────────────────────────────────────
_SCAM_PATTERNS = [
    r"every\s+(?:citizen|indian)", r"all\s+citizens", r"all\s+indians",
    r"universal\s+(?:subsidy|program|cash|income)",
    r"submit\s+(?:your\s+)?aadhaar", r"enter\s+otp", r"otp\s+to\s+claim",
    r"share\s+(?:your\s+)?otp", r"register\s+(?:on|at)\s+this\s+link",
    r"click\s+(?:the\s+)?link\s+to\s+(?:claim|receive|get)",
    r"limited\s+time\s+offer.*government",
    # Known exact hoax patterns from the corpus
    r"50[,.]?000.*(?:student|college|scholarship)",
    r"(?:student|college|scholarship).*50[,.]?000",
    r"25[,.]?000.*(?:girl|beti|daughter|bachao)",
    r"free\s+(?:laptop|recharge|data).*(?:scheme|government|digital\s+india)",
    r"(?:government|digital\s+india).*free\s+(?:laptop|recharge|data)",
    r"loan\s+waiver.*kisan|kisan.*loan\s+waiver",
    r"every\s+(?:student|college)",
    r"all\s+(?:students|college\s+students)",
]
_SCAM_RE = [re.compile(p, re.IGNORECASE) for p in _SCAM_PATTERNS]


def _looks_like_scam(query: str) -> bool:
    """True when the message exhibits universal-cash / OTP-phishing patterns."""
    return any(rx.search(query) for rx in _SCAM_RE)


# Tokens ignored when comparing the query against a doc's ground-truth claim
_CLAIM_STOP = {
    "the", "and", "for", "are", "was", "is", "being", "been", "given",
    "gives", "give", "under", "every", "all", "scheme", "yojana",
    "government", "will", "be", "to", "of", "in", "on", "this", "that",
    "by", "get", "gets", "per", "each", "rs",
}


def _distinctive_tokens(text: str) -> set:
    """Normalised, stop-word-free token set for claim-vs-query matching."""
    cleaned = re.sub(r"[₹,]", " ", (text or "").lower())
    toks = re.findall(r"[a-z0-9]+", cleaned)
    return {t for t in toks if len(t) > 2 and t not in _CLAIM_STOP}


def _claim_match_score(doc, query: str) -> float:
    """Fraction of the query's distinctive tokens present in the doc's claim."""
    if not getattr(doc, "claim", None):
        return 0.0
    q = _distinctive_tokens(query)
    if not q:
        return 0.0
    c = _distinctive_tokens(doc.claim)
    return len(q & c) / len(q)


def _rule_based_verdict(
    query: str,
    language: str,
    extracted_claims: List[Dict[str, Any]],
    evidence: List[RetrievedDocument],
    use_hindi: bool = False,
) -> Dict[str, Any]:
    """
    Fallback verdict when no LLM is available.
    Uses the verdict field from the retrieved documents and score-based confidence.
    When use_hindi is True, the summary and explanation are written in Hindi.
    """
    # ── Static Hindi translation of the five verdict tokens ────────
    _VERDICT_HI = {
        "TRUE":           "सत्य",
        "FALSE":          "असत्य",
        "PARTIALLY_TRUE": "आंशिक रूप से सत्य",
        "MISLEADING":     "भ्रामक",
        "UNVERIFIABLE":   "सत्यापन योग्य नहीं",
    }

    if not evidence:
        if use_hindi:
            return {
                "verdict": "UNVERIFIABLE",
                "confidence": 0.1,
                "summary": "इस दावे के लिए कोई आधिकारिक प्रमाण नहीं मिला।",
                "explanation": (
                    "हम इस दावे की पुष्टि या खंडन के लिए कोई आधिकारिक सरकारी स्रोत "
                    "नहीं खोज पाए। कृपया myScheme.gov.in या india.gov.in पर सत्यापित करें।"
                ),
                "claims": [
                    Claim(
                        claim=c.get("normalized", c.get("original", query)),
                        verdict="UNVERIFIABLE",
                        explanation="कोई प्रमाण नहीं मिला।",
                    ).model_dump()
                    for c in extracted_claims
                ],
                "citations": [],
                "categories": [],
            }
        return {
            "verdict": "UNVERIFIABLE",
            "confidence": 0.1,
            "summary": "No official evidence found for this claim.",
            "explanation": (
                "We could not find any official source to verify or deny this claim. "
                "Please verify through official government portals."
            ),
            "claims": [
                Claim(
                    claim=c.get("normalized", c.get("original", query)),
                    verdict="UNVERIFIABLE",
                    explanation="No evidence found.",
                ).model_dump()
                for c in extracted_claims
            ],
            "citations": [],
            "categories": [],
        }

    # ── Always trust evidence[0] — the highest-ranked retrieved document ──
    #
    # The old code assigned `best_doc` AFTER using it (NameError), and then
    # ran Counter() across all docs which let FALSE hoax docs at [1..4]
    # outvote the specific TRUE match at [0].
    #
    # New rule: evidence[0] is authoritative. Its verdict is used directly.
    # No majority voting. The retrieval layer (keyword_search / vector_search)
    # is already responsible for ranking the best match first.
    best_doc = evidence[0]
    verdict  = best_doc.verdict or "UNVERIFIABLE"
    log.info("  [rule] evidence[0] verdict=%s  source=%s  title=%s",
             verdict, best_doc.source, best_doc.title[:60])

    # ── Scam-pattern override ─────────────────────────────────────
    # If the query matches universal-cash / OTP-phishing / known hoax patterns,
    # force FALSE unconditionally — even if the top-ranked semantic document is
    # a TRUE scheme-facts record (e.g. PMSS facts ranking above the hoax debunk).
    if _looks_like_scam(query):
        log.info("  [rule] scam-pattern detected — forcing verdict=FALSE")
        verdict = "FALSE"

    # ── verdict=None fix ──────────────────────────────────────────
    # Corpus info-docs (Ayushman Bharat, PM Vishwakarma) have verdict=None
    # because they are neutral scheme descriptions, not fact-checks.
    # Using them for the verdict would return UNVERIFIABLE for TRUE claims.
    # Look further into evidence for a doc that has an explicit verdict.
    if verdict == "UNVERIFIABLE" and best_doc.verdict is None:
        for alt in evidence[1:]:
            if alt.verdict and abs((alt.score or 0.0) - (best_doc.score or 0.0)) <= 0.15:
                verdict = alt.verdict
                log.info("  [rule] verdict=None on best_doc — using alt verdict=%s "
                         "from '%s'", verdict, alt.title[:50])
                break

    # ── Exact-claim override ──────────────────────────────────────
    # The top-ranked doc is semantically closest, but semantic closeness can
    # rank a scheme-facts doc (TRUE) above the DEDICATED debunk of the exact
    # claim (FALSE) — e.g. the Rs 50,000 PM Scholarship hoax matching the new
    # PMSS facts record. If any evidence doc's ground-truth claim matches the
    # query's distinctive tokens at >= 0.6 while the top doc's claim does not,
    # adopt that doc: it IS the fact-check record for this exact claim.
    top_claim_match = _claim_match_score(best_doc, query)
    if top_claim_match < 0.6:
        for alt in evidence[1:]:
            alt_match = _claim_match_score(alt, query)
            if alt_match >= 0.6 and alt.verdict:
                log.info("  [rule] exact-claim override: match=%.2f vs top=%.2f "
                         "— adopting '%s' verdict=%s",
                         alt_match, top_claim_match, alt.title[:50], alt.verdict)
                best_doc = alt
                verdict = alt.verdict
                break

    log.info("VERDICT SOURCE: Rule-based fallback | final verdict=%s", verdict)

    # ── Confidence ────────────────────────────────────────────────
    official_sources = {"PIB Fact Check", "myScheme.gov.in", "india.gov.in"}
    if best_doc.source in official_sources and best_doc.verdict:
        # Official source with an explicit verdict → high confidence
        confidence = min(0.95, max(0.75, best_doc.score if best_doc.score > 0 else 0.75))
    elif best_doc.score > 0:
        confidence = min(best_doc.score, 1.0)
    else:
        confidence = 0.5

    if best_doc.fallback:
        confidence *= 0.8

    # ── Hindi vs English output text ─────────────────────────────
    verdict_hi = _VERDICT_HI.get(verdict, verdict)

    # Prefer the pre-translated Hindi explanation/title stored in the corpus.
    # Fall back to English only when no Hindi translation exists.
    explanation_for_output = (
        (best_doc.explanation_hi or best_doc.explanation or best_doc.text or "")
        if use_hindi
        else (best_doc.explanation or best_doc.text or "")
    )
    title_for_output = (
        (best_doc.title_hi or best_doc.title or "")
        if use_hindi
        else (best_doc.title or "")
    )

    expl_snippet = _complete_sentences(explanation_for_output, 220)

    if use_hindi:
        summary = _complete_sentences(
            f"निर्णय: {verdict_hi}। स्रोत: {best_doc.source}। {expl_snippet}",
            220,
        )
        explanation = explanation_for_output
        claims_expl = f"आधिकारिक साक्ष्य के आधार पर: {expl_snippet}"
    else:
        summary = _complete_sentences(
            f"Verdict: {verdict}. Source: {best_doc.source}. {expl_snippet}",
            220,
        )
        explanation = explanation_for_output
        claims_expl = best_doc.explanation or "Based on retrieved official evidence."

    claims_list = []
    for c in extracted_claims:
        claims_list.append({
            "claim": c.get("normalized", c.get("original", query)),
            "verdict": verdict,
            "explanation": claims_expl,
        })

    from rag_service import filter_relevant_documents
    citation_docs = filter_relevant_documents(evidence)
    citations_list = []
    for doc in citation_docs:
        citations_list.append({
            "source": doc.source,
            "title": doc.title,
            "url": doc.source_url or "",
            "published_date": doc.published_date,
            "snippet": _complete_sentences(doc.text or "", 200),
            "score": doc.score,
            "verdict": doc.verdict,
        })

    categories = list({d.category for d in evidence if d.category})

    return {
        "verdict": verdict,
        "confidence": round(confidence, 2),
        "summary": summary,
        "explanation": explanation,
        "claims": claims_list,
        "citations": citations_list,
        "categories": categories,
        "verdict_source": "rule_based_fallback",
    }
