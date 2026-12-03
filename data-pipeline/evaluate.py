"""
evaluate.py — Forward Fact — The Narrative
==========================================

Evaluates the fact-checking system on a labeled test set using four metrics:

  1. Verdict Accuracy       — exact-match of predicted vs. gold verdict
  2. Citation Correctness    — whether predicted citations overlap gold citations
  3. Recall@3                — proportion of queries where gold source appears
                               in the top-3 retrieved documents
  4. Macro-F1                — macro-averaged F1 across all verdict classes

The test set is embedded in this file for reproducibility. Each test case
specifies a query, the gold verdict, gold citation source keywords, and
optionally the expected gold knowledge_corpus record title (for Recall@3).

Usage:
    python evaluate.py                    # Evaluate against AI service at :8000
    python evaluate.py --ai-url http://localhost:8000
    python evaluate.py --verbose          # Print per-query details
"""

import argparse
import json
import logging
import sys
from collections import Counter, defaultdict

import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("evaluate")

# ──────────────────────────────────────────────────────────────
# Labeled Test Set
# ──────────────────────────────────────────────────────────────

TEST_SET = [
    {
        "query": "₹50,000 being given to every college student under PM Scholarship Scheme",
        "language": "en",
        "gold_verdict": "FALSE",
        "gold_citation_sources": ["PIB Fact Check"],
        "gold_source_title": "Fake claim: ₹50,000 being given to every college student under PM Scholarship Scheme",
    },
    {
        "query": "Government is giving free ₹199 mobile recharge to all citizens",
        "language": "en",
        "gold_verdict": "FALSE",
        "gold_citation_sources": ["PIB Fact Check"],
        "gold_source_title": "Fake claim: Government giving free ₹199 recharge to all citizens",
    },
    {
        "query": "PM-KISAN 17th installment released ₹2000 per farmer",
        "language": "en",
        "gold_verdict": "TRUE",
        "gold_citation_sources": ["PIB Fact Check", "PIB"],
        "gold_source_title": "PM-KISAN 17th installment released — over ₹20,000 crore disbursed to 9.26 crore farmers",
    },
    {
        "query": "All families get ₹2.5 lakh subsidy under PMAY Gramin regardless of income",
        "language": "en",
        "gold_verdict": "MISLEADING",
        "gold_citation_sources": ["PIB Fact Check"],
        "gold_source_title": "Misleading claim: All families get ₹2.5 lakh subsidy under PMAY-Gramin regardless of income",
    },
    {
        "query": "Old Pension Scheme reinstated for all central government employees April 2024",
        "language": "en",
        "gold_verdict": "FALSE",
        "gold_citation_sources": ["PIB Fact Check"],
        "gold_source_title": "Fake circular: Old Pension Scheme reinstated for all government employees",
    },
    {
        "query": "Government distributing free laptops to all students under Digital India Laptop Scheme",
        "language": "en",
        "gold_verdict": "FALSE",
        "gold_citation_sources": ["PIB Fact Check"],
        "gold_source_title": "Fake claim: Free laptops for all students under 'Digital India Laptop Scheme'",
    },
    {
        "query": "Government providing 5GB free data to every citizen under Digital India",
        "language": "en",
        "gold_verdict": "FALSE",
        "gold_citation_sources": ["PIB Fact Check"],
        "gold_source_title": "Fake claim: Government providing 5GB free data to every citizen under Digital India",
    },
    {
        "query": "Sukanya Samriddhi Yojana interest rate revised to 8.2 percent",
        "language": "en",
        "gold_verdict": "TRUE",
        "gold_citation_sources": ["PIB Fact Check", "PIB"],
        "gold_source_title": "Sukanya Samriddhi Yojana interest rate revised to 8.2% for FY 2024-25",
    },
    {
        "query": "Government announced direct recruitment 10000 posts without exam registration fee 500",
        "language": "en",
        "gold_verdict": "FALSE",
        "gold_citation_sources": ["PIB Fact Check"],
        "gold_source_title": "Fake recruitment notification: Direct recruitment for 10,000 posts without exam",
    },
    {
        "query": "All Kisan Credit Card loans to be waived by government",
        "language": "en",
        "gold_verdict": "FALSE",
        "gold_citation_sources": ["PIB Fact Check"],
        "gold_source_title": "Fake claim: All Kisan Credit Card loans to be waived",
    },
    {
        "query": "25000 rupees for every girl child under Beti Bachao Beti Padhao",
        "language": "en",
        "gold_verdict": "FALSE",
        "gold_citation_sources": ["PIB Fact Check"],
        "gold_source_title": "Fake scholarship: ₹25,000 for every girl child under Beti Bachao Beti Padhao",
    },
    {
        "query": "Government full interest subsidy on all PM Mudra Yojana loans up to 10 lakh",
        "language": "en",
        "gold_verdict": "PARTIALLY_TRUE",
        "gold_citation_sources": ["myScheme.gov.in"],
        "gold_source_title": "Claim about PM Mudra Yojana interest subsidy is partially true",
    },
    {
        "query": "Free 5kg ration permanently for all citizens under PMGKAY",
        "language": "en",
        "gold_verdict": "FALSE",
        "gold_citation_sources": ["PIB Fact Check"],
        "gold_source_title": "Fake government letter: Free 5kg ration to all citizens under PMGKAY extended permanently",
    },
    {
        "query": "PM Vishwakarma Yojana collateral free loan up to 3 lakh for artisans",
        "language": "en",
        "gold_verdict": "TRUE",
        "gold_citation_sources": ["myScheme.gov.in"],
        "gold_source_title": "PM Vishwakarma Yojana: Collateral-free loan up to ₹3 lakh for artisans and craftspeople",
    },
    {
        "query": "Ayushman Bharat PMJAY health coverage 5 lakh per family per year",
        "language": "en",
        "gold_verdict": "TRUE",
        "gold_citation_sources": ["myScheme.gov.in"],
        "gold_source_title": "Ayushman Bharat PM-JAY: Health coverage of ₹5 lakh per family per year",
    },
]

ALL_VERDICTS = ["TRUE", "FALSE", "PARTIALLY_TRUE", "MISLEADING", "UNVERIFIABLE"]


# ──────────────────────────────────────────────────────────────
# API Client
# ──────────────────────────────────────────────────────────────

AI_ANALYZE_ENDPOINT = "/internal/analyze"


def call_ai_service(ai_url: str, query: str, language: str) -> dict:
    """Call the AI microservice's /internal/analyze endpoint."""
    payload = {"query": query, "language": language}
    url = f"{ai_url.rstrip('/')}{AI_ANALYZE_ENDPOINT}"
    try:
        resp = requests.post(url, json=payload, timeout=60)
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException as exc:
        log.error("AI service call failed for query '%s...': %s", query[:40], exc)
        return None


# ──────────────────────────────────────────────────────────────
# Metrics
# ──────────────────────────────────────────────────────────────

def compute_verdict_accuracy(predictions, gold):
    """Exact-match accuracy of predicted vs. gold verdicts."""
    if not predictions:
        return 0.0
    correct = sum(1 for p, g in zip(predictions, gold) if p == g)
    return correct / len(gold)


def compute_citation_correctness(pred_citations, gold_sources):
    """
    Citation correctness: for each query, check if at least one predicted
    citation source matches any gold source. Returns fraction of correct.
    """
    if not pred_citations:
        return 0.0
    correct = 0
    for pred_cits, gold_srcs in zip(pred_citations, gold_sources):
        if not gold_srcs:
            correct += 1  # no gold citations expected
            continue
        pred_source_names = set()
        for cit in pred_cits:
            src = cit.get("source", "") if isinstance(cit, dict) else str(cit)
            pred_source_names.add(src)
        # Check overlap
        if any(gs.lower() in " ".join(pred_source_names).lower()
               for gs in gold_srcs):
            correct += 1
    return correct / len(gold_sources)


def compute_recall_at3(retrieved_titles, gold_titles):
    """
    Recall@3: proportion of queries where the gold source title
    appears in the top-3 retrieved document titles (fuzzy match).
    """
    if not retrieved_titles:
        return 0.0
    correct = 0
    for retrieved, gold_title in zip(retrieved_titles, gold_titles):
        if not gold_title:
            correct += 1
            continue
        gold_lower = gold_title.lower()
        found = False
        for r_title in retrieved[:3]:
            r_lower = r_title.lower() if r_title else ""
            # Fuzzy: check significant overlap
            if gold_lower in r_lower or r_lower in gold_lower:
                found = True
                break
            # Token overlap
            gold_tokens = set(gold_lower.split())
            r_tokens = set(r_lower.split())
            if gold_tokens and r_tokens:
                overlap = len(gold_tokens & r_tokens) / len(gold_tokens)
                if overlap > 0.5:
                    found = True
                    break
        if found:
            correct += 1
    return correct / len(gold_titles)


def compute_macro_f1(predictions, gold, labels=None):
    """
    Macro-averaged F1 score across all verdict classes.
    Computes precision, recall, F1 for each class, then averages.
    """
    if labels is None:
        labels = ALL_VERDICTS

    f1_scores = []
    for label in labels:
        tp = sum(1 for p, g in zip(predictions, gold) if p == label and g == label)
        fp = sum(1 for p, g in zip(predictions, gold) if p == label and g != label)
        fn = sum(1 for p, g in zip(predictions, gold) if p != label and g == label)

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall / (precision + recall)) \
            if (precision + recall) > 0 else 0.0
        f1_scores.append(f1)

    return sum(f1_scores) / len(f1_scores)


def compute_confusion_matrix(predictions, gold, labels=None):
    """Build a confusion matrix dict for display."""
    if labels is None:
        labels = ALL_VERDICTS
    matrix = defaultdict(lambda: defaultdict(int))
    for p, g in zip(predictions, gold):
        matrix[g][p] += 1
    return {g: dict(matrix[g]) for g in labels}


# ──────────────────────────────────────────────────────────────
# Main Evaluation
# ──────────────────────────────────────────────────────────────

def run_evaluation(ai_url: str, verbose: bool = False):
    """Run the full evaluation suite."""
    log.info("=" * 60)
    log.info("Forward Fact — Evaluation Suite")
    log.info("AI Service: %s", ai_url)
    log.info("Test cases: %d", len(TEST_SET))
    log.info("=" * 60)

    # Collect predictions
    predictions = []
    gold_verdicts = []
    pred_citations = []
    gold_citation_sources = []
    retrieved_titles = []
    gold_source_titles = []
    results_detail = []

    for i, test_case in enumerate(TEST_SET):
        query = test_case["query"]
        language = test_case.get("language", "en")

        log.info("\n[%d/%d] Query: %s", i + 1, len(TEST_SET), query[:70])

        response = call_ai_service(ai_url, query, language)
        if response is None:
            predictions.append("UNVERIFIABLE")
            gold_verdicts.append(test_case["gold_verdict"])
            pred_citations.append([])
            gold_citation_sources.append(test_case["gold_citation_sources"])
            retrieved_titles.append([])
            gold_source_titles.append(test_case.get("gold_source_title", ""))
            results_detail.append({
                "query": query,
                "status": "API_ERROR",
            })
            continue

        pred_verdict = response.get("verdict", "UNVERIFIABLE")
        pred_cits = response.get("citations", [])
        # Extract retrieved titles from the response (if provided)
        retrieved = []
        for r in response.get("retrieved_documents", []):
            if isinstance(r, dict):
                retrieved.append(r.get("title", r.get("source_url", "")))

        predictions.append(pred_verdict)
        gold_verdicts.append(test_case["gold_verdict"])
        pred_citations.append(pred_cits)
        gold_citation_sources.append(test_case["gold_citation_sources"])
        retrieved_titles.append(retrieved)
        gold_source_titles.append(test_case.get("gold_source_title", ""))

        match = "✓" if pred_verdict == test_case["gold_verdict"] else "✗"
        log.info("  Gold: %-16s  Pred: %-16s  %s",
                 test_case["gold_verdict"], pred_verdict, match)
        log.info("  Citations: %d", len(pred_cits))

        if verbose:
            log.info("  Summary: %s", response.get("summary", "")[:100])
            for cit in pred_cits:
                log.info("    - [%s] %s",
                         cit.get("source", "?"), cit.get("title", "")[:60])

        results_detail.append({
            "query": query,
            "status": "OK",
            "gold_verdict": test_case["gold_verdict"],
            "pred_verdict": pred_verdict,
            "match": pred_verdict == test_case["gold_verdict"],
            "citations": pred_cits,
        })

    # ── Compute Metrics ──
    log.info("\n" + "=" * 60)
    log.info("EVALUATION RESULTS")
    log.info("=" * 60)

    verdict_acc = compute_verdict_accuracy(predictions, gold_verdicts)
    citation_corr = compute_citation_correctness(pred_citations, gold_citation_sources)
    recall3 = compute_recall_at3(retrieved_titles, gold_source_titles)
    macro_f1 = compute_macro_f1(predictions, gold_verdicts)

    log.info("")
    log.info("  Verdict Accuracy:     %.4f  (%.1f%%)", verdict_acc, verdict_acc * 100)
    log.info("  Citation Correctness: %.4f  (%.1f%%)", citation_corr, citation_corr * 100)
    log.info("  Recall@3:             %.4f  (%.1f%%)", recall3, recall3 * 100)
    log.info("  Macro-F1:             %.4f  (%.1f%%)", macro_f1, macro_f1 * 100)
    log.info("")

    # Confusion matrix
    cm = compute_confusion_matrix(predictions, gold_verdicts)
    log.info("Confusion Matrix (rows=gold, cols=predicted):")
    header = "  " + "  ".join(f"{l[:6]:>8}" for l in ALL_VERDICTS)
    log.info(header)
    for gold_label in ALL_VERDICTS:
        row_vals = [cm.get(gold_label, {}).get(p, 0) for p in ALL_VERDICTS]
        log.info("  %-12s %s", gold_label,
                 "  ".join(f"{v:>8}" for v in row_vals))

    # Verdict distribution
    gold_dist = Counter(gold_verdicts)
    pred_dist = Counter(predictions)
    log.info("\nVerdict Distribution:")
    for label in ALL_VERDICTS:
        log.info("  %-16s  Gold: %2d  Pred: %2d",
                 label, gold_dist.get(label, 0), pred_dist.get(label, 0))

    # Save detailed results
    report = {
        "timestamp": str(__import__("datetime").datetime.now()),
        "test_cases": len(TEST_SET),
        "metrics": {
            "verdict_accuracy": round(verdict_acc, 4),
            "citation_correctness": round(citation_corr, 4),
            "recall_at_3": round(recall3, 4),
            "macro_f1": round(macro_f1, 4),
        },
        "per_query_results": results_detail,
    }

    report_path = "evaluation_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False, default=str)
    log.info("\nDetailed report saved to: %s", report_path)

    return report


def main():
    parser = argparse.ArgumentParser(
        description="Forward Fact — Evaluation Suite"
    )
    parser.add_argument("--ai-url", default="http://localhost:8000",
                        help="AI service base URL (default: http://localhost:8000)")
    parser.add_argument("--verbose", action="store_true",
                        help="Print per-query details including summaries")
    args = parser.parse_args()

    run_evaluation(ai_url=args.ai_url, verbose=args.verbose)


if __name__ == "__main__":
    main()
