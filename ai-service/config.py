"""
config.py — Forward Fact — The Narrative
==========================================

Centralized configuration for the AI microservice.
Loads environment variables and initializes the MongoDB Atlas client,
embedding model, and LLM provider settings.

All secrets are read from environment variables (via .env file).
"""

import logging
import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

# Load environment variables from the root .env (forward-fact/.env)
# first, then the local .env (ai-service/.env) which overrides.
# This ensures MONGODB_URI, GEMINI_API_KEY, GOOGLE_FACT_CHECK_API_KEY, etc.
# are available even when the service is launched without manual env exports.
_root_env = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(str(_root_env))   # forward-fact/.env  (root, loaded first)
load_dotenv()                 # ai-service/.env    (local, overrides root)

log = logging.getLogger("forwardfact.config")


class Settings:
    """Application settings loaded from environment variables."""

    # ── MongoDB Atlas ──────────────────────────────────────────
    MONGODB_URI: str = os.getenv("MONGODB_URI", "")
    # Accept both DB_NAME and MONGODB_DB_NAME
    DB_NAME: str = os.getenv("DB_NAME", "") or os.getenv("MONGODB_DB_NAME", "forward_fact_db")
    KNOWLEDGE_COLLECTION: str = os.getenv("KNOWLEDGE_COLLECTION", "knowledge_corpus")
    USER_QUERIES_COLLECTION: str = os.getenv("USER_QUERIES_COLLECTION", "user_queries")
    VECTOR_INDEX_NAME: str = os.getenv("VECTOR_INDEX_NAME", "vector_index")
    VECTOR_SEARCH_PATH: str = os.getenv("VECTOR_SEARCH_PATH", "embedding")
    VECTOR_NUM_CANDIDATES: int = int(os.getenv("VECTOR_NUM_CANDIDATES", "50"))
    VECTOR_LIMIT: int = int(os.getenv("VECTOR_LIMIT", "5"))
    SIMILARITY_THRESHOLD: float = float(os.getenv("SIMILARITY_THRESHOLD", "0.40"))

    # ── LLM Provider ────────────────────────────────────────────
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "gemini")  # "gemini" or "llama"
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")
    GROQ_BASE_URL: str = "https://api.groq.com/openai/v1"

    # ── Google Fact Check Tools API (fallback) ─────────────────
    # Accept both GOOGLE_FACT_CHECK_API_KEY and GOOGLE_FACTCHECK_API_KEY
    GOOGLE_FACT_CHECK_API_KEY: str = (
        os.getenv("GOOGLE_FACT_CHECK_API_KEY", "")
        or os.getenv("GOOGLE_FACTCHECK_API_KEY", "")
    )
    FACT_CHECK_API_URL: str = "https://factchecktools.googleapis.com/v1.1/claims:search"

    # ── Embedding Model ────────────────────────────────────────
    EMBEDDING_MODEL_NAME: str = os.getenv("EMBEDDING_MODEL_NAME", "BAAI/bge-m3")
    EMBEDDING_DIM: int = int(os.getenv("EMBEDDING_DIM", "1024"))

    # ── Cache ──────────────────────────────────────────────────
    CACHE_TTL_HOURS: int = int(os.getenv("CACHE_TTL_HOURS", "24"))
    CACHE_ENABLED: bool = os.getenv("CACHE_ENABLED", "true").lower() == "true"

    # ── FastAPI ────────────────────────────────────────────────
    APP_NAME: str = "Forward Fact AI Service"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = os.getenv("DEBUG", "false").lower() == "true"

    @property
    def llm_available(self) -> bool:
        """Check if LLM API key is configured."""
        if self.LLM_PROVIDER == "gemini":
            return bool(self.GEMINI_API_KEY)
        elif self.LLM_PROVIDER == "llama":
            return bool(self.GROQ_API_KEY)
        return False


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings singleton."""
    return Settings()


def get_mongo_client():
    """Initialize and return a MongoDB Atlas MongoClient."""
    settings = get_settings()
    if not settings.MONGODB_URI:
        log.warning("MONGODB_URI not set — database features will be unavailable")
        return None
    try:
        from pymongo import MongoClient
        client = MongoClient(settings.MONGODB_URI, serverSelectionTimeoutMS=10000)
        client.admin.command("ping")
        log.info("✓ MongoDB Atlas connected")
        return client
    except Exception as exc:
        log.error("MongoDB Atlas connection failed: %s", exc)
        return None


def get_mongo_db():
    """Return the MongoDB database object."""
    client = get_mongo_client()
    if client is None:
        return None
    settings = get_settings()
    return client[settings.DB_NAME]
