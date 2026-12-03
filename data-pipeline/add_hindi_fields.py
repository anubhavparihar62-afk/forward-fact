"""
add_hindi_fields.py — Forward Fact — The Narrative
====================================================

Writes title_hi, explanation_hi (natural Hindi translations of every seed
record), and confirmed source_url values directly into every matching
document in forward_fact_db.knowledge_corpus.

Match strategy: regex on the English `title` field — no need to touch
the 1024-d embedding vectors.

Usage:
    ..\data-pipeline\venv\Scripts\python.exe add_hindi_fields.py
    ..\data-pipeline\venv\Scripts\python.exe add_hindi_fields.py --dry-run
"""

import argparse
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

# Load root .env then local .env (local overrides root if present)
_root_env = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(str(_root_env))
load_dotenv(str(Path(__file__).resolve().parent / ".env"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("add_hindi_fields")

MONGODB_URI = os.getenv("MONGODB_URI", "")
DB_NAME = "forward_fact_db"
COLLECTION = "knowledge_corpus"

# ---------------------------------------------------------------------------
# 15 seed records — Hindi localisations + verified source_url
# Each entry is matched against knowledge_corpus by a unique title fragment.
# ---------------------------------------------------------------------------
PATCHES = [
    # ── 1. ₹50,000 student scholarship hoax ──────────────────────────────
    {
        "title_contains": "50,000",
        "source": "PIB Fact Check",
        "title_hi": (
            "झूठा दावा: 'पीएम स्कॉलरशिप स्कीम' के तहत हर कॉलेज छात्र को "
            "₹50,000 दिए जा रहे हैं"
        ),
        "explanation_hi": (
            "यह दावा पूरी तरह झूठा है। पीएम स्कॉलरशिप स्कीम (PMSS) केवल "
            "भूतपूर्व सैनिकों और तटरक्षक कर्मियों के बच्चों के लिए है, "
            "न कि सभी कॉलेज छात्रों के लिए। वायरल संदेश मनगढ़ंत और बिना "
            "किसी आधिकारिक आधार के है।"
        ),
        "source_url": "https://scholarships.gov.in/",
    },
    # ── 2. PM-KISAN 17th installment ─────────────────────────────────────
    {
        "title_contains": "PM-KISAN 17th",
        "source": "PIB Fact Check",
        "title_hi": (
            "पीएम-किसान 17वीं किस्त जारी — 9.26 करोड़ किसानों को ₹20,000 "
            "करोड़ से अधिक का हस्तांतरण"
        ),
        "explanation_hi": (
            "17वीं किस्त आधिकारिक रूप से जारी की गई। लगभग 9.26 करोड़ पात्र "
            "किसान परिवारों के बैंक खातों में ₹20,000 करोड़ से अधिक सीधे "
            "DBT के माध्यम से भेजे गए। प्रत्येक पात्र किसान को प्रति किस्त "
            "₹2,000 मिलते हैं।"
        ),
        "source_url": "https://www.pib.gov.in/PressReleasePage.aspx?PRID=2025877",
    },
    # ── 3. Free ₹199 recharge hoax ───────────────────────────────────────
    {
        "title_contains": "199 recharge",
        "source": "PIB Fact Check",
        "title_hi": (
            "झूठा दावा: सरकार सभी नागरिकों को मुफ्त ₹199 मोबाइल रिचार्ज दे रही है"
        ),
        "explanation_hi": (
            "यह दावा पूरी तरह झूठा और मनगढ़ंत है। भारत सरकार की ओर से कोई "
            "मुफ्त मोबाइल रिचार्ज योजना घोषित नहीं की गई है। वायरल संदेश में "
            "दिया गया लिंक फर्जी वेबसाइट का है जो व्यक्तिगत जानकारी चुराती है। "
            "इसे साझा न करें।"
        ),
        "source_url": "https://www.pib.gov.in/aboutfactchecke.aspx?reg=3&lang=1",
    },
    # ── 4. Ayushman Bharat PM-JAY ─────────────────────────────────────────
    {
        "title_contains": "PM-JAY",
        "source": "myScheme.gov.in",
        "title_hi": (
            "आयुष्मान भारत PM-JAY: प्रति परिवार प्रति वर्ष ₹5 लाख का "
            "स्वास्थ्य बीमा कवर"
        ),
        "explanation_hi": (
            "आयुष्मान भारत PM-JAY के तहत पात्र परिवारों को माध्यमिक और तृतीयक "
            "अस्पताल भर्ती के लिए ₹5 लाख प्रति वर्ष का कैशलेस स्वास्थ्य कवर "
            "मिलता है। पात्रता SECC 2011 डेटाबेस पर आधारित है। 2024 से 70 वर्ष "
            "और उससे अधिक आयु के सभी वरिष्ठ नागरिकों को भी इसमें शामिल किया "
            "गया है।"
        ),
        "source_url": "https://www.myscheme.gov.in/schemes/pmjay",
    },
    # ── 5. PMAY-Gramin misleading ─────────────────────────────────────────
    {
        "title_contains": "PMAY-Gramin",
        "source": "PIB Fact Check",
        "title_hi": (
            "भ्रामक दावा: PMAY-ग्रामीण के तहत सभी परिवारों को बिना आय सीमा "
            "के ₹2.5 लाख की सब्सिडी"
        ),
        "explanation_hi": (
            "यह दावा भ्रामक है। PMAY-ग्रामीण में सख्त पात्रता मानदंड हैं। सहायता "
            "राशि मैदानी क्षेत्रों में ₹1.2 लाख और पहाड़ी/दुर्गम क्षेत्रों में "
            "₹1.3 लाख है, न कि ₹2.5 लाख। केवल आवासप्लस सर्वे में सूचीबद्ध और "
            "पात्रता शर्तें पूरी करने वाले परिवार लाभ ले सकते हैं।"
        ),
        "source_url": "https://pmayg.nic.in/netiay/home.aspx",
    },
    # ── 6. Old Pension Scheme fake circular ──────────────────────────────
    {
        "title_contains": "Old Pension Scheme",
        "source": "PIB Fact Check",
        "title_hi": (
            "झूठा परिपत्र: सभी सरकारी कर्मचारियों के लिए पुरानी पेंशन योजना "
            "बहाल की गई"
        ),
        "explanation_hi": (
            "यह परिपत्र फर्जी है। 1 जनवरी 2004 या उसके बाद सेवा में आए केंद्रीय "
            "सरकारी कर्मचारियों के लिए राष्ट्रीय पेंशन प्रणाली (NPS) लागू है। "
            "केंद्र सरकार की ओर से पुरानी पेंशन योजना बहाल करने की कोई अधिसूचना "
            "जारी नहीं की गई है।"
        ),
        "source_url": "https://doppw.gov.in/en/national-pension-system",
    },
    # ── 7. Free laptops hoax ─────────────────────────────────────────────
    {
        "title_contains": "Free laptops",
        "source": "PIB Fact Check",
        "title_hi": (
            "झूठा दावा: 'डिजिटल इंडिया लैपटॉप स्कीम' के तहत सभी छात्रों को "
            "मुफ्त लैपटॉप"
        ),
        "explanation_hi": (
            "यह दावा झूठा है। ऐसी कोई योजना मौजूद नहीं है। भारत सरकार ने सभी "
            "छात्रों को मुफ्त लैपटॉप देने की कोई योजना नहीं बनाई है। वायरल "
            "संदेश में दिया गया पंजीकरण लिंक फर्जी है और व्यक्तिगत डेटा चुराने "
            "के लिए बनाया गया है।"
        ),
        "source_url": "https://www.pib.gov.in/aboutfactchecke.aspx?reg=3&lang=1",
    },
    # ── 8. 5GB free data hoax ────────────────────────────────────────────
    {
        "title_contains": "5GB free data",
        "source": "PIB Fact Check",
        "title_hi": (
            "झूठा दावा: 'डिजिटल इंडिया फ्री डेटा स्कीम' के तहत हर नागरिक "
            "को 5GB मुफ्त मोबाइल डेटा"
        ),
        "explanation_hi": (
            "यह दावा पूरी तरह बेबुनियाद है। भारत सरकार नागरिकों को मुफ्त मोबाइल "
            "डेटा नहीं देती। दूरसंचार सेवाएं निजी और सार्वजनिक क्षेत्र के "
            "ऑपरेटरों द्वारा व्यावसायिक आधार पर प्रदान की जाती हैं। इस संदेश को "
            "आगे न भेजें।"
        ),
        "source_url": "https://www.pib.gov.in/aboutfactchecke.aspx?reg=3&lang=1",
    },
    # ── 9. PM Vishwakarma ────────────────────────────────────────────────
    {
        "title_contains": "Vishwakarma",
        "source": "myScheme.gov.in",
        "title_hi": (
            "पीएम विश्वकर्मा योजना: कारीगरों और शिल्पकारों को ₹3 लाख तक का "
            "बिना गारंटी ऋण"
        ),
        "explanation_hi": (
            "पीएम विश्वकर्मा योजना के तहत पारंपरिक कारीगरों और शिल्पकारों को "
            "5% ब्याज दर पर दो चरणों में ₹3 लाख तक का बिना गारंटी ऋण मिलता है — "
            "पहले चरण में ₹1 लाख और दूसरे चरण में ₹2 लाख। साथ ही ₹15,000 की "
            "टूलकिट सहायता और कौशल प्रशिक्षण भी दिया जाता है।"
        ),
        "source_url": "https://www.myscheme.gov.in/schemes/pmvy",
    },
    # ── 10. Sukanya Samriddhi 8.2% ──────────────────────────────────────
    {
        "title_contains": "Sukanya Samriddhi",
        "source": "PIB Fact Check",
        "title_hi": (
            "सुकन्या समृद्धि योजना की ब्याज दर वित्त वर्ष 2024-25 के लिए "
            "8.2% की गई"
        ),
        "explanation_hi": (
            "आधिकारिक अधिसूचना द्वारा पुष्टि की गई है। वित्त वर्ष 2024-25 के "
            "लिए सुकन्या समृद्धि योजना (SSY) की ब्याज दर 8.0% से बढ़ाकर 8.2% "
            "वार्षिक कर दी गई है। न्यूनतम जमा ₹250 और अधिकतम ₹1,50,000 "
            "प्रति वर्ष है। खाता 10 वर्ष से कम आयु की बालिका के नाम खोला "
            "जा सकता है।"
        ),
        "source_url": (
            "https://www.pib.gov.in/PressReleasePage.aspx?PRID=2216748&reg=3&lang=1"
        ),
    },
    # ── 11. Fake job notification ────────────────────────────────────────
    {
        "title_contains": "10,000 posts",
        "source": "PIB Fact Check",
        "title_hi": (
            "झूठी भर्ती अधिसूचना: बिना परीक्षा के 10,000 पदों पर सीधी भर्ती "
            "और ₹500 पंजीकरण शुल्क"
        ),
        "explanation_hi": (
            "यह अधिसूचना फर्जी है। सरकारी भर्ती UPSC, SSC और अन्य "
            "भर्ती एजेंसियों द्वारा प्रतिस्पर्धी परीक्षा के माध्यम से होती है। "
            "कोई भी असली सरकारी भर्ती निजी खाते में पंजीकरण शुल्क नहीं मांगती। "
            "यह संदेश एक धोखाधड़ी है।"
        ),
        "source_url": "https://www.pib.gov.in/aboutfactchecke.aspx?reg=3&lang=1",
    },
    # ── 12. KCC loan waiver hoax ─────────────────────────────────────────
    {
        "title_contains": "Kisan Credit Card",
        "source": "PIB Fact Check",
        "title_hi": (
            "झूठा दावा: सभी किसान क्रेडिट कार्ड ऋण माफ किए जाएंगे"
        ),
        "explanation_hi": (
            "कोई ऋण माफी घोषित नहीं की गई है। सरकार KCC ऋण पर ब्याज "
            "सहायता (इंटरेस्ट सबवेंशन) देती है, न कि पूर्ण माफी। यह वायरल "
            "संदेश किसानों को गुमराह करने के लिए बनाया गया है।"
        ),
        "source_url": "https://www.nabard.org/content.aspx?id=591",
    },
    # ── 13. Beti Bachao ₹25,000 hoax ────────────────────────────────────
    {
        "title_contains": "Beti Bachao",
        "source": "PIB Fact Check",
        "title_hi": (
            "झूठी छात्रवृत्ति: 'बेटी बचाओ बेटी पढ़ाओ' के तहत हर बालिका को "
            "₹25,000 दिए जाने का दावा"
        ),
        "explanation_hi": (
            "यह दावा झूठा है। बेटी बचाओ बेटी पढ़ाओ एक जागरूकता अभियान है, "
            "प्रत्यक्ष नकद हस्तांतरण योजना नहीं। इस योजना के तहत व्यक्तिगत "
            "लाभार्थियों को कोई नकद सहायता नहीं दी जाती। वायरल संदेश का "
            "पंजीकरण लिंक फर्जी है।"
        ),
        "source_url": "https://wcd.nic.in/bbbp-schemes",
    },
    # ── 14. PM Mudra partially true ──────────────────────────────────────
    {
        "title_contains": "Mudra Yojana",
        "source": "myScheme.gov.in",
        "title_hi": (
            "पीएम मुद्रा योजना के ब्याज सब्सिडी के दावे में आंशिक सत्यता"
        ),
        "explanation_hi": (
            "PMMY के तहत ₹10 लाख तक का बिना गारंटी ऋण मिलता है (शिशु, "
            "किशोर, तरुण श्रेणियां), लेकिन पूर्ण ब्याज सब्सिडी उपलब्ध नहीं "
            "है। ऋणकर्ता को बैंक की नीति के अनुसार ब्याज देना होता है। कुछ "
            "विशेष उप-योजनाओं में रियायती दर हो सकती है, लेकिन पूरी छूट नहीं।"
        ),
        "source_url": "https://www.myscheme.gov.in/schemes/pmmy",
    },
    # ── 15. PMGKAY free ration hoax ──────────────────────────────────────
    {
        "title_contains": "PMGKAY",
        "source": "PIB Fact Check",
        "title_hi": (
            "झूठा सरकारी पत्र: PMGKAY के तहत सभी नागरिकों को मुफ्त 5 किलो "
            "राशन स्थायी रूप से बढ़ाया गया"
        ),
        "explanation_hi": (
            "यह पत्र जाली है। PMGKAY के तहत मुफ्त खाद्यान्न केवल राष्ट्रीय "
            "खाद्य सुरक्षा अधिनियम (NFSA) के पात्र लाभार्थियों (AAY और PHH) "
            "को मिलता है, सभी नागरिकों को नहीं। विस्तार समय-समय पर होता है, "
            "स्थायी रूप से नहीं।"
        ),
        "source_url": "https://dfpd.gov.in/pmgkay.htm",
    },
]

# URLs that must never remain after the patch
BANNED_PATTERNS = [
    "factcheck.pib.gov.in/",
    "PRID=2010",
    "PRID=2025&",
    "PressReleaseIframePage",
]


def connect_mongo():
    if not MONGODB_URI:
        log.error("MONGODB_URI not set — check .env")
        sys.exit(1)
    from pymongo import MongoClient
    client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=12000)
    client.admin.command("ping")
    log.info("Connected to MongoDB Atlas")
    return client


def run(dry_run: bool = False):
    client = connect_mongo()
    col = client[DB_NAME][COLLECTION]
    total = col.count_documents({})
    log.info("knowledge_corpus: %d documents", total)

    patched = skipped = not_found = 0

    for patch in PATCHES:
        query = {
            "title": {"$regex": patch["title_contains"], "$options": "i"},
            "source": patch["source"],
        }
        docs = list(col.find(query, {"_id": 1, "title": 1,
                                      "source_url": 1, "explanation_hi": 1}))
        if not docs:
            log.warning("NOT FOUND: contains=%r  source=%s",
                        patch["title_contains"], patch["source"])
            not_found += 1
            continue

        for doc in docs:
            updates = {}
            for field in ("title_hi", "explanation_hi", "source_url"):
                if field in patch:
                    updates[field] = patch[field]
            if not updates:
                skipped += 1
                continue

            log.info("%s  %s",
                     "DRY-RUN" if dry_run else "PATCH",
                     doc["title"][:70])
            for k, v in updates.items():
                log.info("    %-20s = %s", k, (v or "")[:80])

            if not dry_run:
                col.update_one(
                    {"_id": doc["_id"]},
                    {"$set": {**updates,
                               "updated_at": datetime.now(timezone.utc)}},
                )
            patched += 1

    log.info("\n%s %d, skipped %d, not_found %d",
             "Would patch" if dry_run else "Patched", patched, skipped, not_found)

    # ── Verification pass ───────────────────────────────────────
    log.info("\n--- Verification ---")
    all_docs = list(col.find(
        {}, {"title": 1, "source_url": 1, "explanation_hi": 1}
    ).sort("title", 1))

    banned_found = []
    log.info("%-68s  %-60s  %s", "title", "source_url", "has_explanation_hi")
    for d in all_docs:
        url = d.get("source_url") or ""
        has_hi = bool(d.get("explanation_hi"))
        log.info("%-68s  %-60s  %s",
                 (d.get("title") or "")[:67], url[:59], has_hi)
        for bp in BANNED_PATTERNS:
            if bp in url:
                banned_found.append((d.get("title", ""), url, bp))

    log.info("")
    if banned_found:
        log.error("BANNED PATTERNS STILL PRESENT:")
        for title, url, bp in banned_found:
            log.error("  [%s]  %s  =>  %s", bp, title[:60], url)
        sys.exit(1)

    missing_hi = [d for d in all_docs if not d.get("explanation_hi")]
    if missing_hi:
        log.warning("%d record(s) still missing explanation_hi:", len(missing_hi))
        for d in missing_hi:
            log.warning("  %s", (d.get("title") or "")[:70])
    else:
        log.info("PASS: all records have explanation_hi and clean source_url.")

    client.close()


def main():
    parser = argparse.ArgumentParser(
        description="Add Hindi fields (title_hi, explanation_hi) + fix source_url in Atlas")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show changes without writing to MongoDB")
    args = parser.parse_args()
    if args.dry_run:
        log.info("=== DRY RUN ===")
    run(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
