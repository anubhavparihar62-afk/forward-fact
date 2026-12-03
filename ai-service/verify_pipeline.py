#!/usr/bin/env python3
"""
verify_pipeline.py — Forward Fact End-to-End Verification
==========================================================

Tests the full RAG pipeline:
  1. Embedding model loading (BAAI/bge-m3, 1024-d, normalized)
  2. MongoDB Atlas connection and knowledge_corpus contents
  3. $vectorSearch on knowledge_corpus
  4. Keyword/regex search fallback
  5. Full pipeline: retrieve → extract claims → synthesize verdict

Test queries:
  - "Sukanya Samriddhi Yojana interest rate revised to 8.2%"  → expected: TRUE
  - "₹50,000 being given to every college student under PM Scholarship Scheme" → expected: FALSE

Run with:
  cd ai-service
  ..\data-pipeline\venv\Scripts\python.exe verify_pipeline.py
"""

import math
import os
import sys

# Ensure ai-service dir is on the path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import get_settings, get_mongo_db
from embedding_service import embed_text, is_available, get_embedding_dim
from rag_service import retrieve, vector_search, keyword_search
from llm_service import extract_claims, synthesize_verdict


def sep(title=""):
    print("\n" + "=" * 60)
    if title:
        print(title)
        print("=" * 60)


def test_embedding():
    sep("TEST 1: Embedding Model Loading (BAAI/bge-m3)")
    if not is_available():
        print("FAIL: Embedding model NOT loaded")
        return False
    dim = get_embedding_dim()
    print(f"  Model: BAAI/bge-m3")
    print(f"  Dimension: {dim}")
    if dim != 1024:
        print(f"  FAIL: Expected 1024, got {dim}")
        return False
    emb = embed_text("test query for verification")
    if emb is None:
        print("  FAIL: embed_text() returned None")
        return False
    norm = math.sqrt(sum(x * x for x in emb))
    print(f"  embed_text() OK — vector length={len(emb)}, norm={norm:.4f}")
    print("  PASS")
    return True


def test_mongodb():
    sep("TEST 2: MongoDB Atlas Connection")
    settings = get_settings()
    print(f"  URI: {settings.MONGODB_URI[:40]}...")
    print(f"  DB:  {settings.DB_NAME}")
    print(f"  Col: {settings.KNOWLEDGE_COLLECTION}")
    db = get_mongo_db()
    if db is None:
        print("  FAIL: MongoDB connection failed")
        return False
    col = db[settings.KNOWLEDGE_COLLECTION]
    total = col.count_documents({})
    embedded = col.count_documents({"embedding_status": "done"})
    print(f"  Connected OK — {total} docs total, {embedded} with embeddings")
    if total == 0:
        print("  FAIL: knowledge_corpus is EMPTY — run scraper_pib.py first")
        return False
    print("  PASS")
    return True


def test_vector_search(query):
    sep(f"TEST 3: Vector Search — '{query[:50]}'")
    emb = embed_text(query)
    if emb is None:
        print("  Embedding failed — trying keyword search directly")
        docs = keyword_search(query)
        if docs:
            print(f"  Keyword search returned {len(docs)} docs:")
            for i, d in enumerate(docs):
                print(f"    [{i+1}] score={d.score:.4f}  source={d.source}")
                print(f"        title: {d.title[:70]}")
        return docs
    docs = vector_search(emb, "en")
    if not docs:
        print("  $vectorSearch returned 0 docs — trying keyword search...")
        docs = keyword_search(query)
    if not docs:
        print("  FAIL: No documents from vector or keyword search")
        return []
    print(f"  Retrieved {len(docs)} documents:")
    for i, d in enumerate(docs):
        print(f"    [{i+1}] score={d.score:.4f}  source={d.source}")
        print(f"        title: {d.title[:70]}")
        if d.verdict:
            print(f"        verdict: {d.verdict}")
    return docs


def test_full_pipeline(query, expected_verdict):
    sep(f"TEST 4: Full Pipeline — '{query[:50]}'")
    print(f"  Expected verdict: {expected_verdict}")

    # Step 1: Embed
    print("\n  [1] Embedding...", end=" ")
    emb = embed_text(query)
    if emb:
        print(f"OK (dim={len(emb)})")
    else:
        print("FAILED — will use keyword search")

    # Step 2: Retrieve
    print("  [2] Retrieving evidence...", end=" ")
    evidence = retrieve(query=query, query_embedding=emb, language="en")
    print(f"got {len(evidence)} docs")
    if not evidence:
        print("  FAIL: No evidence retrieved")
        return False
    best = evidence[0]
    print(f"      Best: score={best.score:.4f}  source={best.source}")
    print(f"      Title: {best.title[:70]}")
    if best.verdict:
        print(f"      Doc verdict: {best.verdict}")

    # Step 3: Extract claims
    print("  [3] Extracting claims...", end=" ")
    claims = extract_claims(query, "en")
    print(f"got {len(claims)} claims")

    # Step 4: Synthesize verdict
    print("  [4] Synthesizing verdict...", end=" ")
    result = synthesize_verdict(
        query=query, language="en",
        extracted_claims=claims, evidence=evidence,
    )
    print("done")

    print(f"\n  RESULT:")
    print(f"    Verdict:     {result['verdict']}")
    print(f"    Confidence:  {result['confidence']:.2f}")
    print(f"    Summary:     {result['summary'][:120]}")
    print(f"    Explanation: {result['explanation'][:150]}")
    print(f"    Citations:   {len(result.get('citations', []))}")
    for c in result.get("citations", [])[:2]:
        print(f"      - [{c.get('source','')}] {c.get('title','')[:60]}")

    if result["verdict"] == expected_verdict:
        print(f"\n  PASS: verdict == '{expected_verdict}'")
        return True
    else:
        print(f"\n  WARN: got '{result['verdict']}', expected '{expected_verdict}'")
        if best.verdict == expected_verdict:
            print(f"  (Evidence has correct verdict — synthesis may need LLM tuning)")
        return False


def main():
    sep("Forward Fact — End-to-End Pipeline Verification")
    settings = get_settings()
    print(f"  LLM Provider:    {settings.LLM_PROVIDER}")
    print(f"  LLM Available:   {settings.llm_available}")
    print(f"  Gemini Model:    {settings.GEMINI_MODEL}")
    print(f"  Similarity Threshold: {settings.SIMILARITY_THRESHOLD}")
    print(f"  Vector Limit:    {settings.VECTOR_LIMIT}")
    print(f"  Embedding Model: {settings.EMBEDDING_MODEL_NAME}")

    results = {}

    results["embedding"] = test_embedding()
    results["mongodb"] = test_mongodb()

    if results["mongodb"]:
        test_vector_search("Sukanya Samriddhi Yojana interest rate revised to 8.2%")

    results["sukanya"] = test_full_pipeline(
        "Sukanya Samriddhi Yojana interest rate revised to 8.2%", "TRUE"
    )
    results["student50000"] = test_full_pipeline(
        "₹50,000 being given to every college student under PM Scholarship Scheme", "FALSE"
    )

    sep("SUMMARY")
    for name, ok in results.items():
        status = "PASS" if ok else "FAIL"
        print(f"  {name:15s}  {status}")
    sep()
    print("Verification complete.")
    print("Restart AI service: ..\\data-pipeline\\venv\\Scripts\\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000")


if __name__ == "__main__":
    main()
