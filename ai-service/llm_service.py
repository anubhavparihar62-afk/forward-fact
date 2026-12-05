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

There is NO rule-based or hardcoded verdict fallback. If the LLM key is
missing, invalid, over quota, or the network fails, GeminiUnavailable is
raised and the API layer returns HTTP 503 with the exact reason — a verdict
is never fabricated from document metadata.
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

# Gemini HTTP status codes that indicate a retryable/unavailable LLM
class GeminiUnavailable(Exception):
    """Raised when the Gemini LLM cannot produce a verdict (bad key, quota, network).
    The API layer converts this to HTTP 503 with a clear message — we never
    fabricate a verdict in this situation."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(f"AI verification service unavailable: {reason}")


def _masked_key(key: str) -> str:
    if not key:
        return "<not set>"
    if len(key) <= 10:
        return key[:3] + "..."
    return key[:6] + "..." + key[-4:]


def _call_gemini(prompt: str, system_instruction: str = "") -> str:
    """
    Call Google Gemini via the official google-genai SDK with strict JSON mode.

    Uses the `google-genai` package (the new unified SDK — `from google import genai`),
    model from settings (default gemini-2.5-flash), response_mime_type="application/json",
    temperature 0.1 for deterministic verdicts.

    Raises GeminiUnavailable (converted to HTTP 503 by main.py) when the key is
    missing/invalid, quota is exhausted, or the network fails. NEVER returns a
    fabricated verdict — there is no silent fallback path.
    """
    key = settings.GEMINI_API_KEY

    if not key:
        raise GeminiUnavailable(
            "GEMINI_API_KEY is not set. Get a free key at "
            "https://aistudio.google.com/apikey and set it in .env"
        )

    try:
        from google import genai as genai_sdk
    except ImportError:
        raise GeminiUnavailable(
            "google-genai SDK is not installed. Run: pip install google-genai"
        )

    try:
        # Always use the standard Gemini Developer API (generativelanguage.googleapis.com).
        # New AI Studio free-tier keys can start with "AQ." and still target the
        # Developer API — routing them via vertexai=True hits a billing-required
        # Vertex endpoint, so the default client is used for all key types.
        client = genai_sdk.Client(api_key=key)
        log.info("Gemini client: Developer API mode (key=%s)", _masked_key(key))
        log.info("Gemini request: model=%s key=%s prompt=%d chars",
                 settings.GEMINI_MODEL, _masked_key(key), len(prompt))

        response = client.models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=prompt if not system_instruction
                else f"[SYSTEM]: {system_instruction}\n\n[USER]:\n{prompt}",
            config={
                "response_mime_type": "application/json",
                "temperature": 0.1,
                "max_output_tokens": 2048,
            },
        )

        result_text = (response.text or "").strip()
        if not result_text:
            # Try candidate parts (blocked/empty responses)
            parts = getattr(getattr(response, "candidates", [None])[0],
                            "content", None)
            if parts:
                result_text = str(getattr(parts, "parts", [{}])[0]) \
                    if hasattr(parts, "parts") else str(parts)
            if not result_text:
                raise GeminiUnavailable(
                    "Gemini returned an empty response — the model may have "
                    "blocked this content. Try rephrasing the claim."
                )

        log.info("Gemini response OK (%d chars): %s",
                 len(result_text), result_text[:120])
        return result_text

    except GeminiUnavailable:
        raise
    except Exception as exc:
        # Classify the error for a precise 503 message
        exc_str = str(exc)
        if "429" in exc_str or "quota" in exc_str.lower():
            raise GeminiUnavailable(f"Gemini quota exhausted: {exc_str[:200]}")
        if "401" in exc_str or "403" in exc_str or "API key" in exc_str:
            raise GeminiUnavailable(
                f"Gemini rejected the API key ({_masked_key(key)}): {exc_str[:200]}"
            )
        if "timeout" in exc_str.lower() or "timed out" in exc_str.lower():
            raise GeminiUnavailable(f"Gemini request timed out: {exc_str[:200]}")
        if "404" in exc_str or "not found" in exc_str.lower():
            raise GeminiUnavailable(
                f"Model {settings.GEMINI_MODEL} not found: {exc_str[:200]}. "
                f"Set GEMINI_MODEL in .env to a supported model."
            )
        raise GeminiUnavailable(f"Gemini API error: {exc_str[:300]}")


def _call_llama(prompt: str, system_instruction: str = "") -> str:
    """Call Llama 3 via Groq OpenAI-compatible API endpoint.
    Raises GeminiUnavailable on failure — no silent fallback."""
    if not settings.GROQ_API_KEY:
        raise GeminiUnavailable(
            "LLM_PROVIDER is 'llama' but GROQ_API_KEY is not set in .env"
        )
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
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        if not content:
            raise GeminiUnavailable("Llama/Groq returned an empty response")
        return content
    except GeminiUnavailable:
        raise
    except Exception as exc:
        raise GeminiUnavailable(f"Llama/Groq API error: {exc}")


def _call_llm(prompt: str, system_instruction: str = "") -> str:
    """Route to the configured LLM provider.
    Raises GeminiUnavailable (→ HTTP 503) — never returns None."""
    if settings.LLM_PROVIDER == "gemini":
        return _call_gemini(prompt, system_instruction)
    elif settings.LLM_PROVIDER == "llama":
        return _call_llama(prompt, system_instruction)
    else:
        raise GeminiUnavailable(
            f"Unknown LLM_PROVIDER: {settings.LLM_PROVIDER!r} "
            f"(expected 'gemini' or 'llama')"
        )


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

    Claim extraction may fall back to a trivial pass-through (the whole query
    as one claim) — this is safe because the VERDICT step (Step 2) will still
    raise GeminiUnavailable if the LLM is down; a pass-through claim list never
    fabricates a verdict.
    """
    log.info("── LLM Step 1: Claim Extraction ──")

    def _simple_claims():
        return [{
            "original": query,
            "normalized": query.strip(),
            "entities": {},
        }]

    if not settings.llm_available:
        log.info("LLM not configured — using simple claim pass-through "
                 "(verdict step will raise 503)")
        return _simple_claims()

    try:
        prompt = CLAIM_EXTRACTION_PROMPT_TEMPLATE.format(query=query, language=language)
        raw = _call_llm(prompt, CLAIM_EXTRACTION_SYSTEM)
    except GeminiUnavailable as exc:
        log.warning("Claim extraction LLM unavailable (%s) — pass-through", exc.reason)
        return _simple_claims()

    parsed = _parse_json_response(raw)
    if parsed is None or "claims" not in parsed:
        log.warning("LLM returned invalid claim JSON — pass-through")
        return _simple_claims()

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

EVIDENCE RELEVANCE CHECK (STEP 1 - do this BEFORE evaluating the claim):
First determine whether each retrieved evidence document is actually about the
SAME scheme, policy, or topic as the user's claim. The vector database returns
the closest matches it has — they may be UNRELATED. For example:
- A Sukanya Samriddhi interest-rate document is NOT relevant to a claim about
  a "2% charge on online transactions".
- A PM-KISAN document is NOT relevant to a claim about free laptops.
IGNORE every evidence document that is not about the same scheme/policy/topic
as the user's claim. Do not cite ignored documents. If NO retrieved document
is relevant, evaluate the claim using your own verified knowledge of
Government of India / RBI / PIB announcements and official .gov.in portals.

EVIDENCE AUTHORITY RULE:
The evidence document that matches the SPECIFIC scheme named in the user's claim
is authoritative for that scheme. Documents about OTHER schemes (even if they
rank high) must NOT override it. Do NOT use a conflict-priority ordering; use
scheme-name matching.

GOVERNMENT-VERIFIED KNOWLEDGE RULE:
When the retrieved evidence is irrelevant or empty, rely on your verified
knowledge of real Government of India schemes, RBI notifications, and PIB
fact-checks. Fabricated government announcements of new taxes, charges, or
universal benefits (e.g. "2% charge on all online transactions") that have no
basis in any actual RBI/GoI notification are FALSE.

SCAM PATTERN RULE:
If the message mentions ANY of: "every citizen will get", "all citizens receive",
"universal subsidy/program", "submit your Aadhaar", "enter OTP to claim",
"register on this link to receive money", a new tax/charge on all online
transactions/payments/UPI, or an amount of cash promised to every Indian -
and the scheme is NOT confirmed in a [VERIFIED OFFICIAL SCHEME] document or
in your knowledge of real RBI/GoI notifications - the verdict is FALSE.

EXPLANATION RULE:
Write a concise, natural 2-3 sentence explanation that directly addresses THE
USER'S SPECIFIC CLAIM in {response_language}. Never copy-paste raw database
text or evidence document explanations. If the claim is FALSE, explain what
the actual government position is (or that no such notification exists).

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
        raise GeminiUnavailable(
            "LLM is not configured. GEMINI_API_KEY (or GROQ_API_KEY for Llama) "
            "must be set in .env. Get a free Gemini key at "
            "https://aistudio.google.com/apikey"
        )

    prompt = VERDICT_PROMPT_TEMPLATE.format(
        query=query,
        language=language,
        language_note=language_note,
        claims_json=claims_json,
        evidence_json=evidence_json if evidence_json else "[]",
        response_language=response_language,
    )

    # _call_llm raises GeminiUnavailable on any failure — propagated to
    # the API layer as HTTP 503. We never fabricate a verdict.
    raw = _call_llm(prompt, VERDICT_SYSTEM)

    parsed = _parse_json_response(raw)
    if parsed is None:
        raise GeminiUnavailable(
            "Gemini returned unparseable JSON (first 200 chars: "
            f"{(raw or '')[:200]!r}). Try again or switch GEMINI_MODEL."
        )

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


