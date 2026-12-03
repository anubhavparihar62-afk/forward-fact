"""
update_corpus_verdicts.py — Forward Fact — The Narrative
========================================================

Fixes verdict-accuracy root causes in forward_fact_db.knowledge_corpus:

  1. Sets verdict="TRUE" + claim on the two neutral scheme-info docs
     (Ayushman Bharat PM-JAY, PM Vishwakarma) so TRUE claims about them
     stop returning UNVERIFIABLE.
  2. Inserts new TRUE scheme-fact records:
       - PM Scholarship Scheme (PMSS) — Rs 2,500/mo boys, Rs 3,000/mo girls
       - PM-KISAN scheme facts — Rs 6,000/yr in three Rs 2,000 installments
       - PM Awas Yojana (PMAY) — official assistance figures
  3. Inserts a FALSE debunk for the "Universal Subsidy Program 2026
     Rs 30,000 to every citizen" Aadhaar/OTP phishing scam.
  4. Computes 1024-d bge-m3 embeddings for the NEW records only
     (updated docs keep their existing embeddings — text unchanged).
  5. Clears rag_cache so stale retrievals are flushed.

Run:
    ..\\data-pipeline\\venv\\Scripts\\python.exe update_corpus_verdicts.py
"""

import argparse
import hashlib
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

# ── OneDrive WinError 389 guard: CWD to LOCALAPPDATA before torch import ──
_LOCAL_TMP = os.path.join(
    os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
    "forward-fact-aiservice",
)
os.makedirs(_LOCAL_TMP, exist_ok=True)
os.chdir(_LOCAL_TMP)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ai-service"))

from dotenv import load_dotenv

_root_env = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(str(_root_env))

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("update_corpus")

MONGODB_URI = os.getenv("MONGODB_URI", "")
DB_NAME = "forward_fact_db"
COLLECTION = "knowledge_corpus"

VERDICT_FIXES = [
    {
        "title_contains": "PM-JAY",
        "verdict": "TRUE",
        "claim": ("Ayushman Bharat PM-JAY provides Rs 5 lakh health coverage "
                  "per family per year to eligible beneficiaries"),
    },
    {
        "title_contains": "Vishwakarma",
        "verdict": "TRUE",
        "claim": ("PM Vishwakarma Yojana provides collateral-free loans up to "
                  "Rs 3 lakh at 5% interest with Rs 15,000 toolkit incentive"),
    },
]

NEW_RECORDS = [
    {
        "title": ("PM Scholarship Scheme (PMSS): Rs 2,500/month for boys and "
                  "Rs 3,000/month for girls — wards of ex-servicemen and CAPF"),
        "text": (
            "OFFICIAL SCHEME: The Prime Minister's Scholarship Scheme (PMSS) is "
            "administered by the Kendriya Sainik Board (KSB), Ministry of Defence, "
            "under the National Defence Fund. It is available exclusively to the "
            "wards (boys and girls) of ex-servicemen and ex-CAPF (Central Armed "
            "Police Forces) personnel. The scholarship amount is Rs 2,500 per "
            "month for boys and Rs 3,000 per month for girls, paid annually, for "
            "professional degree courses (medical, dental, engineering, etc.). "
            "Approximately 5,500 scholarships are awarded each year. Applications "
            "are accepted only through the official portal ksb.gov.in or "
            "scholarships.gov.in. Any message offering Rs 50,000 under a 'PM "
            "Scholarship' to every college student is a hoax — the real PMSS "
            "amounts are Rs 2,500/Rs 3,000 monthly and only for ex-servicemen's wards."
        ),
        "source": "myScheme.gov.in",
        "source_url": "https://www.ksb.gov.in/pmss.htm",
        "category": "Welfare Scheme",
        "sub_category": "Scholarship",
        "language": "en",
        "claim": ("PM Scholarship Scheme gives Rs 2,500 per month to boys and "
                  "Rs 3,000 per month to girls among wards of ex-servicemen"),
        "verdict": "TRUE",
        "explanation": (
            "Official scheme. PMSS provides Rs 2,500/month (boys) and Rs 3,000/month "
            "(girls) to wards of ex-servicemen and CAPF personnel via KSB."
        ),
        "published_date": "2024-01-15",
        "is_seed": True,
        "title_hi": ("पीएम स्कॉलरशिप स्कीम: भूतपूर्व सैनिकों के बच्चों को "
                     "₹2,500/माह (लड़के) और ₹3,000/माह (लड़कियां)"),
        "explanation_hi": (
            "आधिकारिक योजना: पीएम स्कॉलरशिप स्कीम केंद्रीय सैनिक बोर्ड (KSB) के "
            "तहत भूतपूर्व सैनिकों और CAPF कर्मियों के बच्चों को ₹2,500/माह (लड़के) "
            "और ₹3,000/माह (लड़कियां) छात्रवृत्ति देती है।"
        ),
    },
    {
        "title": ("PM-KISAN scheme facts: eligible farmer families receive "
                  "Rs 6,000 per year in three installments of Rs 2,000"),
        "text": (
            "OFFICIAL SCHEME: The Pradhan Mantri Kisan Samman Nidhi (PM-KISAN) "
            "provides income support of Rs 6,000 per year to every eligible "
            "landholding farmer family, paid in three equal installments of "
            "Rs 2,000 each every four months, directly into Aadhaar-linked bank "
            "accounts via DBT. There is no Rs 20,000 installment — the per-installment "
            "amount is exactly Rs 2,000. Eligibility is limited to landholding "
            "farmer families; institutional landholders and income-tax payers are "
            "excluded. Verification and registration happen only on the official "
            "portal pmkisan.gov.in."
        ),
        "source": "myScheme.gov.in",
        "source_url": "https://www.myscheme.gov.in/schemes/pm-kisan",
        "category": "Welfare Scheme",
        "sub_category": "Agriculture",
        "language": "en",
        "claim": ("PM-KISAN gives Rs 6,000 per year to farmer families in three "
                  "installments of Rs 2,000 each"),
        "verdict": "TRUE",
        "explanation": (
            "Official scheme. PM-KISAN pays Rs 6,000/year in three Rs 2,000 "
            "installments via DBT to eligible farmer families."
        ),
        "published_date": "2024-06-24",
        "is_seed": True,
        "title_hi": ("पीएम-किसान योजना: पात्र किसान परिवारों को ₹6,000 प्रति वर्ष, "
                     "₹2,000 की तीन किस्तों में"),
        "explanation_hi": (
            "आधिकारिक योजना: पीएम-किसान पात्र किसान परिवारों को ₹6,000 प्रति वर्ष "
            "₹2,000 की तीन किस्तों में DBT से भेजता है।"
        ),
    },
    {
        "title": ("PM Awas Yojana (PMAY): assistance of Rs 1.2 lakh (plain areas) "
                  "to Rs 1.3 lakh (hilly areas) for eligible rural households"),
        "text": (
            "OFFICIAL SCHEME: Pradhan Mantri Awas Yojana - Gramin (PMAY-G) provides "
            "financial assistance for pucca house construction to eligible rural "
            "households without a pucca house. The assistance is approximately "
            "Rs 1.2 lakh in plain areas and Rs 1.3 lakh in hilly, difficult and "
            "IAP districts, shared 60:40 between centre and state. Beneficiary "
            "selection is via the AwaasPlus survey with exclusion criteria "
            "(income tax payers, government employees, motor-vehicle owners, "
            "pucca-house owners are excluded). The scheme is NOT a Rs 2.5 lakh "
            "unconditional subsidy for all families. Urban counterpart PMAY-U "
            "offers interest subsidies on home loans via CLSS. All applications "
            "go through pmayg.nic.in or pmay-urban.gov.in only."
        ),
        "source": "myScheme.gov.in",
        "source_url": "https://pmayg.nic.in/netiay/home.aspx",
        "category": "Welfare Scheme",
        "sub_category": "Housing",
        "language": "en",
        "claim": ("PMAY-Gramin provides approximately Rs 1.2 lakh (plain) to "
                  "Rs 1.3 lakh (hilly) assistance to eligible rural households"),
        "verdict": "TRUE",
        "explanation": (
            "Official scheme. PMAY-G gives Rs 1.2-1.3 lakh assistance to eligible "
            "rural households selected via the AwaasPlus survey with exclusions."
        ),
        "published_date": "2024-04-20",
        "is_seed": True,
        "title_hi": ("पीएम आवास योजना: ग्रामीण पात्र परिवारों को ₹1.2 लाख "
                     "(मैदानी) से ₹1.3 लाख (पहाड़ी) तक सहायता"),
        "explanation_hi": (
            "आधिकारिक योजना: पीएम आवास (ग्रामीण) आवासप्लस सर्वे में चुने गए "
            "पात्र ग्रामीण परिवारों को ₹1.2–1.3 लाख तक की सहायता देती है।"
        ),
    },
    {
        "title": ("Fake scam: 'Government Universal Subsidy Program 2026' offers "
                  "Rs 30,000 to every Indian citizen via Aadhaar and OTP"),
        "text": (
            "SCAM ALERT: A viral message titled 'Government Universal Subsidy "
            "Program 2026' claims the Government of India will deposit Rs 30,000 "
            "into the account of every Indian citizen, and asks recipients to "
            "submit their Aadhaar number and an OTP on an unofficial link to "
            "claim the money. This is a PHISHING SCAM. No such program exists. "
            "The Government of India never distributes universal cash to every "
            "citizen, never asks citizens to submit OTPs on third-party links, "
            "and genuine DBT transfers require no registration on unofficial "
            "websites. The link steals Aadhaar details and bank credentials. "
            "Any message promising cash to 'every citizen' in exchange for "
            "Aadhaar/OTP is fraud. Report such messages and never share OTPs."
        ),
        "source": "PIB Fact Check",
        "source_url": "https://www.pib.gov.in/aboutfactchecke.aspx?reg=3&lang=1",
        "category": "Digital Fraud",
        "sub_category": "Phishing",
        "language": "en",
        "claim": ("'Universal Subsidy Program 2026' gives Rs 30,000 to every "
                  "Indian citizen on submitting Aadhaar and OTP"),
        "verdict": "FALSE",
        "explanation": (
            "This is a phishing scam. No universal cash program exists; the "
            "Government never asks for OTP on unofficial links. The message "
            "steals Aadhaar and banking credentials."
        ),
        "published_date": "2026-01-10",
        "is_seed": True,
        "title_hi": ("झूठा घोटाला: 'सरकारी सार्वभौमिक सब्सिडी कार्यक्रम 2026' — "
                     "हर नागरिक को ₹30,000, आधार और OTP मांगता है"),
        "explanation_hi": (
            "यह फिशिंग घोटाला है। कोई सार्वभौमिक नकद कार्यक्रम मौजूद नहीं है; सरकार "
            "गैर-आधिकारिक लिंक पर OTP कभी नहीं मांगती। यह संदेश आधार और बैंकिंग "
            "विवरण चुराता है।"
        ),
    },
]


def generate_id(source: str, title: str, language: str = "en") -> str:
    raw = f"{source}|{title}|{language}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def run(dry_run: bool = False):
    if not MONGODB_URI:
        log.error("MONGODB_URI not set")
        sys.exit(1)
    from pymongo import MongoClient
    client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=12000)
    client.admin.command("ping")
    col = client[DB_NAME][COLLECTION]
    log.info("Connected. Corpus has %d documents", col.count_documents({}))

    for fix in VERDICT_FIXES:
        q = {"title": {"$regex": fix["title_contains"], "$options": "i"}}
        docs = list(col.find(q, {"_id": 1, "title": 1, "verdict": 1}))
        for d in docs:
            log.info("%s FIX verdict: %s -> TRUE  (%s)",
                     "DRY-RUN" if dry_run else "PATCH",
                     d.get("verdict"), d["title"][:60])
            if not dry_run:
                col.update_one(
                    {"_id": d["_id"]},
                    {"$set": {"verdict": fix["verdict"],
                              "claim": fix["claim"],
                              "updated_at": datetime.now(timezone.utc)}},
                )

    log.info("Loading bge-m3 for embedding %d new records...", len(NEW_RECORDS))
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer("BAAI/bge-m3", trust_remote_code=True)

    texts = [r["text"] for r in NEW_RECORDS]
    vectors = model.encode(texts, normalize_embeddings=True,
                           show_progress_bar=False, convert_to_numpy=True)

    inserted = 0
    for rec, vec in zip(NEW_RECORDS, vectors):
        rec_id = generate_id(rec["source"], rec["title"], "en")
        if col.find_one({"_id": rec_id}):
            log.info("  SKIP (exists): %s", rec["title"][:70])
            continue
        doc = {
            "_id": rec_id,
            **rec,
            "embedding": vec.tolist(),
            "embedding_status": "done",
            "embedding_model": "BAAI/bge-m3",
            "embedding_dim": len(vec.tolist()),
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
        log.info("%s INSERT: %s", "DRY-RUN" if dry_run else "WRITE",
                 rec["title"][:70])
        if not dry_run:
            col.insert_one(doc)
        inserted += 1

    log.info("Inserted %d new records", inserted)

    if not dry_run:
        deleted = client[DB_NAME]["rag_cache"].delete_many({})
        log.info("Cleared %d rag_cache entries", deleted.deleted_count)

    log.info("\n--- Verification (verdict | title | claim | embedded) ---")
    for d in col.find({}, {"title": 1, "verdict": 1, "claim": 1,
                            "embedding_status": 1}).sort("title", 1):
        log.info("  %-8s %-58s claim=%-5s embedded=%s",
                 d.get("verdict") or "None",
                 (d.get("title") or "")[:57],
                 bool(d.get("claim")),
                 d.get("embedding_status"))

    client.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    if args.dry_run:
        log.info("=== DRY RUN ===")
    run(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
