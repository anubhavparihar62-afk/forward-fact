# Forward Fact — The Narrative

> **Stop the Rumor. Know the Truth.**

**Forward Fact** is a production-ready, bilingual (English + Hindi) AI-powered fact-checking platform that verifies viral WhatsApp messages, forwarded screenshots, and welfare-scheme claims against official Government of India sources — in real time.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](#)
[![Java 17](https://img.shields.io/badge/Java-17-orange.svg)](#)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10+-blue.svg)](#)
[![Bootstrap 5](https://img.shields.io/badge/Bootstrap-5.3-purple.svg)](#)

---

## ✨ Features

| Feature | Detail |
|---------|--------|
| **Text Fact-Check** | Paste any viral message → 3-step RAG pipeline → verdict card |
| **Voice Input** | Browser SpeechRecognition (`hi-IN` / `en-IN`) → auto-fills textarea |
| **Screenshot OCR** | Upload WhatsApp screenshots → RapidOCR extracts text → same pipeline |
| **Audio Playback** | 🔊 Listen button reads verdict aloud in matching language voice |
| **PNG Verdict Poster** | Download/share a 1080×1080 verdict card via Canvas 2D API |
| **Bilingual UI** | Instant EN ↔ HI switch, Hindi verdict explanations from corpus |
| **Telegram Bot** | Forward any message to your bot → get instant fact-check reply |
| **WhatsApp Webhook** | Twilio Sandbox / Meta Cloud API integration |
| **Dashboard** | Total checks, verdict distribution, paginated history |

---

## 🏗️ Architecture

```
┌──────────────────────────┐
│   Frontend (port 3000)   │  HTML5 / CSS3 / Vanilla JS / Bootstrap 5.3
│  Voice • OCR • Canvas    │  Web Speech API • SpeechSynthesis • Fetch API
└──────────┬───────────────┘
           │  REST (JSON / multipart)
┌──────────▼───────────────┐
│   Spring Boot (port 8080)│  Java 17 · Spring Boot 3.2.3
│   Backend API            │  RestClient · MongoDB Audit Log
│   Telegram / WhatsApp    │  WebhookController · TelegramBotService
└──────────┬───────────────┘
           │  REST (RestClient)
┌──────────▼───────────────┐
│   FastAPI (port 8000)    │  Python 3.10+ · FastAPI 0.109
│   AI Microservice        │  BAAI/bge-m3 · Gemini 2.5 Flash · RapidOCR
└──────────┬───────────────┘
           │
┌──────────▼───────────────┐
│   MongoDB Atlas (cloud)  │  knowledge_corpus (19 docs + 1024-d vectors)
│   forward_fact_db        │  user_queries (audit log) · rag_cache
└──────────────────────────┘
```

### RAG Pipeline (3 stages)

| Stage | What happens |
|-------|-------------|
| **1. Retrieval** | Query → bge-m3 (1024-d) → Atlas `$vectorSearch` (cosine, numCandidates=50) → keyword/regex fallback → Google Fact Check API fallback |
| **2. Claim Extraction** | Gemini LLM Prompt 1 — atomic claims + entity normalization (scheme names, amounts, dates) |
| **3. Verdict Synthesis** | Gemini LLM Prompt 2 — labeled evidence (`[VERIFIED]` / `[DEBUNKED]`) → strict decision rules → TRUE / FALSE / PARTIALLY_TRUE / MISLEADING / UNVERIFIABLE |

---

## 🗂️ Directory Structure

```
forward-fact/
├── .env.example               # Copy to .env and fill in secrets
├── .gitignore
├── docker-compose.yml         # 3 services: ai-service, backend, nginx frontend
├── README.md
│
├── data-pipeline/             # Corpus scraping, embedding, evaluation
│   ├── scraper_pib.py         # 15 seed records (PIB Fact Check + myScheme)
│   ├── embed_and_load.py      # bge-m3 embeddings → Atlas upsert
│   ├── add_hindi_fields.py    # Hindi title_hi / explanation_hi fields
│   ├── update_corpus_verdicts.py  # Verdict fixes + 4 new TRUE/FALSE records
│   ├── fix_source_urls.py     # Replaces placeholder .gov.in URLs
│   └── evaluate.py            # Verdict Accuracy · Recall@3 · Macro-F1
│
├── ai-service/                # FastAPI AI microservice (port 8000)
│   ├── main.py                # POST /internal/analyze · /internal/analyze-image
│   ├── config.py              # Settings from .env
│   ├── schemas.py             # Pydantic models (AnalyzeRequest/Response)
│   ├── embedding_service.py   # BAAI/bge-m3 singleton (offline-safe)
│   ├── rag_service.py         # $vectorSearch + keyword + Google fallback
│   ├── llm_service.py         # Two-step Gemini prompts + rule-based fallback
│   ├── ocr_service.py         # RapidOCR → EasyOCR fallback + text cleaner
│   └── start_aiservice.ps1    # Windows launcher (OneDrive DLL guard)
│
├── backend-service/           # Spring Boot 3.x (port 8080)
│   └── src/main/java/com/forwardfact/
│       ├── controller/        # FactCheckController · WebhookController
│       ├── service/           # FactCheckService · TelegramBotService
│       ├── dto/               # FactCheckRequest · FactCheckResponse
│       ├── model/             # UserQuery (MongoDB document)
│       └── repository/        # UserQueryRepository
│
└── frontend/                  # Static UI (nginx, port 3000)
    ├── index.html
    ├── css/matte-theme.css    # Matte civic-tech theme (~1,100 lines)
    └── js/
        ├── i18n.js            # EN ↔ HI instant switcher (110+ keys)
        ├── api-client.js      # Fetch wrapper (auto-detects dev vs Docker)
        └── app.js             # Voice · OCR · Canvas poster · full pipeline UI
```

---

## ⚙️ Prerequisites

| Tool | Version | Notes |
|------|---------|-------|
| Java JDK | 17+ | For Spring Boot backend |
| Maven | 3.9+ | Or use `./mvnw` wrapper |
| Python | 3.10+ | For AI service + data pipeline |
| Node / npm | — | Not required (pure vanilla JS frontend) |
| MongoDB Atlas | free tier | Cloud cluster with vector search |
| Docker & Compose | latest | Optional — for containerised run |

---

## 🚀 Setup

### 1. Clone & configure

```bash
git clone https://github.com/anubhavparihar62-afk/forward-fact.git
cd forward-fact
cp .env.example .env
# Edit .env — add MongoDB Atlas URI, Gemini API key (starts with AIza...), etc.
```

### 2. Create MongoDB Atlas Vector Search Index

In Atlas → Collection `knowledge_corpus` → Search Indexes → Create Vector Index:

```json
{
  "fields": [{
    "type": "vector",
    "path": "embedding",
    "numDimensions": 1024,
    "similarity": "cosine"
  }]
}
```

Name: `vector_index`

### 3. Load the knowledge corpus

```bash
cd data-pipeline
pip install -r requirements.txt
python scraper_pib.py           # inserts 15 seed records
python update_corpus_verdicts.py # adds 4 more + fixes verdicts
python embed_and_load.py        # embeds all pending records with bge-m3
```

### 4a. Run with Docker (easiest)

```bash
docker-compose up --build
```

| Service | URL |
|---------|-----|
| Frontend | http://localhost:3000 |
| Backend API | http://localhost:8080 |
| AI Service health | http://localhost:8000/health |

### 4b. Run locally (3 terminals)

```powershell
# Terminal 1 — AI Service (Windows: use the launcher to avoid OneDrive DLL bug)
cd ai-service
.\start_aiservice.ps1

# Terminal 2 — Backend
cd backend-service
mvn spring-boot:run

# Terminal 3 — Frontend
cd frontend
python -m http.server 3000
```

---

## 🔑 Environment Variables

Copy `.env.example` to `.env` and fill in:

```env
MONGODB_URI=mongodb+srv://<user>:<pass>@<cluster>.mongodb.net/forward_fact_db
MONGODB_DB_NAME=forward_fact_db

# Gemini AI Studio key — MUST start with "AIza..."
# Get one free at https://aistudio.google.com/apikey
GEMINI_API_KEY=AIza...

# Optional
GROQ_API_KEY=            # Llama 3 via Groq (alternative LLM)
GOOGLE_FACT_CHECK_API_KEY=  # Google Fact Check Tools API fallback
AI_SERVICE_URL=http://localhost:8000

# Chat bots (leave blank to disable)
TELEGRAM_BOT_TOKEN=      # From @BotFather
WHATSAPP_VERIFY_TOKEN=   # Meta webhook verify token
```

---

## 📡 API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/fact-check` | POST | Text claim verification |
| `/api/v1/fact-check/image` | POST | Screenshot OCR + verification |
| `/api/v1/history` | GET | Paginated audit history |
| `/api/v1/stats` | GET | Dashboard statistics |
| `/api/v1/webhooks/telegram` | POST | Telegram Bot webhook |
| `/api/v1/webhooks/whatsapp` | GET/POST | Meta/Twilio WhatsApp webhook |

---

## 🏷️ Verdict Taxonomy

| Verdict | Meaning |
|---------|---------|
| `TRUE` | Accurate, confirmed by official .gov.in source |
| `FALSE` | Fabricated, scheme does not exist, or phishing scam |
| `PARTIALLY_TRUE` | Real scheme, but a figure or eligibility rule is wrong |
| `MISLEADING` | Factually correct details presented to deceive |
| `UNVERIFIABLE` | No verifiable claim found |

---

## 🛠️ Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | HTML5, CSS3, Vanilla JS, Bootstrap 5.3, Bootstrap Icons |
| Backend | Java 17, Spring Boot 3.2.3, Spring Data MongoDB |
| AI Service | Python 3.10+, FastAPI, sentence-transformers (BAAI/bge-m3) |
| LLM | Google Gemini 2.5 Flash (AI Studio) / Llama 3 via Groq |
| OCR | RapidOCR (ONNX Runtime) with EasyOCR fallback |
| Database | MongoDB Atlas + Atlas Vector Search (cosine, 1024-d) |
| Containerisation | Docker, docker-compose, Nginx |

---

## ⚠️ Windows / OneDrive Note

If the project folder is under OneDrive, PyTorch's native DLLs (asmjit.dll) may fail with `WinError 389`. Use `ai-service/start_aiservice.ps1` — it sets CWD to `%LOCALAPPDATA%` before launching uvicorn, which sidesteps the cloud-sync DLL block.

---

## 📄 License

MIT — see [LICENSE](LICENSE) for details.
