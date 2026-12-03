#!/usr/bin/env python3
"""
verify_no_pydantic.py — Forward Fact Core Verification (no pydantic dependency)

Tests the three components that were broken:
  1. Embedding model loading (BAAI/bge-m3, 1024-d, norm=1.0)
  2. MongoDB Atlas connection + knowledge_corpus document count
  3. MongoDB keyword/regex search returning correct documents
  4. Gemini API (0.3.x compat — verify call succeeds)

Does NOT import rag_service/schemas (avoids pydantic). Instead calls
MongoDB and sentence-transformers directly.
"""

import math
import os
import sys
from pathlib import Path

# ── Load .env from project root ──
root_env = Path(__file__).resolve().parent.parent / ".env"
if root_env.exists():
    for line in root_env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

MONGODB_URI = os.environ.get("MONGODB_URI", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
DB_NAME = os.environ.get("MONGODB_DB_NAME", os.environ.get("DB_NAME", "forward_fact_db"))
COLLECTION = "knowledge_corpus"


def sep(title=""):
    print("\n" + "=" * 60)
    if title:
        print(title)
        print("=" * 60)


# ═══════════════════════════════════════════════════════════════
# TEST 1: Embedding model
# ═══════════════════════════════════════════════════════════════

def test_embedding():
    sep("TEST 1: BAAI/bge-m3 Embedding Model")
    # Set offline mode — tokenizer files are now present
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"

    try:
        from sentence_transformers import SentenceTransformer
        print("  Loading BAAI/bge-m3 (HF_HUB_OFFLINE=1)...")
        model = SentenceTransformer("BAAI/bge-m3", trust_remote_code=True)
        dim = model.get_sentence_embedding_dimension()
        print(f"  Loaded OK — dim = {dim}")
        assert dim == 1024, f"Expected 1024, got {dim}"

        # Encode a test query
        v = model.encode(["Sukanya Samriddhi Yojana interest rate"], normalize_embeddings=True)
        norm = math.sqrt(sum(x * x for x in v[0]))
        print(f"  Embedding norm = {norm:.6f} (expected ~1.0)")
        assert abs(norm - 1.0) < 0.001, f"Norm not 1.0: {norm}"

        # Encode the ₹50,000 query
        v2 = model.encode(
            ["₹50,000 being given to every college student under PM Scholarship Scheme"],
            normalize_embeddings=True
        )
        norm2 = math.sqrt(sum(x * x for x in v2[0]))
        print(f"  Second embedding norm = {norm2:.6f}")

        print("  PASS")
        return model, True
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"  FAIL: {e}")
        return None, False


# ═══════════════════════════════════════════════════════════════
# TEST 2: MongoDB
# ═══════════════════════════════════════════════════════════════

def test_mongodb():
    sep("TEST 2: MongoDB Atlas Connection")
    if not MONGODB_URI:
        print("  FAIL: MONGODB_URI not set")
        return None, False
    print(f"  URI: {MONGODB_URI[:45]}...")
    print(f"  DB:  {DB_NAME}")
    try:
        from pymongo import MongoClient
        client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=10000)
        client.admin.command("ping")
        print("  Ping OK")
        db = client[DB_NAME]
        col = db[COLLECTION]
        total = col.count_documents({})
        embedded = col.count_documents({"embedding_status": "done"})
        print(f"  knowledge_corpus: {total} docs, {embedded} with embeddings")
        if total == 0:
            print("  FAIL: collection is empty — run scraper_pib.py first")
            return None, False
        # Show sample doc
        sample = col.find_one({"verdict": "FALSE"}, {"title": 1, "verdict": 1})
        if sample:
            print(f"  Sample FALSE doc: {sample.get('title', '')[:60]}")
        print("  PASS")
        return col, True
    except Exception as e:
        print(f"  FAIL: {e}")
        return None, False


# ═══════════════════════════════════════════════════════════════
# TEST 3: Vector Search
# ═══════════════════════════════════════════════════════════════

def test_vector_search(col, model, query, expected_verdict):
    sep(f"TEST 3: $vectorSearch — '{query[:55]}'")
    if model is None:
        print("  SKIP: no embedding model")
        return False

    v = model.encode([query], normalize_embeddings=True)[0].tolist()
    print(f"  Query embedded (dim={len(v)})")

    pipeline = [
        {
            "$vectorSearch": {
                "index": "vector_index",
                "path": "embedding",
                "queryVector": v,
                "numCandidates": 50,
                "limit": 5,
            }
        },
        {
            "$project": {
                "title": 1, "source": 1, "verdict": 1,
                "explanation": 1, "score": {"$meta": "vectorSearchScore"},
            }
        }
    ]
    try:
        docs = list(col.aggregate(pipeline))
        if docs:
            print(f"  $vectorSearch returned {len(docs)} docs:")
            for i, d in enumerate(docs):
                print(f"    [{i+1}] score={d.get('score',0):.4f}  "
                      f"verdict={d.get('verdict','?')}  "
                      f"title={d.get('title','')[:55]}")
            top_verdict = docs[0].get("verdict", "")
            if top_verdict == expected_verdict:
                print(f"  PASS: top verdict == '{expected_verdict}'")
                return True
            else:
                print(f"  WARN: top verdict '{top_verdict}' != expected '{expected_verdict}'")
                print("  (Vector index may not be built yet — keyword search will cover this)")
                return False
        else:
            print("  $vectorSearch returned 0 docs (index not built or no embeddings)")
            return False
    except Exception as e:
        print(f"  $vectorSearch FAILED: {e}")
        print("  (Expected if vector index not created in Atlas yet)")
        return False


# ═══════════════════════════════════════════════════════════════
# TEST 4: Keyword/Regex Search
# ═══════════════════════════════════════════════════════════════

import re as _re
_STOP = {"the","is","are","was","were","a","an","to","of","in","on","at","by",
         "for","and","or","not","has","have","had","been","being","this","that",
         "these","those","under","from","with","about","every","all","given",
         "scheme","yojana","government","india"}


def test_keyword_search(col, query, expected_verdict):
    sep(f"TEST 4: Keyword Search — '{query[:55]}'")
    words = _re.findall(r'[\w₹]+', query.lower())
    keywords = sorted([w for w in words if len(w) > 2 and w not in _STOP],
                      key=len, reverse=True)[:6]
    print(f"  Keywords: {keywords}")

    # Try $text search first
    docs = []
    try:
        docs = list(col.find(
            {"$text": {"$search": " ".join(keywords)}},
            {"title": 1, "source": 1, "verdict": 1, "explanation": 1,
             "score": {"$meta": "textScore"}},
        ).sort([("score", {"$meta": "textScore"})]).limit(5))
        print(f"  $text search: {len(docs)} docs")
    except Exception as te:
        print(f"  $text search failed ({str(te)[:60]}) — trying $regex...")

    if not docs:
        or_conditions = []
        for kw in keywords:
            esc = _re.escape(kw)
            or_conditions.extend([
                {"title": {"$regex": esc, "$options": "i"}},
                {"claim": {"$regex": esc, "$options": "i"}},
                {"explanation": {"$regex": esc, "$options": "i"}},
            ])
        docs = list(col.find({"$or": or_conditions},
                              {"title": 1, "source": 1, "verdict": 1, "explanation": 1}).limit(5))
        print(f"  $regex search: {len(docs)} docs")

    if not docs:
        print("  FAIL: No results from keyword search either")
        return False

    # Rank by keyword hits in title/claim
    def kw_hits(d):
        t = (d.get("title") or "").lower()
        c = (d.get("claim") or "").lower()
        return sum(1 for kw in keywords if kw in t) * 3 + \
               sum(1 for kw in keywords if kw in c) * 2

    docs.sort(key=kw_hits, reverse=True)
    print(f"  Ranked results:")
    for i, d in enumerate(docs[:5]):
        print(f"    [{i+1}] hits={kw_hits(d)}  verdict={d.get('verdict','?')}  "
              f"title={d.get('title','')[:55]}")

    top_verdict = docs[0].get("verdict", "")
    if top_verdict == expected_verdict:
        print(f"  PASS: top verdict == '{expected_verdict}'")
        return True
    else:
        # Look for the right verdict deeper in results
        for i, d in enumerate(docs):
            if d.get("verdict") == expected_verdict:
                print(f"  WARN: correct verdict found at position [{i+1}] not [1]")
                print(f"  (Ranking issue — further tuning needed)")
                return False
        print(f"  FAIL: expected verdict '{expected_verdict}' not in top results")
        return False


# ═══════════════════════════════════════════════════════════════
# TEST 5: Gemini API (0.3.x compat)
# ═══════════════════════════════════════════════════════════════

def test_gemini():
    sep("TEST 5: Gemini API (0.3.x compat)")
    if not GEMINI_API_KEY:
        print("  SKIP: GEMINI_API_KEY not set")
        return None

    try:
        import google.generativeai as genai
        print(f"  google-generativeai version: {genai.__version__}")
        genai.configure(api_key=GEMINI_API_KEY)

        import importlib.metadata
        v = tuple(int(x) for x in
                  importlib.metadata.version("google-generativeai").split(".")[:2])
        print(f"  Version tuple: {v}")

        model = genai.GenerativeModel(GEMINI_MODEL)
        resp = model.generate_content(
            'Reply with exactly this JSON and nothing else: {"test": "ok"}'
        )
        text = resp.text.strip()
        print(f"  Response: {text[:80]}")
        import json
        parsed = json.loads(text)
        if parsed.get("test") == "ok":
            print("  PASS")
            return True
        else:
            print(f"  WARN: unexpected response — {text[:80]}")
            return False
    except Exception as e:
        print(f"  FAIL: {e}")
        return False


# ═══════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════

def main():
    sep("Forward Fact — Core Verification (no pydantic)")
    print(f"  MONGODB_URI set: {bool(MONGODB_URI)}")
    print(f"  GEMINI_API_KEY set: {bool(GEMINI_API_KEY)}")
    print(f"  GEMINI_MODEL: {GEMINI_MODEL}")

    model, emb_ok = test_embedding()
    col, mongo_ok = test_mongodb()

    q1 = "Sukanya Samriddhi Yojana interest rate revised to 8.2%"
    q2 = "₹50,000 being given to every college student under PM Scholarship Scheme"

    vs1 = vs2 = False
    if mongo_ok:
        vs1 = test_vector_search(col, model, q1, "TRUE")
        vs2 = test_vector_search(col, model, q2, "FALSE")

    ks1 = ks2 = False
    if mongo_ok:
        ks1 = test_keyword_search(col, q1, "TRUE")
        ks2 = test_keyword_search(col, q2, "FALSE")

    gemini_ok = test_gemini()

    sep("SUMMARY")
    print(f"  Embedding model loaded (1024-d norm):   {'PASS' if emb_ok else 'FAIL'}")
    print(f"  MongoDB Atlas connected:                 {'PASS' if mongo_ok else 'FAIL'}")
    print(f"  $vectorSearch Sukanya TRUE:              {'PASS' if vs1 else 'FAIL/SKIP'}")
    print(f"  $vectorSearch ₹50,000 FALSE:             {'PASS' if vs2 else 'FAIL/SKIP'}")
    print(f"  Keyword search Sukanya TRUE:             {'PASS' if ks1 else 'FAIL'}")
    print(f"  Keyword search ₹50,000 FALSE:            {'PASS' if ks2 else 'FAIL'}")
    print(f"  Gemini API:                              {'PASS' if gemini_ok else 'FAIL/SKIP'}")

    critical_ok = emb_ok and mongo_ok and ks1 and ks2
    sep()
    if critical_ok:
        print("All critical tests PASSED.")
        print("\nRestart the AI service with:")
        print("  cd ai-service")
        print("  .\\aienv\\Scripts\\uvicorn main:app --host 0.0.0.0 --port 8000")
        print("\nOr with the data-pipeline venv (after installing uvicorn + fastapi):")
        print("  ..\\data-pipeline\\venv\\Scripts\\uvicorn main:app --host 0.0.0.0 --port 8000")
    else:
        print("Some tests FAILED — see output above.")

    return 0 if critical_ok else 1


if __name__ == "__main__":
    sys.exit(main())
