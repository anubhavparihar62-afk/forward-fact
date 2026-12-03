"""
scrape_pib.py — Forward Fact — The Narrative
============================================

Fetch recent PIB Fact Check RSS items (and optional myScheme.gov.in listings),
parse claim / verdict / explanation / source URL / published date, deduplicate
against forward_fact_db.knowledge_corpus, embed with local BAAI/bge-m3, and
upsert new records into MongoDB Atlas.

Usage:
    python scrape_pib.py --dry-run
    python scrape_pib.py --limit 20
    python scrape_pib.py --rss-url "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3"
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
load_dotenv()

MONGODB_URI = os.getenv("MONGODB_URI", "")
DB_NAME = os.getenv("DB_NAME", "") or os.getenv("MONGODB_DB_NAME", "forward_fact_db")
COLLECTION = os.getenv("KNOWLEDGE_COLLECTION", "knowledge_corpus")
MODEL_NAME = "BAAI/bge-m3"
EMBEDDING_DIM = 1024

DEFAULT_PIB_RSS = os.getenv(
    "PIB_RSS_URL",
    "https://www.pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3",
)
DEFAULT_MYSCHEME_URL = os.getenv(
    "MYSCHEME_URL",
    "https://www.myscheme.gov.in/search",
)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("scrape_pib")


def _localappdata_guard():
    """
    Switch CWD to %LOCALAPPDATA% before loading torch/sentence-transformers.
    Avoids Windows OneDrive WinError 389 when native DLLs are loaded from a
    synced working directory.
    """
    original = os.getcwd()
    local_tmp = os.path.join(
        os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
        "forward-fact-pipeline",
    )
    os.makedirs(local_tmp, exist_ok=True)
    try:
        os.chdir(local_tmp)
        log.info("CWD guard: %s (was %s)", local_tmp, original)
    except OSError as exc:
        log.warning("Could not chdir to LOCALAPPDATA (%s) — continuing", exc)
    return original


def _is_model_cached(model_name: str) -> bool:
    cache_dir_name = "models--" + model_name.replace("/", "--")
    roots = [Path.home() / ".cache" / "huggingface" / "hub"]
    hf_home = os.environ.get("HF_HOME", "")
    if hf_home:
        roots.append(Path(hf_home) / "hub")
    hf_hub_cache = os.environ.get("HUGGINGFACE_HUB_CACHE", "")
    if hf_hub_cache:
        roots.append(Path(hf_hub_cache))
    for root in roots:
        snaps_dir = root / cache_dir_name / "snapshots"
        if not snaps_dir.exists():
            continue
        for snap in snaps_dir.iterdir():
            if not snap.is_dir():
                continue
            has_tokenizer = (snap / "sentencepiece.bpe.model").exists() or (
                snap / "tokenizer.json"
            ).exists()
            has_weights = (snap / "pytorch_model.bin").exists() or (
                snap / "model.safetensors"
            ).exists()
            if has_tokenizer and has_weights:
                return True
    return False


def load_embedding_model():
    original_cwd = _localappdata_guard()
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    if _is_model_cached(MODEL_NAME):
        log.info("Enabling HuggingFace offline mode (BAAI/bge-m3 cached)")
    try:
        from sentence_transformers import SentenceTransformer

        try:
            model = SentenceTransformer(
                MODEL_NAME,
                trust_remote_code=True,
                model_kwargs={"use_safetensors": True, "local_files_only": True},
            )
        except Exception:
            model = SentenceTransformer(MODEL_NAME, trust_remote_code=True)
        test = model.encode(["warmup"], normalize_embeddings=True)
        log.info("✓ Embedding model loaded (dim=%d)", test.shape[1])
        return model
    finally:
        try:
            os.chdir(original_cwd)
        except OSError:
            pass


def _session() -> requests.Session:
    sess = requests.Session()
    sess.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/xml, text/xml, text/html;q=0.9, */*;q=0.8",
        "Accept-Language": "en-IN,en;q=0.9,hi;q=0.8",
        "Referer": "https://www.pib.gov.in/",
    })
    return sess


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    if "<" in raw:
        soup = BeautifulSoup(raw, "lxml")
        raw = soup.get_text(" ", strip=True)
    return re.sub(r"\s+", " ", raw).strip()


def _normalize_verdict(text: str) -> str:
    blob = (text or "").lower()
    if re.search(r"\bpartial(ly)?\s*true\b|\bmostly true\b|आंशिक", blob):
        return "PARTIALLY_TRUE"
    if re.search(r"\bmisleading\b|\bmixed\b|भ्रामक", blob):
        return "MISLEADING"
    if re.search(r"\bfalse\b|\bfake\b|\bfabricat|\bhoax\b|\brumour\b|\brumor\b|फेक|झूठ|गलत दावा", blob):
        return "FALSE"
    if re.search(r"\btrue\b|\bauthentic\b|\bverified\b|सत्यापित|सत्य", blob):
        return "TRUE"
    return "UNVERIFIABLE"


def _parse_pubdate(value: str) -> Optional[str]:
    if not value:
        return None
    value = value.strip()
    try:
        dt = parsedate_to_datetime(value)
        return dt.astimezone(timezone.utc).date().isoformat()
    except (TypeError, ValueError, OverflowError):
        pass
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(value[:19], fmt).date().isoformat()
        except ValueError:
            continue
    return value[:10] if len(value) >= 10 else value


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def parse_rss_items(xml_text: str) -> List[Dict[str, str]]:
    items: List[Dict[str, str]] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        log.error("RSS XML parse failed: %s", exc)
        return items

    nodes = []
    for el in root.iter():
        if _local_name(el.tag).lower() in {"item", "entry"}:
            nodes.append(el)

    for node in nodes:
        fields: Dict[str, str] = {}
        for child in list(node):
            name = _local_name(child.tag).lower()
            text = (child.text or "").strip()
            href = child.attrib.get("href") or child.attrib.get("url") or ""
            if name in {"title", "description", "summary", "content", "pubdate",
                        "published", "updated", "link", "guid"}:
                if name == "link" and href and not text:
                    text = href
                fields[name] = text or href
            if name == "content" and not text and child.text is None:
                fields["description"] = "".join(child.itertext())
        title = fields.get("title", "")
        link = fields.get("link") or fields.get("guid") or ""
        desc = fields.get("description") or fields.get("summary") or fields.get("content") or ""
        pub = fields.get("pubdate") or fields.get("published") or fields.get("updated") or ""
        if title or link:
            items.append({
                "title": _strip_html(title),
                "link": link.strip(),
                "description": _strip_html(desc),
                "pubdate": pub,
            })
    return items


def enrich_pib_article(sess: requests.Session, url: str, fallback_desc: str) -> Dict[str, str]:
    claim = fallback_desc
    explanation = fallback_desc
    if not url:
        return {"claim": claim, "explanation": explanation}
    try:
        resp = sess.get(url, timeout=20)
        resp.raise_for_status()
    except requests.RequestException as exc:
        log.debug("Article fetch failed (%s): %s", url, exc)
        return {"claim": claim, "explanation": explanation}

    soup = BeautifulSoup(resp.text, "lxml")
    for selector in [".innner-page-main-about-us-content", "#divContent",
                     ".ReleaseContent", "article", ".content", "#content"]:
        block = soup.select_one(selector)
        if block:
            text = re.sub(r"\s+", " ", block.get_text(" ", strip=True))
            if len(text) > 80:
                explanation = text[:4000]
                break
    if explanation == fallback_desc:
        paras = [p.get_text(" ", strip=True) for p in soup.find_all("p")]
        joined = " ".join(p for p in paras if p)
        if len(joined) > 40:
            explanation = joined[:4000]

    claim_match = re.search(
        r"(?:claim|viral message|rumour|rumor|news)\s*[:\-–]\s*(.+?)(?:\.|$)",
        explanation,
        re.IGNORECASE,
    )
    if claim_match:
        claim = claim_match.group(1).strip()
    elif fallback_desc:
        claim = fallback_desc
    else:
        claim = explanation[:280]
    return {"claim": claim, "explanation": explanation}


def records_from_pib(sess: requests.Session, rss_url: str, limit: int) -> List[Dict[str, Any]]:
    log.info("Fetching PIB RSS: %s", rss_url)
    try:
        resp = sess.get(rss_url, timeout=25)
        resp.raise_for_status()
    except requests.RequestException as exc:
        log.error("PIB RSS fetch failed: %s", exc)
        return []

    xml_text = resp.content.decode(resp.apparent_encoding or "utf-8", errors="replace")
    xml_text = xml_text.lstrip("\ufeff")
    items = parse_rss_items(xml_text)
    log.info("Parsed %d RSS items", len(items))
    records = []
    for item in items[:limit]:
        extra = enrich_pib_article(sess, item["link"], item["description"])
        title = item["title"]
        blob = title + " " + extra["explanation"]
        verdict = _normalize_verdict(blob)
        text = (
            f"Claim: {extra['claim']}\n"
            f"Verdict: {verdict}\n"
            f"Title: {title}\n"
            f"{extra['explanation']}"
        )
        records.append({
            "title": title,
            "claim": extra["claim"],
            "verdict": verdict,
            "explanation": extra["explanation"][:2000],
            "text": text[:8000],
            "source": "PIB Fact Check",
            "source_url": item["link"],
            "category": "Fact Check",
            "sub_category": "PIB",
            "language": "en",
            "published_date": _parse_pubdate(item["pubdate"]),
        })
    return records


def records_from_myscheme(sess: requests.Session, listing_url: str, limit: int) -> List[Dict[str, Any]]:
    log.info("Fetching myScheme listing: %s", listing_url)
    try:
        resp = sess.get(listing_url, timeout=25)
        resp.raise_for_status()
    except requests.RequestException as exc:
        log.warning("myScheme fetch failed: %s", exc)
        return []

    soup = BeautifulSoup(resp.text, "lxml")
    cards = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "/schemes/" not in href.lower() and "/scheme/" not in href.lower():
            continue
        title = a.get_text(" ", strip=True)
        if len(title) < 4:
            continue
        url = urljoin(listing_url, href)
        cards.append((title, url))

    seen = set()
    unique = []
    for title, url in cards:
        if url in seen:
            continue
        seen.add(url)
        unique.append((title, url))
        if len(unique) >= limit:
            break

    records = []
    for title, url in unique:
        desc = title
        try:
            page = sess.get(url, timeout=20)
            if page.ok:
                psoup = BeautifulSoup(page.text, "lxml")
                meta = psoup.find("meta", attrs={"name": "description"})
                if meta and meta.get("content"):
                    desc = meta["content"]
                else:
                    p = psoup.find("p")
                    if p:
                        desc = p.get_text(" ", strip=True)
        except requests.RequestException:
            pass
        text = f"Official scheme: {title}. {desc}"
        records.append({
            "title": title,
            "claim": title,
            "verdict": "TRUE",
            "explanation": desc[:2000],
            "text": text[:8000],
            "source": "myScheme.gov.in",
            "source_url": url,
            "category": "Scheme",
            "sub_category": "myScheme",
            "language": "en",
            "published_date": None,
        })
    log.info("Parsed %d myScheme records", len(records))
    return records


def connect_collection():
    if not MONGODB_URI:
        log.error("MONGODB_URI is not set")
        sys.exit(1)
    from pymongo import MongoClient
    client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=12000)
    client.admin.command("ping")
    log.info("✓ Connected to MongoDB Atlas db=%s", DB_NAME)
    return client, client[DB_NAME][COLLECTION]


def existing_keys(collection) -> set:
    keys = set()
    for doc in collection.find({}, {"source_url": 1, "title": 1}):
        url = (doc.get("source_url") or "").strip().lower()
        title = (doc.get("title") or "").strip().lower()
        if url:
            keys.add("url:" + url)
        if title:
            keys.add("title:" + title)
    return keys


def is_duplicate(rec: Dict[str, Any], keys: set) -> bool:
    url = (rec.get("source_url") or "").strip().lower()
    title = (rec.get("title") or "").strip().lower()
    if url and "url:" + url in keys:
        return True
    if title and "title:" + title in keys:
        return True
    return False


def embed_records(model, records: List[Dict[str, Any]]) -> None:
    texts = [r["text"] for r in records]
    embeddings = model.encode(
        texts,
        normalize_embeddings=True,
        show_progress_bar=False,
        convert_to_numpy=True,
    )
    for rec, emb in zip(records, embeddings):
        vec = emb.tolist()
        rec["embedding"] = vec
        rec["embedding_status"] = "done"
        rec["embedding_model"] = MODEL_NAME
        rec["embedding_dim"] = len(vec)


def upsert_records(collection, records: List[Dict[str, Any]]) -> int:
    written = 0
    now = datetime.now(timezone.utc)
    for rec in records:
        rec["updated_at"] = now
        rec.setdefault("created_at", now)
        rec.setdefault("tags", ["pib", "fact-check"] if rec["source"] == "PIB Fact Check" else ["myscheme"])
        url = rec.get("source_url") or ""
        filt = {"source_url": url} if url else {"title": rec.get("title")}
        collection.update_one(filt, {"$set": rec}, upsert=True)
        written += 1
    return written


def main():
    parser = argparse.ArgumentParser(description="Scrape PIB Fact Check and myScheme into knowledge_corpus")
    parser.add_argument("--dry-run", action="store_true",
                        help="Parse and embed without writing to MongoDB Atlas")
    parser.add_argument("--limit", type=int, default=12,
                        help="Max items per source (default: 12)")
    parser.add_argument("--rss-url", default=DEFAULT_PIB_RSS, help="PIB RSS URL")
    parser.add_argument("--myscheme-url", default=DEFAULT_MYSCHEME_URL,
                        help="myScheme listing URL")
    parser.add_argument("--skip-myscheme", action="store_true")
    parser.add_argument("--skip-embed", action="store_true",
                        help="Skip embedding (parse-only; still allowed with --dry-run)")
    args = parser.parse_args()

    sess = _session()
    records = records_from_pib(sess, args.rss_url, args.limit)
    if not args.skip_myscheme:
        records.extend(records_from_myscheme(sess, args.myscheme_url, min(args.limit, 8)))

    log.info("Fetched %d candidate records", len(records))

    keys: set = set()
    collection = None
    client = None
    try:
        client, collection = connect_collection()
        keys = existing_keys(collection)
        log.info("Existing corpus keys: %d", len(keys))
    except Exception as exc:
        if args.dry_run:
            log.warning("Mongo unavailable in dry-run (%s) — skip dedupe against Atlas", exc)
        else:
            log.error("MongoDB connection failed: %s", exc)
            sys.exit(1)

    new_records = [r for r in records if not is_duplicate(r, keys)]
    log.info("New records after dedupe: %d / %d", len(new_records), len(records))

    for rec in new_records:
        log.info(
            "  [%s] %s | %s | %s",
            rec["verdict"], rec["source"], rec["title"][:70], rec.get("source_url", "")[:80],
        )

    to_embed = new_records if new_records else records[: min(3, len(records))]
    if args.skip_embed:
        log.info("Skipping embedding (--skip-embed)")
    elif to_embed:
        log.info("Generating %d-d normalized embeddings for %d record(s)...",
                 EMBEDDING_DIM, len(to_embed if new_records else to_embed))
        model = load_embedding_model()
        embed_records(model, to_embed)
        if to_embed:
            log.info("Sample embedding dim=%d first3=%s",
                     len(to_embed[0]["embedding"]),
                     [round(x, 4) for x in to_embed[0]["embedding"][:3]])

    if args.dry_run:
        log.info("Dry-run complete — no writes to %s.%s", DB_NAME, COLLECTION)
        return

    if not new_records:
        log.info("Nothing new to upsert.")
        return
    written = upsert_records(collection, new_records)
    log.info("Upserted %d records into %s.%s", written, DB_NAME, COLLECTION)
    if client:
        client.close()


if __name__ == "__main__":
    main()
