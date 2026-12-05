"""
schemas.py — Forward Fact — The Narrative
==========================================

Pydantic models for the AI microservice request/response contracts.
These models define the JSON schema for POST /internal/analyze.
"""

from typing import List, Optional

from pydantic import BaseModel, Field


# ──────────────────────────────────────────────────────────────
# Request Models
# ──────────────────────────────────────────────────────────────

class AnalyzeRequest(BaseModel):
    """Request body for POST /internal/analyze."""
    query: str = Field(..., min_length=3, max_length=5000,
                       description="The viral message, claim, or scheme question to verify")
    language: str = Field("en", pattern="^(en|hi)$",
                          description="Language code: 'en' for English, 'hi' for Hindi")


# ──────────────────────────────────────────────────────────────
# Response Sub-Models
# ──────────────────────────────────────────────────────────────

class Claim(BaseModel):
    """An individual extracted claim with its own verdict."""
    claim: str = Field(..., description="The atomic claim extracted from the query")
    verdict: str = Field(..., description="Verdict for this specific claim")
    explanation: str = Field(..., description="Why this verdict was assigned")


class Citation(BaseModel):
    """A source citation supporting the verdict."""
    source: str = Field(..., description="Source name (e.g., 'PIB Fact Check', 'myScheme.gov.in')")
    title: str = Field(..., description="Title of the source document")
    url: str = Field("", description="URL of the source document")
    published_date: Optional[str] = Field(None, description="Publication date (ISO format)")
    snippet: Optional[str] = Field(None, description="Relevant excerpt from the source")


class RetrievedDocument(BaseModel):
    """A document retrieved from the knowledge corpus via vector search."""
    title: str
    text: str
    source: str
    source_url: str = ""
    score: float = 0.0
    category: Optional[str] = None
    sub_category: Optional[str] = None
    language: str = "en"
    verdict: Optional[str] = None
    explanation: Optional[str] = None
    # The exact ground-truth claim this document confirms or debunks
    claim: Optional[str] = None
    # Hindi localisations — populated when the corpus record carries them
    title_hi: Optional[str] = None
    explanation_hi: Optional[str] = None
    published_date: Optional[str] = None
    fallback: bool = False  # True if this came from Google Fact Check API fallback


# ──────────────────────────────────────────────────────────────
# Response Models
# ──────────────────────────────────────────────────────────────

VERDICT_LABELS = {
    "TRUE": "True",
    "FALSE": "False",
    "PARTIALLY_TRUE": "Partially True",
    "MISLEADING": "Misleading",
    "UNVERIFIABLE": "Unverifiable",
}

VERDICT_COLORS = {
    "TRUE": "true",
    "FALSE": "false",
    "PARTIALLY_TRUE": "partially_true",
    "MISLEADING": "misleading",
    "UNVERIFIABLE": "unverifiable",
}


class AnalyzeResponse(BaseModel):
    """Full response for POST /internal/analyze."""
    query: str
    language: str
    verdict: str = Field("UNVERIFIABLE",
                         description="Overall verdict: TRUE, FALSE, PARTIALLY_TRUE, MISLEADING, or UNVERIFIABLE")
    verdict_label: str = Field("", description="Human-readable verdict label")
    confidence: float = Field(0.0, ge=0.0, le=1.0,
                              description="Confidence score 0.0–1.0")
    summary: str = Field("", description="One-line summary of the verdict")
    explanation: str = Field("", description="Detailed explanation of the verdict")
    claims: List[Claim] = Field(default_factory=list,
                               description="Individual extracted claims with verdicts")
    citations: List[Citation] = Field(default_factory=list,
                                       description="Source citations")
    retrieved_documents: List[RetrievedDocument] = Field(default_factory=list,
                                                          description="Retrieved evidence documents")
    categories: List[str] = Field(default_factory=list,
                                  description="Categories associated with the query")
    timestamp: str = Field("", description="ISO timestamp of analysis")
    cache_hit: bool = Field(False, description="Whether this response was served from cache")
    extracted_text: Optional[str] = Field(
        None,
        description="Cleaned claim text (OCR noise removed) used for the pipeline",
    )
    raw_ocr_text: Optional[str] = Field(
        None,
        description="Raw text exactly as read by OCR before cleanup",
    )
    verdict_source: str = Field(
        "gemini_llm",
        description="Which engine produced the verdict: 'gemini_llm' (no fallback exists; "
                    "LLM failures surface as HTTP 503 instead of a fabricated verdict)",
    )


class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    version: str
    llm_provider: str
    llm_available: bool
    mongo_connected: bool
    embedding_model: str
    embedding_loaded: bool = False
