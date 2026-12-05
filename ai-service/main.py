"""
main.py — Forward Fact — The Narrative
======================================

FastAPI application exposing:
  POST /internal/analyze  — Core fact-checking pipeline
  GET  /health             — Health check

The /internal/analyze endpoint:
  1. Embeds the query with BAAI/bge-m3
  2. Retrieves evidence via MongoDB Atlas $vectorSearch (with Google Fact Check fallback)
  3. Extracts atomic claims (LLM Prompt 1: Claim Extraction & Entity Normalization)
  4. Synthesizes a grounded verdict (LLM Prompt 2: Grounded Verdict & Citation Synthesis)
  5. Returns structured JSON response

POST /internal/analyze-image runs the same pipeline on OCR text from a screenshot.
"""

import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware

from config import get_mongo_db, get_settings
from embedding_service import embed_text, is_available as emb_available
from llm_service import extract_claims, synthesize_verdict, GeminiUnavailable
from rag_service import retrieve
from schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    Claim,
    Citation,
    HealthResponse,
    RetrievedDocument,
    VERDICT_LABELS,
)

# ──────────────────────────────────────────────────────────────
# Logging
# ──────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("forwardfact.main")

settings = get_settings()

# ──────────────────────────────────────────────────────────────
# FastAPI App
# ──────────────────────────────────────────────────────────────

app = FastAPI(
    title="Forward Fact — AI Service",
    description="AI-powered multilingual fact-checking RAG pipeline for Government of India claims",
    version=settings.APP_VERSION,
)

# CORS — allow the backend service and frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Restrict in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ──────────────────────────────────────────────────────────────
# Health Check
# ──────────────────────────────────────────────────────────────

@app.get("/health", response_model=HealthResponse)
async def health():
    """Health check endpoint for Docker and monitoring."""
    from config import get_mongo_client
    mongo_ok = False
    try:
        client = get_mongo_client()
        if client:
            client.admin.command("ping")
            mongo_ok = True
    except Exception:
        mongo_ok = False

    return HealthResponse(
        status="healthy" if (mongo_ok and emb_available()) else "degraded",
        version=settings.APP_VERSION,
        llm_provider=settings.LLM_PROVIDER,
        llm_available=settings.llm_available,
        mongo_connected=mongo_ok,
        embedding_model=settings.EMBEDDING_MODEL_NAME,
        embedding_loaded=emb_available(),
    )


# ──────────────────────────────────────────────────────────────
# Core Endpoint: POST /internal/analyze
# ──────────────────────────────────────────────────────────────

def run_analysis(query: str, language: str,
                 extracted_text: Optional[str] = None,
                 raw_ocr_text: Optional[str] = None) -> AnalyzeResponse:
    """Shared RAG + verdict pipeline used by text and image endpoints.

    Raises GeminiUnavailable (→ HTTP 503) if the LLM is not configured or fails.
    Never fabricates a verdict.
    """
    log.info("=" * 60)
    log.info("New analysis request")
    log.info("  Query: %s", query[:100])
    log.info("  Language: %s", language)
    log.info("=" * 60)

    log.info("── Step 1: Embedding query ──")
    query_embedding = embed_text(query)
    if query_embedding is None:
        log.warning("Embedding failed — proceeding without vector search")
    else:
        log.info("✓ Query embedded (dim=%d)", len(query_embedding))

    log.info("── Step 2: Retrieving evidence ──")
    evidence = retrieve(
        query=query,
        query_embedding=query_embedding,
        language=language,
    )
    log.info("✓ Retrieved %d evidence documents", len(evidence))

    log.info("── Step 3: Claim extraction ──")
    extracted = extract_claims(query, language)

    log.info("── Step 4: Verdict synthesis (Gemini LLM) ──")
    # synthesize_verdict raises GeminiUnavailable on any LLM failure.
    # main.py catches it and returns HTTP 503 — no hardcoded fallback.
    verdict_result = synthesize_verdict(
        query=query,
        language=language,
        extracted_claims=extracted,
        evidence=evidence,
    )

    request = AnalyzeRequest(query=query, language=language if language in ("en", "hi") else "en")
    response = _build_response(request, evidence, verdict_result,
                               extracted_text=extracted_text,
                               raw_ocr_text=raw_ocr_text)

    log.info("✓ Analysis complete: verdict=%s source=%s confidence=%.2f",
             response.verdict, response.verdict_source, response.confidence)
    log.info("=" * 60)
    return response


@app.post("/internal/analyze", response_model=AnalyzeResponse)
async def analyze(request: AnalyzeRequest):
    """
    Full RAG fact-checking pipeline.

    Steps:
      1. Embed query → 1024-d normalized vector (bge-m3)
      2. Retrieve evidence → MongoDB Atlas $vectorSearch
         + Google Fact Check API fallback if score is below the threshold
      3. Extract claims → LLM Prompt 1 (structured JSON)
      4. Synthesize verdict → LLM Prompt 2 (structured JSON, grounded in evidence)
      5. Return structured response

    Audit logging to user_queries is intentionally not done here. The Spring
    Boot backend is the single writer for that collection.
    """
    try:
        return run_analysis(request.query, request.language)
    except GeminiUnavailable as exc:
        log.error("LLM unavailable — returning 503: %s", exc.reason)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error": "AI verification service unavailable",
                "reason": exc.reason,
                "hint": "Set a valid GEMINI_API_KEY in .env — an AI Studio key "
                        "(starts with 'AIza...') or a Vertex AI Express key "
                        "(starts with 'AQ....')",
            },
        )


@app.post("/internal/analyze-image", response_model=AnalyzeResponse)
async def analyze_image(
    file: UploadFile = File(...),
    language: str = Form("en"),
):
    """
    OCR a screenshot, then run the same fact-check pipeline on the extracted text.
    """
    if language not in ("en", "hi"):
        language = "en"

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "No readable text could be detected in this image.",
                "extractedText": "",
            },
        )

    try:
        from ocr_service import extract_text, clean_ocr_text
        ocr_raw = extract_text(raw_bytes)
        cleaned = clean_ocr_text(ocr_raw)
    except Exception as exc:
        log.error("OCR failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Could not read text from this image.",
                "extractedText": "",
            },
        ) from exc

    extracted = (cleaned or "").strip()
    if len(extracted) < 3:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "No readable text could be detected in this image.",
                "extractedText": extracted,
            },
        )

    log.info("OCR text (%d chars, cleaned): %s", len(extracted), extracted[:120])
    try:
        return run_analysis(extracted, language, extracted_text=extracted,
                            raw_ocr_text=ocr_raw)
    except GeminiUnavailable as exc:
        log.error("LLM unavailable for image request — returning 503: %s", exc.reason)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error": "AI verification service unavailable",
                "reason": exc.reason,
                "extractedText": extracted,
                "hint": "Set a valid GEMINI_API_KEY in .env — AI Studio ('AIza...') "
                        "or Vertex AI Express ('AQ....')",
            },
        )


# ──────────────────────────────────────────────────────────────
# Response Builder
# ──────────────────────────────────────────────────────────────

def _build_response(
    request: AnalyzeRequest,
    evidence: list,
    verdict_result: dict,
    extracted_text: Optional[str] = None,
    raw_ocr_text: Optional[str] = None,
) -> AnalyzeResponse:
    """Assemble the final AnalyzeResponse from pipeline outputs."""

    # Build claims list
    claims = []
    for c in verdict_result.get("claims", []):
        claims.append(Claim(
            claim=c.get("claim", c.get("normalized", c.get("original", ""))),
            verdict=c.get("verdict", "UNVERIFIABLE"),
            explanation=c.get("explanation", ""),
        ))

    # Build citations list
    citations = []
    for cit in verdict_result.get("citations", []):
        citations.append(Citation(
            source=cit.get("source", ""),
            title=cit.get("title", ""),
            url=cit.get("url", ""),
            published_date=cit.get("published_date"),
            snippet=cit.get("snippet"),
        ))

    # If no citations from LLM, build from already-filtered evidence
    if not citations and evidence:
        from rag_service import filter_relevant_documents
        from llm_service import _complete_sentences
        for doc in filter_relevant_documents(evidence):
            citations.append(Citation(
                source=doc.source,
                title=doc.title,
                url=doc.source_url,
                published_date=None,
                snippet=_complete_sentences(doc.text or "", 200),
            ))

    # Categories
    categories = verdict_result.get("categories", [])
    if not categories:
        categories = list(set(d.category for d in evidence if d.category))

    verdict = verdict_result.get("verdict", "UNVERIFIABLE")
    verdict_label = VERDICT_LABELS.get(verdict, verdict)

    return AnalyzeResponse(
        query=request.query,
        language=request.language,
        verdict=verdict,
        verdict_label=verdict_label,
        confidence=verdict_result.get("confidence", 0.0),
        summary=verdict_result.get("summary", ""),
        explanation=verdict_result.get("explanation", ""),
        claims=claims,
        citations=citations,
        retrieved_documents=evidence,
        categories=categories,
        timestamp=datetime.now(timezone.utc).isoformat(),
        cache_hit=False,
        extracted_text=extracted_text,
        raw_ocr_text=raw_ocr_text,
        verdict_source=verdict_result.get("verdict_source", "gemini_llm"),
    )


# ──────────────────────────────────────────────────────────────
# Audit Logging
# ──────────────────────────────────────────────────────────────

def _save_audit_log(request: AnalyzeRequest, response: AnalyzeResponse):
    """Save the analysis to MongoDB user_queries for audit trail."""
    db = get_mongo_db()
    if db is None:
        return

    try:
        doc = {
            "query": request.query,
            "language": request.language,
            "verdict": response.verdict,
            "verdict_label": response.verdict_label,
            "confidence": response.confidence,
            "summary": response.summary,
            "explanation": response.explanation,
            "claims": [c.model_dump() for c in response.claims],
            "citations": [c.model_dump() for c in response.citations],
            "categories": response.categories,
            "retrieved_doc_count": len(response.retrieved_documents),
            "retrieved_titles": [d.title for d in response.retrieved_documents],
            "timestamp": response.timestamp,
            "created_at": datetime.now(timezone.utc),
        }
        db[settings.USER_QUERIES_COLLECTION].insert_one(doc)
        log.info("✓ Audit log saved to user_queries")
    except Exception as exc:
        log.warning("Failed to save audit log: %s", exc)


# ──────────────────────────────────────────────────────────────
# Startup Event
# ──────────────────────────────────────────────────────────────

@app.on_event("startup")
async def startup_event():
    """Pre-warm the embedding model on startup and log key configuration."""
    log.info("=" * 60)
    log.info("Forward Fact — AI Service starting...")
    log.info("  Version: %s", settings.APP_VERSION)
    log.info("  LLM Provider: %s", settings.LLM_PROVIDER)
    log.info("  Embedding Model: %s", settings.EMBEDDING_MODEL_NAME)

    # ── API key status ─────────────────────────────────────────
    from llm_service import _masked_key
    key = settings.GEMINI_API_KEY
    if not key:
        log.warning("  GEMINI_API_KEY: *** NOT SET *** — all fact-checks will return HTTP 503. "
                    "Get a free key at https://aistudio.google.com/apikey")
    elif key.startswith("AQ."):
        log.info("  GEMINI_API_KEY: %s — AI Studio key (AQ....)", _masked_key(key))
        log.info("  GEMINI_MODEL: %s", settings.GEMINI_MODEL)
    else:
        log.info("  GEMINI_API_KEY: %s — AI Studio key (AIza...)", _masked_key(key))
        log.info("  GEMINI_MODEL: %s", settings.GEMINI_MODEL)
    log.info("=" * 60)

    # Pre-load embedding model
    if emb_available():
        emb = embed_text("warmup")
        if emb:
            log.info("✓ Embedding model warm (dim=%d)", len(emb))
    else:
        log.warning("⚠ Embedding model not loaded — vector search will be unavailable")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG,
        log_level="info",
    )
