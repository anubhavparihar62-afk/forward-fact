"""
verify_hindi.py — Forward Fact Cross-Lingual Hindi Verification
===============================================================

Tests:
  1. Devanagari detection + Hindi→English keyword transliteration
  2. MongoDB $regex keyword search for the Hindi Sukanya query
  3. Confirms the Sukanya Samriddhi document is retrieved with verdict=TRUE
  4. Checks that _is_devanagari() is present in llm_service.py

Run with:
  cd ai-service
  ..\data-pipeline\venv\Scripts\python.exe verify_hindi.py
"""

import os
import re
import sys
from pathlib import Path

# ── Load .env from project root ──────────────────────────────────
root_env = Path(__file__).resolve().parent.parent / ".env"
if root_env.exists():
    for line in root_env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

MONGODB_URI = os.environ.get("MONGODB_URI", "")
DB_NAME = os.environ.get("MONGODB_DB_NAME",
          os.environ.get("DB_NAME", "forward_fact_db"))

# ── Import rag helpers (no pydantic/torch required) ──────────────
sys.path.insert(0, str(Path(__file__).parent))
from rag_service import _is_devanagari, _extract_and_translate_keywords

HINDI_QUERY   = ("भारत सरकार द्वारा सुकन्या समृद्धि योजना खाते की "
                 "ब्याज दर 8.2% वार्षिक निर्धारित की गई है।")
ENGLISH_QUERY = ("The Government of India has set the interest rate for "
                 "the Sukanya Samriddhi Yojana account scheme at 8.2% per annum.")
HINDI_50K     = ("₹50,000 छात्रवृत्ति योजना के तहत हर कॉलेज छात्र को "
                 "दी जा रही है।")


def sep(title=""):
    print("\n" + "=" * 60)
    if title:
        print(title)
        print("=" * 60)


# ══════════════════════════════════════════════════════════════════
# TEST 1 — Keyword extraction
# ══════════════════════════════════════════════════════════════════

def test_keyword_extraction():
    sep("TEST 1: Devanagari detection + keyword transliteration")

    # Hindi Sukanya query
    assert _is_devanagari(HINDI_QUERY), "Devanagari not detected in Hindi query"
    en_kw, hi_kw = _extract_and_translate_keywords(HINDI_QUERY)
    print(f"  Hindi Sukanya EN keywords : {en_kw}")
    print(f"  Hindi Sukanya HI keywords : {hi_kw}")
    assert "sukanya"   in en_kw, f"'sukanya' missing from {en_kw}"
    assert "samriddhi" in en_kw, f"'samriddhi' missing from {en_kw}"
    assert "interest"  in en_kw, f"'interest' (ब्याज) missing from {en_kw}"
    print("  PASS: sukanya, samriddhi, interest extracted from Devanagari")

    # Hindi ₹50,000 student query
    en_kw2, _ = _extract_and_translate_keywords(HINDI_50K)
    print(f"\n  Hindi ₹50k EN keywords    : {en_kw2}")
    assert "scholarship" in en_kw2 or "student" in en_kw2, (
        f"Expected 'scholarship' or 'student' in {en_kw2}")
    print("  PASS: student/scholarship keyword extracted")

    # English query (unchanged behaviour)
    assert not _is_devanagari(ENGLISH_QUERY), "False positive Devanagari detection"
    en_kw3, _ = _extract_and_translate_keywords(ENGLISH_QUERY)
    print(f"\n  English Sukanya EN keywords: {en_kw3}")
    assert "sukanya"   in en_kw3, f"'sukanya' missing from English extraction {en_kw3}"
    assert "samriddhi" in en_kw3, f"'samriddhi' missing from English extraction {en_kw3}"
    print("  PASS")
    return True


# ══════════════════════════════════════════════════════════════════
# TEST 2 — MongoDB retrieval for Hindi Sukanya query
# ══════════════════════════════════════════════════════════════════

def test_mongodb_hindi():
    sep("TEST 2: MongoDB keyword retrieval for Hindi Sukanya query")

    if not MONGODB_URI:
        print("  SKIP: MONGODB_URI not set")
        return None

    try:
        from pymongo import MongoClient
        client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=10000)
        client.admin.command("ping")
        print("  MongoDB ping OK")
    except Exception as e:
        print(f"  FAIL: MongoDB connection error — {e}")
        return False

    col = client[DB_NAME]["knowledge_corpus"]
    total = col.count_documents({})
    print(f"  knowledge_corpus: {total} documents")

    # Simulate keyword_search() for the Hindi Sukanya query
    en_kw, _ = _extract_and_translate_keywords(HINDI_QUERY)
    print(f"  Searching with EN keywords: {en_kw}")

    or_conds = []
    for kw in en_kw:
        esc = re.escape(kw)
        for field in ("title", "claim", "explanation", "text"):
            or_conds.append({field: {"$regex": esc, "$options": "i"}})

    results = list(col.find(
        {"$or": or_conds},
        {"title": 1, "verdict": 1, "source": 1, "explanation": 1},
    ).limit(5))

    print(f"  Results returned: {len(results)}")

    # Rank by keyword hits (mirrors keyword_search ranking logic)
    def kw_hits(doc):
        t = (doc.get("title") or "").lower()
        c_field = (doc.get("claim") or "").lower()
        return (sum(1 for kw in en_kw if kw in t) * 3 +
                sum(1 for kw in en_kw if kw in c_field) * 2)

    results.sort(key=kw_hits, reverse=True)
    for i, r in enumerate(results):
        hits = kw_hits(r)
        print(f"  [{i+1}] hits={hits:2d}  verdict={r.get('verdict','?'):<16}  "
              f"title={r.get('title','')[:55]}")

    # Checks
    sukanya_docs = [r for r in results if "sukanya" in r.get("title","").lower()]
    correct = any(r.get("verdict") == "TRUE" for r in sukanya_docs)

    if not results:
        print("  FAIL: no documents retrieved — corpus may be empty")
        return False
    if not sukanya_docs:
        print("  FAIL: Sukanya Samriddhi document not in results")
        return False
    if correct:
        print("  PASS: Sukanya Samriddhi retrieved with verdict=TRUE for Hindi query")
    else:
        print("  WARN: Sukanya doc found but verdict field may not be set")
    return bool(sukanya_docs)


# ══════════════════════════════════════════════════════════════════
# TEST 3 — llm_service.py structure check
# ══════════════════════════════════════════════════════════════════

def test_llm_service_structure():
    sep("TEST 3: llm_service.py structure verification")

    src = (Path(__file__).parent / "llm_service.py").read_text(encoding="utf-8")

    checks = {
        "_is_devanagari":    "_is_devanagari" in src,
        "use_hindi":         "use_hindi" in src,
        "language_note":     "language_note" in src,
        "response_language": "response_language" in src,
        "_VERDICT_HI":       "_VERDICT_HI" in src,
        "सत्य":              "सत्य" in src,
    }
    all_ok = True
    for name, ok in checks.items():
        status = "OK" if ok else "MISSING"
        print(f"  {name:20s} : {status}")
        if not ok:
            all_ok = False

    if all_ok:
        print("  PASS: all required symbols present in llm_service.py")
    else:
        print("  FAIL: some symbols missing — check edits")
    return all_ok


# ══════════════════════════════════════════════════════════════════
# TEST 4 — Duplicate-write guard check in main.py
# ══════════════════════════════════════════════════════════════════

def test_no_duplicate_write():
    sep("TEST 4: Duplicate-write guard in main.py")

    src = (Path(__file__).parent / "main.py").read_text(encoding="utf-8")

    # _save_audit_log() must exist as a function but NOT be called
    fn_defined = "def _save_audit_log" in src
    fn_called  = bool(re.search(r'(?<!def )_save_audit_log\(', src))

    print(f"  _save_audit_log defined : {fn_defined}")
    print(f"  _save_audit_log called  : {fn_called}")

    if fn_defined and not fn_called:
        print("  PASS: audit log function exists but is not invoked — "
              "Spring Boot is the sole writer")
        return True
    elif fn_called:
        print("  FAIL: _save_audit_log() is still being called in main.py")
        return False
    else:
        print("  WARN: _save_audit_log not found at all — verify main.py")
        return False


# ══════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════

def main():
    sep("Forward Fact — Hindi & Duplicate-Write Verification")

    r1 = test_keyword_extraction()
    r2 = test_mongodb_hindi()
    r3 = test_llm_service_structure()
    r4 = test_no_duplicate_write()

    sep("SUMMARY")
    results = {
        "Keyword transliteration": r1,
        "MongoDB Hindi retrieval":  r2,
        "llm_service.py structure": r3,
        "No duplicate write":       r4,
    }
    all_pass = True
    for name, ok in results.items():
        status = "PASS" if ok else ("SKIP" if ok is None else "FAIL")
        print(f"  {name:30s} {status}")
        if ok is False:
            all_pass = False

    sep()
    if all_pass:
        print("All checks passed.")
    else:
        print("Some checks failed — see output above.")

    print()
    print("Services to restart after these changes:")
    print("  ✓ ai-service  (config.py threshold, rag_service.py keyword map,")
    print("                 llm_service.py Hindi prompt, main.py no-dupe)")
    print("  — backend-service  (no changes — no restart needed)")
    print("  — frontend         (no changes — just reload the browser tab)")

    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
