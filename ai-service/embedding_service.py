"""
embedding_service.py — Forward Fact — The Narrative
=====================================================

BAAI/bge-m3 dense vectorizer. The model is loaded once at startup and
reused for all embedding requests. Produces 1024-dimensional normalized
vectors (normalize_embeddings=True) for both the knowledge corpus
(ingestion) and user queries (retrieval).
"""

import logging
import os
from pathlib import Path
from typing import List, Optional

import numpy as np

from config import get_settings

log = logging.getLogger("forwardfact.embedding")

settings = get_settings()

# ──────────────────────────────────────────────────────────────
# Model Singleton
# ──────────────────────────────────────────────────────────────

_model = None
_model_load_error: Optional[str] = None


def _is_model_cached(model_name: str) -> bool:
    """
    Check if the model's snapshot directory is complete (has both weights
    and tokenizer files). The original code only checked that the directory
    was non-empty, which returned True even when only pytorch_model.bin was
    present and tokenizer files were missing — causing load failures.

    We require sentencepiece.bpe.model or tokenizer.json to be present,
    since those are always needed and were the files originally absent.
    """
    cache_dir_name = "models--" + model_name.replace("/", "--")

    candidate_roots = [Path.home() / ".cache" / "huggingface" / "hub"]
    hf_home = os.environ.get("HF_HOME", "")
    if hf_home:
        candidate_roots.append(Path(hf_home) / "hub")
    hf_hub_cache = os.environ.get("HUGGINGFACE_HUB_CACHE", "")
    if hf_hub_cache:
        candidate_roots.append(Path(hf_hub_cache))

    for root in candidate_roots:
        cache_path = root / cache_dir_name
        if not cache_path.exists():
            continue
        # Walk snapshots — look for a snapshot that contains tokenizer files
        snapshots_dir = cache_path / "snapshots"
        if not snapshots_dir.exists():
            continue
        for snap in snapshots_dir.iterdir():
            if not snap.is_dir():
                continue
            has_tokenizer = (snap / "sentencepiece.bpe.model").exists() or \
                            (snap / "tokenizer.json").exists()
            has_weights = (snap / "pytorch_model.bin").exists() or \
                          (snap / "model.safetensors").exists()
            if has_tokenizer and has_weights:
                log.info("Complete model snapshot found: %s", snap)
                return True

    return False


def _load_model():
    """Load the sentence-transformer model (lazy singleton)."""
    global _model, _model_load_error
    if _model is not None or _model_load_error is not None:
        return

    model_name = settings.EMBEDDING_MODEL_NAME

    # ── Windows/OneDrive DLL fix ──────────────────────────────────
    # torch's native DLLs (asmjit.dll etc.) fail to load with
    # WinError 389 when the process CWD is under OneDrive.
    # Temporarily switch CWD to %LOCALAPPDATA% before importing torch.
    _original_cwd = os.getcwd()
    _local_tmp = os.path.join(
        os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
        "forward-fact-aiservice"
    )
    os.makedirs(_local_tmp, exist_ok=True)
    try:
        os.chdir(_local_tmp)
    except Exception:
        pass  # Best effort — proceed even if chdir fails

    # ── Offline mode: skip HuggingFace DNS lookups if already cached ──
    model_cached = _is_model_cached(model_name)
    if model_cached:
        log.info("Enabling HuggingFace offline mode (model already cached locally)")
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

    try:
        from sentence_transformers import SentenceTransformer
        log.info("Loading embedding model: %s ...", model_name)

        # Build model_kwargs: safetensors (CVE-2025-32434) + local_files_only (offline)
        model_kwargs = {"use_safetensors": True}
        if model_cached:
            model_kwargs["local_files_only"] = True

        # ── Attempt 1: Load with model_kwargs (safetensors + local_files_only) ─
        try:
            _model = SentenceTransformer(
                model_name,
                trust_remote_code=True,
                model_kwargs=model_kwargs,
            )
            log.info("Loaded model with model_kwargs=%s (CVE-2025-32434 safe, offline=%s)",
                     model_kwargs, model_cached)
        except TypeError:
            # Older sentence-transformers versions don't accept model_kwargs
            log.info("model_kwargs not supported by installed sentence-transformers "
                     "— falling back to standard load")
            _model = SentenceTransformer(
                model_name,
                trust_remote_code=True,
            )
        except Exception as kw_exc:
            # safetensors weights or local_files_only not available
            log.warning("model_kwargs load failed (%s) — falling back to standard load",
                         str(kw_exc)[:120])
            _model = SentenceTransformer(
                model_name,
                trust_remote_code=True,
            )

        # ── Validate embedding dimension ──────────────────────────
        test = _model.encode(["warmup"], normalize_embeddings=True)
        if test.shape[1] != settings.EMBEDDING_DIM:
            log.warning(
                "Embedding dimension mismatch: model=%d, config=%d. Using model dim.",
                test.shape[1], settings.EMBEDDING_DIM,
            )
        log.info("✓ Embedding model loaded (dim=%d, normalized=True)",
                 test.shape[1])
    except Exception as exc:
        _model_load_error = str(exc)
        log.error("Failed to load embedding model: %s", exc)
        log.error("The AI service will operate in fallback mode (no vector search).")
    finally:
        # Restore original CWD
        try:
            os.chdir(_original_cwd)
        except Exception:
            pass


def get_model():
    """Return the loaded model, loading it if necessary."""
    if _model is None and _model_load_error is None:
        _load_model()
    return _model


def is_available() -> bool:
    """Check if the embedding model is loaded and ready."""
    return get_model() is not None


def embed_text(text: str) -> Optional[List[float]]:
    """
    Embed a single text string into a normalized dense vector.
    Returns a list of floats (1024-d) or None if the model is unavailable.
    """
    model = get_model()
    if model is None:
        return None
    try:
        emb = model.encode(
            [text],
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return emb[0].tolist()
    except Exception as exc:
        log.error("Embedding failed for text '%s...': %s", text[:50], exc)
        return None


def embed_batch(texts: List[str]) -> Optional[List[List[float]]]:
    """
    Embed a batch of texts into normalized dense vectors.
    Returns a list of float-lists or None if the model is unavailable.
    """
    model = get_model()
    if model is None:
        return None
    try:
        embs = model.encode(
            texts,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return [emb.tolist() for emb in embs]
    except Exception as exc:
        log.error("Batch embedding failed: %s", exc)
        return None


def get_embedding_dim() -> int:
    """Return the embedding dimension (1024 for bge-m3)."""
    model = get_model()
    if model is None:
        return settings.EMBEDDING_DIM
    return model.get_sentence_embedding_dimension()
