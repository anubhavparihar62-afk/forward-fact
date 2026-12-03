"""
scraper_pib.py - Forward Fact - The Narrative
=============================================

Scrapes PIB Fact Check & myScheme.gov.in data and inserts 15 realistic seed
records (including the ₹50,000 student scheme hoax) into MongoDB Atlas
`knowledge_corpus` collection.

The knowledge corpus is the retrieval source for the RAG pipeline. Each
record carries a `text` field (used for embedding) and structured metadata
(source, category, language, claim, verdict, explanation) used by the LLM
grounding prompts.

Usage:
    python scraper_pib.py              # Insert seed records only
    python scraper_pib.py --scrape     # Also attempt live scraping
"""

import argparse
import hashlib
import logging
import os
import re
import sys
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

# Load .env from the project root (forward-fact/.env) first, then local .env
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
load_dotenv()

# ──────────────────────────────────────────────────────────────
# Configuration & Logging
# ──────────────────────────────────────────────────────────────

MONGODB_URI = os.getenv("MONGODB_URI", "")
DB_NAME = "forward_fact_db"
COLLECTION = "knowledge_corpus"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("scraper_pib")

# HTTP headers for scraping
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9,hi;q=0.8",
}

# ──────────────────────────────────────────────────────────────
# 15 Seed Records
# ──────────────────────────────────────────────────────────────

SEED_RECORDS = [
    # ── 1. The ₹50,000 student scheme hoax (the flagship debunk) ──
    {
        "title": "Fake claim: ₹50,000 being given to every college student under PM Scholarship Scheme",
        "text": (
            "PIB FACT CHECK: A viral message circulating on WhatsApp and social media "
            "claims that the Government of India is giving ₹50,000 to every college student "
            "under the 'PM Scholarship Scheme.' This claim is FALSE. No such scheme exists. "
            "The PM Scholarship Scheme (PMSS) is administered by the Ministry of Home Affairs "
            "under the National Defence Fund and is exclusively for the wards of ex-servicemen "
            "and ex-Coast Guard personnel, not for all college students. The scholarship amount "
            "is also not ₹50,000. The viral message is fabricated and has no official basis. "
            "Citizens are advised to verify any government scheme information on official "
            "portals such as myScheme.gov.in or india.gov.in before forwarding."
        ),
        "source": "PIB Fact Check",
        "source_url": "https://scholarships.gov.in/",
        "category": "Welfare Scheme",
        "sub_category": "Scholarship",
        "language": "en",
        "claim": "₹50,000 is being given to every college student under PM Scholarship Scheme",
        "verdict": "FALSE",
        "explanation": (
            "No such scheme exists. The real PM Scholarship Scheme is for wards of "
            "ex-servicemen only and the amount is not ₹50,000. The viral message is fabricated."
        ),
        "published_date": "2024-06-15",
        "is_seed": True,
    },
    # ── 2. PM-KISAN 17th installment (TRUE) ──
    {
        "title": "PM-KISAN 17th installment released - over ₹20,000 crore disbursed to 9.26 crore farmers",
        "text": (
            "PIB PRESS RELEASE: The 17th installment of the Pradhan Mantri Kisan Samman Nidhi "
            "(PM-KISAN) scheme was released by the Prime Minister. Over ₹20,000 crore was "
            "transferred directly to the bank accounts of approximately 9.26 crore eligible "
            "farmer families across the country. Under PM-KISAN, eligible farmer families "
            "receive ₹6,000 per year in three equal installments of ₹2,000 each, paid directly "
            "through Direct Benefit Transfer (DBT) into their Aadhaar-linked bank accounts. "
            "This is a genuine government press release."
        ),
        "source": "PIB Fact Check",
        "source_url": "https://www.pib.gov.in/PressReleasePage.aspx?PRID=2025877",
        "category": "Welfare Scheme",
        "sub_category": "Agriculture",
        "language": "en",
        "claim": "PM-KISAN 17th installment of ₹2,000 per farmer has been released",
        "verdict": "TRUE",
        "explanation": (
            "The 17th installment was officially released. Over ₹20,000 crore was "
            "disbursed to 9.26 crore farmers. Each eligible farmer receives ₹2,000 per installment."
        ),
        "published_date": "2024-06-24",
        "is_seed": True,
    },
    # ── 3. Free recharge rumor (FALSE) ──
    {
        "title": "Fake claim: Government giving free ₹199 recharge to all citizens",
        "text": (
            "PIB FACT CHECK: A viral WhatsApp message claims that the Government of India "
            "is providing a free ₹199 mobile recharge to every citizen as part of a "
            "'Digital India Free Recharge Scheme.' This claim is FALSE and fabricated. "
            "No such scheme has been announced by the Government of India. The message "
            "often contains a link to a fraudulent website designed to collect personal "
            "information. Citizens should not click on such links or share personal details. "
            "Any genuine government scheme is announced through official channels."
        ),
        "source": "PIB Fact Check",
        "source_url": "https://www.pib.gov.in/aboutfactchecke.aspx?reg=3&lang=1",
        "category": "Digital Fraud",
        "sub_category": "Telecom",
        "language": "en",
        "claim": "Government is giving free ₹199 mobile recharge to all citizens under Digital India Free Recharge Scheme",
        "verdict": "FALSE",
        "explanation": (
            "No such scheme exists. The message is a phishing attempt containing fraudulent "
            "links. No free recharge scheme has been announced by the Government of India."
        ),
        "published_date": "2024-03-10",
        "is_seed": True,
    },
    # ── 4. Ayushman Bharat PMJAY eligibility (myScheme info) ──
    {
        "title": "Ayushman Bharat PM-JAY: Health coverage of ₹5 lakh per family per year",
        "text": (
            "Ayushman Bharat Pradhan Mantri Jan Arogya Yojana (PM-JAY) provides a health "
            "cover of ₹5 lakh per family per year for secondary and tertiary care "
            "hospitalization. The scheme is available to eligible families identified "
            "through the Socio-Economic Caste Census (SECC) 2011 database. Eligible "
            "beneficiaries can avail cashless treatment at any empanelled public or private "
            "hospital across India. The scheme covers pre- and post-hospitalization expenses, "
            "and there is no cap on family size or age. As of 2024, the scheme has been expanded "
            "to include all senior citizens aged 70 years and above, regardless of economic status. "
            "Beneficiaries can verify eligibility using the Ayushman Bharat app or at any CSC."
        ),
        "source": "myScheme.gov.in",
        "source_url": "https://www.myscheme.gov.in/schemes/pmjay",
        "category": "Welfare Scheme",
        "sub_category": "Health",
        "language": "en",
        "claim": None,
        "verdict": None,
        "explanation": (
            "Official scheme information. PM-JAY provides ₹5 lakh health cover per family "
            "per year. Eligibility is based on SECC 2011. Senior citizens 70+ are now included."
        ),
        "published_date": "2024-09-11",
        "is_seed": True,
    },
    # ── 5. PMAY housing subsidy (MISLEADING) ──
    {
        "title": "Misleading claim: All families get ₹2.5 lakh subsidy under PMAY-Gramin regardless of income",
        "text": (
            "PIB FACT CHECK: A viral message claims that every family in India is entitled "
            "to a ₹2.5 lakh subsidy for building a house under Pradhan Mantri Awas Yojana "
            "(PMAY-Gramin). This claim is MISLEADING. While PMAY-Gramin does provide financial "
            "assistance, the amount varies by category and region, and the scheme has strict "
            "eligibility criteria. Only families without a pucca house, who are listed in the "
            "AwaasPlus survey (formerly SECC) and meet income and exclusion criteria, are "
            "eligible. The assistance is approximately ₹1.2 lakh in plain areas and ₹1.3 lakh "
            "in hilly/difficult areas, not ₹2.5 lakh for everyone. The claim distorts the "
            "actual scheme provisions to mislead."
        ),
        "source": "PIB Fact Check",
        "source_url": "https://pmayg.nic.in/netiay/home.aspx",
        "category": "Welfare Scheme",
        "sub_category": "Housing",
        "language": "en",
        "claim": "All families get ₹2.5 lakh subsidy under PMAY-Gramin regardless of income",
        "verdict": "MISLEADING",
        "explanation": (
            "PMAY-Gramin has eligibility criteria and the subsidy is ₹1.2 lakh (plain areas) "
            "to ₹1.3 lakh (hilly areas), not ₹2.5 lakh for everyone. The claim distorts facts."
        ),
        "published_date": "2024-04-20",
        "is_seed": True,
    },
    # ── 6. Old Pension Scheme reinstatement rumor (FALSE) ──
    {
        "title": "Fake circular: Old Pension Scheme reinstated for all government employees",
        "text": (
            "PIB FACT CHECK: A viral circular allegedly issued by the Department of Pension "
            "& Pensioners' Welfare claims that the Old Pension Scheme (OPS) has been "
            "reinstated for all central government employees from April 2024. This claim "
            "is FALSE. The circular is fabricated. The National Pension System (NPS) remains "
            "in effect for central government employees who joined service on or after "
            "January 1, 2004. Some state governments have made separate announcements "
            "regarding OPS for their employees, but no central government notification "
            "reinstating OPS has been issued. The viral circular is a forgery."
        ),
        "source": "PIB Fact Check",
        "source_url": "https://doppw.gov.in/en/national-pension-system",
        "category": "Pension",
        "sub_category": "Government Employees",
        "language": "en",
        "claim": "Old Pension Scheme has been reinstated for all central government employees from April 2024",
        "verdict": "FALSE",
        "explanation": (
            "The circular is fabricated. NPS remains in effect. No central government "
            "notification reinstating OPS has been issued."
        ),
        "published_date": "2024-02-28",
        "is_seed": True,
    },
    # ── 7. Free laptop distribution (FALSE) ──
    {
        "title": "Fake claim: Free laptops for all students under 'Digital India Laptop Scheme'",
        "text": (
            "PIB FACT CHECK: A viral message claims that the Government of India is distributing "
            "free laptops to all students under a 'Digital India Laptop Scheme' and asks "
            "students to register on a given link. This claim is FALSE. No such scheme "
            "exists. The Government of India has not announced any free laptop distribution "
            "program for all students. The registration link in the viral message is "
            "fraudulent and designed to collect personal data. Students and parents are "
            "advised not to share personal information on such links."
        ),
        "source": "PIB Fact Check",
        "source_url": "https://www.pib.gov.in/aboutfactchecke.aspx?reg=3&lang=1",
        "category": "Digital Fraud",
        "sub_category": "Education",
        "language": "en",
        "claim": "Government is giving free laptops to all students under Digital India Laptop Scheme",
        "verdict": "FALSE",
        "explanation": (
            "No such scheme exists. The registration link is fraudulent and designed to "
            "collect personal data. No free laptop distribution has been announced."
        ),
        "published_date": "2024-07-05",
        "is_seed": True,
    },
    # ── 8. Digital India free data claim (FALSE) ──
    {
        "title": "Fake claim: Government providing 5GB free data to every citizen under Digital India",
        "text": (
            "PIB FACT CHECK: A message circulating on social media claims that the Government "
            "of India is providing 5GB of free mobile data to every citizen under the "
            "'Digital India Free Data Scheme.' This claim is FALSE and has no basis. No "
            "such scheme has been announced or implemented. Telecom services in India are "
            "provided by private and public sector telecom operators on commercial terms. "
            "The Government does not provide free mobile data to citizens. The message "
            "may contain malicious links and should not be forwarded."
        ),
        "source": "PIB Fact Check",
        "source_url": "https://www.pib.gov.in/aboutfactchecke.aspx?reg=3&lang=1",
        "category": "Digital Fraud",
        "sub_category": "Telecom",
        "language": "en",
        "claim": "Government providing 5GB free data to every citizen under Digital India Free Data Scheme",
        "verdict": "FALSE",
        "explanation": (
            "No such scheme exists. The government does not provide free mobile data. "
            "Telecom services are provided commercially by telecom operators."
        ),
        "published_date": "2024-01-18",
        "is_seed": True,
    },
    # ── 9. PM Vishwakarma scheme (myScheme info) ──
    {
        "title": "PM Vishwakarma Yojana: Collateral-free loan up to ₹3 lakh for artisans and craftspeople",
        "text": (
            "PM Vishwakarma Yojana is a Central Sector Scheme launched by the Ministry of "
            "Micro, Small and Medium Enterprises. It provides recognition and support to "
            "traditional artisans and craftspeople (Vishwakarmas) through collateral-free "
            "enterprise development loans. The scheme offers two tranches: first tranche of "
            "₹1,00,000 and second tranche of ₹2,00,000, totaling ₹3,00,000. The interest rate "
            "is 5% with a moratorium of 6 months and repayment period of 18 months per tranche. "
            "Beneficiaries also receive a toolkit incentive of ₹15,000 and skill training. "
            "The scheme covers 18 traditional trades including carpentry, blacksmithing, "
            "tailoring, pottery, and more. Eligible beneficiaries must be engaged in one of "
            "the 18 trades and meet the prescribed income and asset criteria."
        ),
        "source": "myScheme.gov.in",
        "source_url": "https://www.myscheme.gov.in/schemes/pmvy",
        "category": "Welfare Scheme",
        "sub_category": "MSME",
        "language": "en",
        "claim": None,
        "verdict": None,
        "explanation": (
            "Official scheme information. PM Vishwakarma provides collateral-free loans "
            "up to ₹3 lakh in two tranches at 5% interest, plus ₹15,000 toolkit incentive."
        ),
        "published_date": "2023-09-17",
        "is_seed": True,
    },
    # ── 10. Sukanya Samriddhi interest rate (TRUE) ──
    {
        "title": "Sukanya Samriddhi Yojana interest rate revised to 8.2% for FY 2024-25",
        "text": (
            "PIB PRESS RELEASE: The Government of India has revised the interest rate on "
            "Sukanya Samriddhi Yojana (SSY) deposits to 8.2% per annum for the financial "
            "year 2024-25, effective from April 1, 2024. This is an increase from the "
            "previous rate of 8.0%. Sukanya Samriddhi Yojana is a small savings scheme "
            "designed for the girl child, where parents or legal guardians can open an "
            "account in the name of a girl child below the age of 10. The minimum annual "
            "deposit is ₹250 and the maximum is ₹1,50,000. The account matures after "
            "21 years from the date of opening. This rate revision is confirmed by official "
            "notification from the Ministry of Finance."
        ),
        "source": "PIB Fact Check",
        "source_url": "https://www.pib.gov.in/PressReleasePage.aspx?PRID=2216748&reg=3&lang=1",
        "category": "Welfare Scheme",
        "sub_category": "Savings",
        "language": "en",
        "claim": "Sukanya Samriddhi Yojana interest rate has been revised to 8.2% for FY 2024-25",
        "verdict": "TRUE",
        "explanation": (
            "Confirmed by official notification. The SSY interest rate is 8.2% for FY 2024-25, "
            "up from 8.0%. Minimum deposit ₹250, maximum ₹1,50,000 per year."
        ),
        "published_date": "2024-03-29",
        "is_seed": True,
    },
    # ── 11. Fake government job notification (FALSE) ──
    {
        "title": "Fake recruitment notification: Direct recruitment for 10,000 posts without exam",
        "text": (
            "PIB FACT CHECK: A viral recruitment notification claims that the Government of "
            "India has announced direct recruitment for 10,000 posts across various "
            "departments without any examination, and candidates need to pay a registration "
            "fee of ₹500. This claim is FALSE. The notification is fabricated. Government "
            "recruitment is conducted through established processes via the Union Public "
            "Service Commission (UPSC), Staff Selection Commission (SSC), and other "
            "recruiting agencies, and always involves a competitive examination. No "
            "genuine government recruitment requires a registration fee to be paid to a "
            "private account or website. The viral notification is a scam."
        ),
        "source": "PIB Fact Check",
        "source_url": "https://www.pib.gov.in/aboutfactchecke.aspx?reg=3&lang=1",
        "category": "Employment Fraud",
        "sub_category": "Recruitment",
        "language": "en",
        "claim": "Government announced direct recruitment for 10,000 posts without exam, registration fee ₹500",
        "verdict": "FALSE",
        "explanation": (
            "The notification is fabricated. Government recruitment involves competitive "
            "examinations and never requires a fee to be paid to private accounts."
        ),
        "published_date": "2024-05-12",
        "is_seed": True,
    },
    # ── 12. Kisan credit card loan waiver (FALSE) ──
    {
        "title": "Fake claim: All Kisan Credit Card loans to be waived",
        "text": (
            "PIB FACT CHECK: A viral message claims that the Government of India has "
            "announced a complete waiver of all Kisan Credit Card (KCC) loans. This "
            "claim is FALSE. No such announcement has been made by the Government of "
            "India. While the government provides interest subvention on KCC loans for "
            "timely repayment (up to 1.5% interest subvention and additional 3% for prompt "
            "repayment), there is no scheme for complete loan waiver. Loan waivers are "
            "announced through official channels and implemented by state governments in "
            "specific cases. The viral message is fabricated and aims to mislead farmers."
        ),
        "source": "PIB Fact Check",
        "source_url": "https://www.nabard.org/content.aspx?id=591",
        "category": "Welfare Scheme",
        "sub_category": "Agriculture",
        "language": "en",
        "claim": "All Kisan Credit Card loans are being waived by the Government of India",
        "verdict": "FALSE",
        "explanation": (
            "No loan waiver has been announced. The government provides interest subvention "
            "on KCC loans, not a complete waiver. The message is fabricated."
        ),
        "published_date": "2024-08-03",
        "is_seed": True,
    },
    # ── 13. Beti Bachao Beti Padhao scholarship (FALSE) ──
    {
        "title": "Fake scholarship: ₹25,000 for every girl child under Beti Bachao Beti Padhao",
        "text": (
            "PIB FACT CHECK: A viral message claims that the Government of India is giving "
            "₹25,000 to every girl child under the Beti Bachao Beti Padhao (BBBP) scheme "
            "and asks parents to register on a link. This claim is FALSE. Beti Bachao Beti "
            "Padhao is not a direct cash transfer scheme. It is an awareness and advocacy "
            "campaign aimed at addressing declining child sex ratio and promoting education "
            "and empowerment of the girl child. The scheme does not provide direct cash "
            "assistance to individual beneficiaries. The registration link in the viral "
            "message is fraudulent. Genuine scholarship schemes for girls are listed on "
            "the National Scholarship Portal (scholarships.gov.in)."
        ),
        "source": "PIB Fact Check",
        "source_url": "https://wcd.nic.in/bbbp-schemes",
        "category": "Welfare Scheme",
        "sub_category": "Scholarship",
        "language": "en",
        "claim": "₹25,000 is being given to every girl child under Beti Bachao Beti Padhao scheme",
        "verdict": "FALSE",
        "explanation": (
            "BBBP is an awareness campaign, not a direct cash transfer scheme. It does not "
            "provide ₹25,000 to girl children. Genuine scholarships are on scholarships.gov.in."
        ),
        "published_date": "2024-04-08",
        "is_seed": True,
    },
    # ── 14. Mudra loan interest subsidy (PARTIALLY_TRUE) ──
    {
        "title": "Claim about PM Mudra Yojana interest subsidy is partially true",
        "text": (
            "PIB FACT CHECK: A viral message claims that the Government of India provides "
            "a full interest subsidy on all PM Mudra Yojana (PMMY) loans up to ₹10 lakh. "
            "This claim is PARTIALLY TRUE. PMMY provides collateral-free loans up to ₹10 lakh "
            "for non-corporate, non-farm small/micro enterprises in three categories: Shishu "
            "(up to ₹50,000), Kishore (₹50,001 to ₹5 lakh), and Tarun (₹5 lakh to ₹10 lakh). "
            "However, there is no full interest subsidy. Borrowers pay interest at the rate "
            "applicable as per the lending institution's policy. Some specific sub-schemes "
            "like PMMY for women entrepreneurs may offer concessional interest rates, but "
            "there is no blanket interest waiver. The claim overstates the actual benefits."
        ),
        "source": "myScheme.gov.in",
        "source_url": "https://www.myscheme.gov.in/schemes/pmmy",
        "category": "Welfare Scheme",
        "sub_category": "MSME",
        "language": "en",
        "claim": "Government provides full interest subsidy on all PM Mudra Yojana loans up to ₹10 lakh",
        "verdict": "PARTIALLY_TRUE",
        "explanation": (
            "PMMY provides collateral-free loans up to ₹10 lakh, but there is no full "
            "interest subsidy. Borrowers pay applicable interest. Some concessions may exist "
            "for specific categories but not a blanket waiver."
        ),
        "published_date": "2024-02-14",
        "is_seed": True,
    },
    # ── 15. Fake government letter about free ration (FALSE) ──
    {
        "title": "Fake government letter: Free 5kg ration to all citizens under PMGKAY extended permanently",
        "text": (
            "PIB FACT CHECK: A viral letter allegedly issued by the Ministry of Consumer "
            "Affairs claims that free 5kg food grains under the Pradhan Mantri Garib Kalyan "
            "Anna Yojana (PMGKAY) have been extended permanently for all citizens. This "
            "claim is FALSE. The PMGKAY free food grain distribution was a temporary measure "
            "during the COVID-19 period. It was later integrated into the National Food "
            "Security Act (NFSA) for Antyodaya Anna Yojana (AAY) and Priority Households "
            "(PHH) beneficiaries under the PMGKAY-2023 scheme, which provides free food grains "
            "for one year and has been extended periodically. However, it is NOT for all  citizens - only for eligible NFSA beneficiaries identified by state governments."
            "The viral letter is a forgery and overstates the coverage."
        ),
        "source": "PIB Fact Check",
        "source_url": "https://dfpd.gov.in/pmgkay.htm",
        "category": "Welfare Scheme",
        "sub_category": "Food Security",
        "language": "en",
        "claim": "Free 5kg ration has been extended permanently for all citizens under PMGKAY",
        "verdict": "FALSE",
        "explanation": (
            "The letter is a forgery. Free food grains are only for eligible NFSA "
            "beneficiaries (AAY and PHH), not all citizens. The extension is periodic, "
            "not permanent."
        ),
        "published_date": "2024-09-01",
        "is_seed": True,
    },
]


# ──────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────

def generate_id(record: dict) -> str:
    """Generate a deterministic MongoDB _id from the record's content."""
    raw = f"{record['source']}|{record['title']}|{record.get('language', 'en')}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def connect_mongo() -> MongoClient:
    """Connect to MongoDB Atlas and return the client."""
    if not MONGODB_URI:
        log.error("MONGODB_URI environment variable is not set. "
                  "Copy .env.example to .env and fill in your Atlas connection string.")
        sys.exit(1)
    client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=10000)
    try:
        client.admin.command("ping")
        log.info("✓ Connected to MongoDB Atlas")
    except Exception as exc:
        log.error("Failed to connect to MongoDB Atlas: %s", exc)
        sys.exit(1)
    return client


# ──────────────────────────────────────────────────────────────
# Seed Record Insertion
# ──────────────────────────────────────────────────────────────

def insert_seed_records(collection):
    """Insert seed records into the knowledge_corpus collection."""
    inserted = 0
    updated = 0

    for record in SEED_RECORDS:
        record_id = generate_id(record)
        record["_id"] = record_id
        record["embedding_status"] = "pending"
        record["created_at"] = datetime.now(timezone.utc)
        record["updated_at"] = datetime.now(timezone.utc)

        try:
            collection.insert_one(record)
            inserted += 1
            log.info("  [+] Inserted: %s", record["title"][:80])
        except DuplicateKeyError:
            # Record already exists - update metadata
            collection.update_one(
                {"_id": record_id},
                {"$set": {
                    **{k: v for k, v in record.items() if k != "_id"},
                    "updated_at": datetime.now(timezone.utc),
                }},
            )
            updated += 1
            log.info("  [=] Updated:  %s", record["title"][:80])

    log.info("Seed records - inserted: %d, updated: %d", inserted, updated)
    return inserted + updated


# ──────────────────────────────────────────────────────────────
# PIB Fact Check Scraper
# ──────────────────────────────────────────────────────────────

PIB_FACT_CHECK_URL = "https://factcheck.pib.gov.in/"
PIB_FACT_CHECK_PAGES = 3  # number of pages to scrape


def scrape_pib_fact_check(collection):
    """Scrape PIB Fact Check articles from the official portal."""
    scraped = 0

    for page in range(1, PIB_FACT_CHECK_PAGES + 1):
        url = f"{PIB_FACT_CHECK_URL}page/{page}/" if page > 1 else PIB_FACT_CHECK_URL
        try:
            log.info("Scraping PIB Fact Check page %d...", page)
            resp = requests.get(url, headers=HEADERS, timeout=15)
            resp.raise_for_status()
        except requests.RequestException as exc:
            log.warning("Could not fetch PIB Fact Check page %d: %s", page, exc)
            continue

        soup = BeautifulSoup(resp.text, "lxml")
        articles = soup.select("article, .post, .factcheck-card, .entry")

        if not articles:
            # Fallback selector
            articles = soup.select("div[class*='post']")

        for article in articles:
            title_el = article.select_one("h2 a, h3 a, .entry-title a, .title a")
            if not title_el:
                continue

            title = title_el.get_text(strip=True)
            link = title_el.get("href", "")

            content_el = article.select_one(
                ".entry-content, .post-content, .excerpt, p"
            )
            content = content_el.get_text(strip=True) if content_el else title

            if not title or len(content) < 50:
                continue

            record = {
                "title": title,
                "text": content,
                "source": "PIB Fact Check",
                "source_url": link,
                "category": "Fact Check",
                "language": "en",
                "published_date": None,
                "is_seed": False,
                "scraped_at": datetime.now(timezone.utc),
            }
            record["_id"] = generate_id(record)
            record["embedding_status"] = "pending"

            try:
                collection.insert_one(record)
                scraped += 1
            except DuplicateKeyError:
                pass

    log.info("Scraped %d records from PIB Fact Check", scraped)
    return scraped


# ──────────────────────────────────────────────────────────────
# myScheme.gov.in Scraper
# ──────────────────────────────────────────────────────────────

MYSCHEME_API_URL = "https://www.myscheme.gov.in/api/v1/schemes"


def scrape_myscheme(collection):
    """Fetch scheme data from myScheme.gov.in."""
    scraped = 0

    try:
        log.info("Fetching scheme data from myScheme.gov.in...")
        resp = requests.get(MYSCHEME_API_URL, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        schemes = data.get("schemes", data.get("data", []))

        for scheme in schemes:
            title = scheme.get("schemeName", scheme.get("title", ""))
            description = scheme.get("schemeDescription", scheme.get("description", ""))
            ministry = scheme.get("ministry", scheme.get("department", ""))
            scheme_url = scheme.get("schemeUrl", "https://www.myscheme.gov.in/")

            if not title or not description:
                continue

            full_text = f"{title}. {description}"
            record = {
                "title": title,
                "text": full_text,
                "source": "myScheme.gov.in",
                "source_url": scheme_url,
                "category": "Welfare Scheme",
                "sub_category": ministry if ministry else "General",
                "language": "en",
                "is_seed": False,
                "scraped_at": datetime.now(timezone.utc),
            }
            record["_id"] = generate_id(record)
            record["embedding_status"] = "pending"

            try:
                collection.insert_one(record)
                scraped += 1
            except DuplicateKeyError:
                pass

    except requests.RequestException as exc:
        log.warning("Could not fetch myScheme data: %s", exc)
    except (ValueError, KeyError) as exc:
        log.warning("Error parsing myScheme response: %s", exc)

    log.info("Scraped %d records from myScheme.gov.in", scraped)
    return scraped


# ──────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Forward Fact data pipeline - scraper")
    parser.add_argument("--scrape", action="store_true",
                        help="Also attempt live scraping (PIB Fact Check + myScheme)")
    args = parser.parse_args()

    client = connect_mongo()
    db = client[DB_NAME]
    collection = db[COLLECTION]

    # Create indexes
    collection.create_index("source")
    collection.create_index("category")
    collection.create_index("language")
    collection.create_index("embedding_status")

    log.info("=" * 60)
    log.info("Forward Fact - Data Pipeline: Scraper")
    log.info("=" * 60)

    # Step 1: Insert seed records
    log.info("\n── Step 1: Inserting 15 seed records ──")
    total = insert_seed_records(collection)

    # Step 2: Optionally scrape live data
    if args.scrape:
        log.info("\n── Step 2: Scraping PIB Fact Check ──")
        total += scrape_pib_fact_check(collection)

        log.info("\n── Step 3: Scraping myScheme.gov.in ──")
        total += scrape_myscheme(collection)
    else:
        log.info("\n── Live scraping skipped (use --scrape to enable) ──")

    # Summary
    log.info("\n" + "=" * 60)
    log.info("Done! Total records in knowledge_corpus: %d", collection.count_documents({}))
    log.info("Records pending embedding: %d",
             collection.count_documents({"embedding_status": "pending"}))
    log.info("Run `python embed_and_load.py` to generate embeddings.")
    log.info("=" * 60)

    client.close()


if __name__ == "__main__":
    main()



