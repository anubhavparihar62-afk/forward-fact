"""
embed_and_load.py — Forward Fact — The Narrative
=================================================

Encodes the `text` field of all records in MongoDB Atlas `knowledge_corpus`
with the BAAI/bge-m3 sentence-transformer model (1024-dim,
normalize_embeddings=True) and upserts the embedding vectors back into
the collection.

Records already marked with embedding_status="done" are skipped.

Usage:
    python embed_and_load.py                # Process all pending records
    python embed_and_load.py --rebuild       # Re-embed ALL records
    python embed_and_load.py --batch-size 32
"""

import argparse
import logging
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv
from pymongo import MongoClient

# Load .env from the project root (forward-fact/.env) first, then local .env
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
load_dotenv()

# ──────────────────────────────────────────────────────────────
# Configuration & Logging
# ──────────────────────────────────────────────────────────────

MONGODB_URI = os.getenv("MONGODB_URI", "")
DB_NAME = "forward_fact_db"
COLLECTION = "knowledge_corpus"
MODEL_NAME = "BAAI/bge-m3"
EMBEDDING_DIM = 1024

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("embed_and_load")


def connect_mongo() -> MongoClient:
    """Connect to MongoDB Atlas and return the client."""
    if not MONGODB_URI:
        log.error("MONGODB_URI environment variable is not set.")
        sys.exit(1)
    client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=10000)
    try:
        client.admin.command("ping")
        log.info("✓ Connected to MongoDB Atlas")
    except Exception as exc:
        log.error("Failed to connect to MongoDB Atlas: %s", exc)
        sys.exit(1)
    return client


def _is_model_cached(model_name):
    """
    Check if the model snapshot is complete (has both weights AND tokenizer
    files). An incomplete cache (weights only) causes load failures with
    newer transformers versions.
    """
    import os as _os
    from pathlib import Path as _Path

    cache_dir_name = "models--" + model_name.replace("/", "--")
    roots = [_Path.home() / ".cache" / "huggingface" / "hub"]
    hf_home = _os.environ.get("HF_HOME", "")
    if hf_home:
        roots.append(_Path(hf_home) / "hub")
    hf_hub_cache = _os.environ.get("HUGGINGFACE_HUB_CACHE", "")
    if hf_hub_cache:
        roots.append(_Path(hf_hub_cache))

    for root in roots:
        snaps_dir = root / cache_dir_name / "snapshots"
        if not snaps_dir.exists():
            continue
        for snap in snaps_dir.iterdir():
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


def load_model():
    global EMBEDDING_DIM
    """Load the BAAI/bge-m3 sentence transformer model."""
    log.info("Loading model: %s ...", MODEL_NAME)

    # Enable offline mode if model is already cached (avoids DNS lookups)
    if _is_model_cached(MODEL_NAME):
        log.info("Enabling HuggingFace offline mode (model already cached locally)")
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

    try:
        from sentence_transformers import SentenceTransformer

        # Attempt 1: Load with safetensors (avoids torch.load CVE-2025-32434)
        try:
            model = SentenceTransformer(
                MODEL_NAME,
                trust_remote_code=True,
                model_kwargs={"use_safetensors": True},
            )
            log.info("Loaded model with use_safetensors=True (CVE-2025-32434 safe)")
        except TypeError:
            log.info("model_kwargs not supported — falling back to standard load")
            model = SentenceTransformer(MODEL_NAME, trust_remote_code=True)
        except Exception as safetensors_exc:
            log.warning("safetensors load failed (%s) — falling back to standard load",
                         str(safetensors_exc)[:120])
            model = SentenceTransformer(MODEL_NAME, trust_remote_code=True)

        # Verify embedding dimension
        test_embedding = model.encode(["test"], normalize_embeddings=True)
        actual_dim = test_embedding.shape[1]
        if actual_dim != EMBEDDING_DIM:
            log.warning(
                "Model embedding dimension is %d, expected %d. "
                "Updating EMBEDDING_DIM accordingly.",
                actual_dim,
                EMBEDDING_DIM,
            )
            EMBEDDING_DIM = actual_dim
        log.info("✓ Model loaded. Embedding dimension: %d (normalized)", EMBEDDING_DIM)
        return model
    except Exception as exc:
        log.error("Failed to load model: %s", exc)
        log.info("Hint: Ensure `torch>=2.6.0` and `sentence-transformers` are installed. "
                 "Run `pip install -r requirements.txt`")
        sys.exit(1)


def embed_and_upsert(model, collection, batch_size=16, rebuild=False):
    """
    Find all records with embedding_status != "done" (or ALL if rebuild=True),
    embed their text field with bge-m3, and upsert the vector back.
    """
    if rebuild:
        query = {}
        log.info("Rebuild mode: re-embedding ALL records")
    else:
        query = {"embedding_status": {"$ne": "done"}}
        log.info("Processing records with embedding_status != 'done'")

    total_to_process = collection.count_documents(query)
    log.info("Records to embed: %d", total_to_process)

    if total_to_process == 0:
        log.info("Nothing to do. All records are already embedded.")
        return 0

    cursor = collection.find(query, {"text": 1})
    processed = 0
    errors = 0

    # Collect and batch
    batch_ids = []
    batch_texts = []

    for record in cursor:
        text = record.get("text", "")
        if not text or len(text.strip()) < 10:
            log.warning("Skipping record %s: empty/short text", record["_id"])
            collection.update_one(
                {"_id": record["_id"]},
                {"$set": {"embedding_status": "skipped",
                          "updated_at": datetime.now(timezone.utc)}},
            )
            continue

        batch_ids.append(record["_id"])
        batch_texts.append(text)

        if len(batch_ids) >= batch_size:
            processed += _process_batch(
                model, collection, batch_ids, batch_texts
            )
            batch_ids = []
            batch_texts = []
            log.info("Progress: %d / %d", processed, total_to_process)

    # Process remaining
    if batch_ids:
        processed += _process_batch(model, collection, batch_ids, batch_texts)

    log.info("Embedding complete. Successfully embedded: %d, Errors: %d",
             processed, errors)
    return processed


def _process_batch(model, collection, doc_ids, texts):
    """Embed a batch of texts and upsert vectors into MongoDB."""
    try:
        embeddings = model.encode(
            texts,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )

        for doc_id, emb in zip(doc_ids, embeddings):
            emb_list = emb.tolist()
            collection.update_one(
                {"_id": doc_id},
                {"$set": {
                    "embedding": emb_list,
                    "embedding_status": "done",
                    "embedding_model": MODEL_NAME,
                    "embedding_dim": len(emb_list),
                    "updated_at": datetime.now(timezone.utc),
                }},
            )

        return len(doc_ids)

    except Exception as exc:
        log.error("Error embedding batch: %s", exc)
        # Mark records as error
        for doc_id in doc_ids:
            collection.update_one(
                {"_id": doc_id},
                {"$set": {"embedding_status": "error",
                          "embedding_error": str(exc),
                          "updated_at": datetime.now(timezone.utc)}},
            )
        return 0


# ──────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Forward Fact data pipeline — embedding & upsert"
    )
    parser.add_argument("--rebuild", action="store_true",
                        help="Re-embed ALL records, even those already done")
    parser.add_argument("--batch-size", type=int, default=16,
                        help="Batch size for encoding (default: 16)")
    args = parser.parse_args()

    client = connect_mongo()
    db = client[DB_NAME]
    collection = db[COLLECTION]

    model = load_model()

    log.info("=" * 60)
    log.info("Forward Fact — Data Pipeline: Embed & Load")
    log.info("Model: %s | Dimension: %d | Normalized: True", MODEL_NAME, EMBEDDING_DIM)
    log.info("=" * 60)

    embed_and_upsert(model, collection, batch_size=args.batch_size,
                     rebuild=args.rebuild)

    # Summary
    total = collection.count_documents({})
    embedded = collection.count_documents({"embedding_status": "done"})
    pending = collection.count_documents({"embedding_status": "pending"})
    errors = collection.count_documents({"embedding_status": "error"})

    log.info("\n" + "=" * 60)
    log.info("Summary:")
    log.info("  Total records:     %d", total)
    log.info("  Embedded (done):   %d", embedded)
    log.info("  Pending:           %d", pending)
    log.info("  Errors:            %d", errors)
    log.info("=" * 60)

    client.close()


if __name__ == "__main__":
    main()

