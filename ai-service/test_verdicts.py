"""
test_verdicts.py — Forward Fact verdict-accuracy verification
==============================================================

Runs the full retrieval + verdict pipeline (embedding -> retrieve ->
rule-based/LLM verdict) on 5 claims:

  TRUE #1:  PM-KISAN Rs 6,000/yr in three Rs 2,000 installments
  TRUE #2:  Ayushman Bharat PM-JAY Rs 5 lakh per family per year
  FALSE #1: 'Universal Subsidy Program 2026' Rs 30,000 to every citizen + OTP
  FALSE #2: Rs 50,000 to every college student under PM Scholarship
  PARTIALLY_TRUE: PM Mudra full interest subsidy claim

Run from %LOCALAPPDATA%\\forward-fact-aiservice (OneDrive DLL guard):
    Set-Location $env:LOCALAPPDATA\\forward-fact-aiservice
    $env:PYTHONPATH='...\\ai-service'
    ..\\data-pipeline\\venv\\Scripts\\python.exe ...\\ai-service\\test_verdicts.py
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("PYDANTIC_DISABLE_PLUGINS", "1")
os.environ.setdefault("HF_HUB_OFFLINE", "1")

AI_DIR = Path(r"c:\Users\ANUBHAV\OneDrive\Desktop\fproject\forward-fact\ai-service")
sys.path.insert(0, str(AI_DIR))

# OneDrive WinError 389 guard
_local = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
                      "forward-fact-aiservice")
os.makedirs(_local, exist_ok=True)
os.chdir(_local)

from dotenv import load_dotenv
load_dotenv(str(AI_DIR.parent / ".env"))

TESTS = [
    ("TRUE",
     "PM-KISAN gives Rs 6,000 per year to eligible farmer families in three "
     "installments of Rs 2,000 each"),
    ("TRUE",
     "Ayushman Bharat PM-JAY provides health coverage of Rs 5 lakh per "
     "family per year to eligible beneficiaries"),
    ("FALSE",
     "Government Universal Subsidy Program 2026: Rs 30,000 will be given to "
     "every Indian citizen, submit your Aadhaar and enter OTP to claim"),
    ("FALSE",
     "Rs 50,000 being given to every college student under PM Scholarship Scheme"),
    ("PARTIALLY_TRUE",
     "Government provides full interest subsidy on all PM Mudra Yojana loans "
     "up to Rs 10 lakh"),
]


def main():
    from embedding_service import embed_text
    from rag_service import retrieve
    from llm_service import extract_claims, synthesize_verdict

    print("=" * 70)
    print("Forward Fact — Verdict Accuracy Test (5 claims)")
    print("=" * 70)

    emb_ok = embed_text("warmup") is not None
    print(f"Embedding model: {'LOADED' if emb_ok else 'unavailable (keyword search)'}")

    results = []
    for expected, query in TESTS:
        print("\n" + "-" * 70)
        print(f"CLAIM  : {query[:90]}")
        print(f"EXPECT : {expected}")

        q_emb = embed_text(query) if emb_ok else None
        evidence = retrieve(query=query, query_embedding=q_emb, language="en")
        print(f"RETRIEVED: {len(evidence)} docs")
        if evidence:
            for i, d in enumerate(evidence[:3]):
                print(f"  [{i+1}] score={d.score:.3f} verdict={d.verdict or 'None'} "
                      f"title={d.title[:58]}")

        claims = extract_claims(query, "en")
        result = synthesize_verdict(query=query, language="en",
                                    extracted_claims=claims,
                                    evidence=evidence)
        verdict = result.get("verdict", "?")
        source = result.get("verdict_source", "?")
        ok = "PASS" if verdict == expected else "FAIL"

        print(f"VERDICT: {verdict:<16} source={source}")
        print(f"RESULT : {ok}")
        if evidence:
            print(f"TOP CIT: {evidence[0].title[:60]} -> {evidence[0].source_url[:50]}")
        results.append((expected, verdict, ok))

    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    passed = sum(1 for _, _, s in results if s == "PASS")
    for expected, got, status in results:
        print(f"  {status:<5} expected={expected:<16} got={got}")
    print(f"\n{passed}/5 PASSED")
    return 0 if passed == 5 else 1


if __name__ == "__main__":
    sys.exit(main())
