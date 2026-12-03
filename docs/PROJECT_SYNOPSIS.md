# PROJECT SYNOPSIS

## FORWARD FACT — The Narrative
### "Stop the Rumor. Know the Truth."

**An AI-Powered Multilingual Fact-Checking System for Government of India Schemes and Notifications**

---

## 1. Project Title

**Forward Fact — The Narrative**: An AI-powered, bilingual (Hindi/English) fact-checking web application that verifies viral messages, WhatsApp forwards, screenshots, and welfare scheme (Yojana) claims against official Government of India sources using Retrieval-Augmented Generation (RAG).

---

## 2. Domain

**Civic Technology (Civic-Tech) / Anti-Misinformation**, combining:

- Fake-news detection and fact-checking
- Public welfare scheme (Yojana) information dissemination
- Artificial Intelligence — Natural Language Processing (NLP)
- Cross-lingual Information Retrieval (Hindi ↔ English)
- Speech and Image Processing (OCR, Speech-to-Text, Text-to-Speech)

---

## 3. Objective

To build a production-ready web platform that allows any citizen to instantly verify whether a forwarded message, viral claim, or scheme notification about a Government of India welfare programme is **TRUE, FALSE, PARTIALLY TRUE, MISLEADING, or UNVERIFIABLE** — with official citations — in **both Hindi and English**, via text, voice, or screenshot input.

**Specific objectives:**

1. Detect and debunk viral misinformation about government schemes (e.g., the "₹50,000 PM Scholarship" hoax) before it spreads.
2. Ground every verdict in official sources (PIB Fact Check, myScheme.gov.in, india.gov.in) — never in the LLM's parametric memory alone.
3. Provide native Hindi (Devanagari) support in both input and output, including speech input and audio playback.
4. Make verdicts shareable as downloadable PNG "verdict cards" for WhatsApp forwarding.
5. Expose the service as a Telegram Bot and WhatsApp webhook for verification directly inside chat apps.

---

## 4. Problem Statement

India's 500+ million WhatsApp users routinely receive forwarded messages claiming free money, fake scholarships, loan waivers, and fabricated government circulars. These messages spread faster than official clarifications, cause financial fraud (phishing links), erode trust in genuine welfare schemes, and disproportionately affect citizens with limited English literacy who receive these messages in Hindi.

Existing fact-checking resources (PIB's fact-check unit, news portals) require the user to *search* for a clarification; the misinformation arrives *pushed* to them. There is no accessible, bilingual, one-tap tool that takes a forwarded message as-is — text, voice, or screenshot — and returns a verdict with an official citation in the user's own language.

---

## 5. Proposed Solution

Forward Fact implements a **3-stage Retrieval-Augmented Generation (RAG) pipeline**:

| Stage | Process | Technology |
|-------|---------|-----------|
| **1. Retrieval** | Query embedded as 1024-d normalized vector; MongoDB Atlas Vector Search retrieves top-5 official documents (cosine similarity); keyword/regex + Hindi-transliteration fallback if vector search is unavailable; Google Fact Check Tools API as external fallback | BAAI/bge-m3, MongoDB Atlas $vectorSearch |
| **2. Claim Extraction** | LLM decomposes the message into atomic verifiable claims and normalises entities (scheme names, amounts, dates) | Google Gemini (JSON mode) / Llama 3 |
| **3. Verdict Synthesis** | A second LLM prompt grounds each extracted claim against retrieved evidence and produces a verdict, confidence score, Hindi/English explanation, and citations | Gemini 1.5/2.5 Flash, rule-based fallback |

When the LLM is unavailable, a **deterministic rule-based fallback** uses the top-ranked retrieved document's verdict — the system never returns a random answer.

---

## 6. System Architecture

```
┌─────────────────────┐
│  Frontend (3000)    │  HTML5/CSS3/Vanilla JS + Bootstrap 5
│  Voice/OCR/Poster   │  Speech Recognition, Canvas, Web Share
└──────────┬──────────┘
           │ REST (JSON / multipart)
┌──────────▼──────────┐
│  Spring Boot (8080) │  Java 17, REST API, audit log,
│  Backend API        │  Telegram/WhatsApp webhooks
└──────────┬──────────┘
           │ REST (RestClient)
┌──────────▼──────────┐
│  FastAPI (8000)     │  RAG pipeline, OCR (RapidOCR),
│  AI Microservice    │  Gemini/Llama 3 LLM, bge-m3 embeddings
└──────────┬──────────┘
           │
┌──────────▼──────────┐
│  MongoDB Atlas      │  knowledge_corpus (15+ documents,
│  (Cloud)            │  1024-d vectors) + user_queries (audit)
└─────────────────────┘
```

---

## 7. Technology Stack

### 7.1 Frontend

| Category | Technology |
|----------|-----------|
| Markup | HTML5 (semantic, canvas, drag-drop) |
| Styling | CSS3 (custom properties, keyframes, responsive), custom **Matte Civic-Tech theme** (~1,100 lines) |
| CSS Framework | **Bootstrap 5.3.2** (grid, flex, forms — via jsDelivr CDN) |
| Icon Library | Bootstrap Icons 1.11.2 |
| Language | **Vanilla JavaScript (ES2017+)** — module pattern (IIFE), async/await, zero build step |
| Voice Input | **Web Speech API** (`SpeechRecognition`, lang = `hi-IN` / `en-IN`) |
| Audio Playback | **SpeechSynthesis API** (verdict read aloud, bilingual voices) |
| Poster Generation | **HTML5 Canvas 2D** (1080×1080 PNG verdict card, Devanagari + Latin fonts) |
| Networking | Fetch API + AbortController (timeouts), FormData (multipart image upload) |
| Sharing | Web Share API, Clipboard API, WhatsApp deep-links |
| Internationalisation | Custom instant EN↔HI switcher (~110 translation keys, `data-i18n` attribute binding, localStorage persistence) |

*Not used (deliberate design choice): React.js, Tailwind CSS, Redux, jQuery, Webpack — the frontend is intentionally dependency-light vanilla JavaScript.*

### 7.2 Backend API

| Category | Technology |
|----------|-----------|
| Language / Platform | Java 17 |
| Framework | Spring Boot 3.2.3 (`spring-boot-starter-web`) |
| Data Access | Spring Data MongoDB |
| Validation | Bean Validation (Jakarta) |
| HTTP Client | Spring RestClient (with connect/read timeouts) |
| Server | Embedded Tomcat, port 8080 |
| Key Libraries | Jackson (JSON), Lombok |

### 7.3 AI Microservice

| Category | Technology |
|----------|-----------|
| Language | Python 3.10+ |
| Web Framework | FastAPI 0.109 + Uvicorn 0.27 |
| Embeddings | sentence-transformers 2.7 — **BAAI/bge-m3** (1024-dim, `normalize_embeddings=True`, offline cache) |
| LLM Provider | google-generativeai (Gemini 1.5/2.5 Flash, strict JSON mode); Groq (Llama 3) as alternate |
| OCR | rapidocr-onnxruntime 1.4 (ONNX Runtime, English + Hindi) with EasyOCR fallback |
| Data Access | PyMongo 4.6 |
| Image Handling | Pillow 13, OpenCV 4.11 |
| ML Runtime | PyTorch 2.6+, Transformers 4.44, NumPy |

### 7.4 Database & Vector Store

| Component | Detail |
|-----------|--------|
| Database | MongoDB Atlas (cloud) |
| Database name | `forward_fact_db` |
| Collection 1 | `knowledge_corpus` — PIB debunks + myScheme records with 1024-d bge-m3 vectors, vector index `vector_index` (cosine, numDimensions 1024) |
| Collection 2 | `user_queries` — audit log of every check (query, verdict, citations, source: TEXT / IMAGE_OCR / TELEGRAM / WHATSAPP) |
| Collection 3 | `rag_cache` — retrieval cache with 24-hour TTL |

### 7.5 DevOps & External Services

| Component | Technology |
|-----------|-----------|
| Containerisation | Docker (multi-stage builds), docker-compose (ai-service, backend, nginx frontend) |
| Reverse Proxy | Nginx (static files + `/api/` proxy) |
| Webhook Tunnelling | Cloudflare Tunnel / ngrok |
| External APIs | Google Fact Check Tools API, Telegram Bot API, Twilio WhatsApp API, Meta Cloud API |

---

## 8. Functional Modules

| # | Module | Description |
|---|--------|-------------|
| 1 | **Text Fact-Check** | Paste a viral message → 3-step animated RAG progress tracker → verdict card with confidence meter, individual claims, official citations, categories |
| 2 | **Voice Input** | Microphone button; browser speech recognition in Hindi (hi-IN) or English (en-IN) matching the active UI language; transcript fills the input box |
| 3 | **Screenshot OCR Fact-Check** | Upload/drag-drop image → RapidOCR extracts text → same RAG pipeline → OCR-extracted-text badge shows what the system read |
| 4 | **Audio Playback** | "Listen" button reads verdict + summary + explanation aloud in the matching language voice, with play/stop toggle |
| 5 | **PNG Verdict Poster** | Canvas-rendered 1080×1080 shareable card: Forward Fact branding, "OFFICIAL SCHEME VERIFICATION" badge, color-coded verdict stamp (VERIFIED TRUE / DEBUNKED FALSE / PARTIALLY TRUE / UNVERIFIABLE), confidence %, wrapped claim text (Devanagari + Latin), official .gov.in citation, timestamp; Web Share or download |
| 6 | **Bilingual UI (i18n)** | Instant English ↔ Hindi switching across ~110 UI strings; Hindi-localised verdicts served from corpus `title_hi` / `explanation_hi` fields |
| 7 | **Dashboard & History** | Statistics (total checks, verified true, debunked false, other), paginated recent-checks list with click-to-recheck |
| 8 | **Telegram Bot** | Webhook receives Telegram Update JSON, auto-detects Devanagari (U+0900–U+097F), runs fact-check, replies with emoji verdict header (✅ VERIFIED TRUE / ❌ DEBUNKED FALSE / ⚠️ PARTIALLY TRUE / ❓ UNVERIFIABLE), confidence, summary, and official .gov.in source URL |
| 9 | **WhatsApp Webhook** | Twilio form-urlencoded (Body, From) returning TwiML `<Response><Message>` and Meta Cloud API JSON (with hub verification handshake) |
| 10 | **Data Pipeline** | PIB/myScheme scraper with 15 realistic seed records (including the ₹50,000 student scholarship hoax), bge-m3 embedding loader (offline-safe), Hindi field localisation, evaluation suite (Verdict Accuracy, Citation Correctness, Recall@3, Macro-F1) |

---

## 9. Key Algorithms & Techniques

1. **Dense Vector Retrieval** — BAAI/bge-m3 embeddings (1024-d, normalised); MongoDB Atlas `$vectorSearch` with `numCandidates=50`, `limit=5`, cosine similarity.
2. **Cross-lingual Matching** — Hindi→English keyword transliteration map (~50 Devanagari scheme terms: सुकन्या→sukanya, किसान→kisan, आयुष्मान→ayushman…); similarity threshold 0.40 to retain cross-lingual matches that score 0.42–0.54.
3. **Citation Relevance Filtering** — top hit always kept; later citations included only if within 0.12 score of the top AND not carrying a contradicting verdict (prevents PM Vishwakarma appearing under a Sukanya query).
4. **Evidence[0] Authority Rule** — the top-ranked retrieved document's verdict is adopted directly; no majority voting that would let unrelated FALSE documents outvote the correct TRUE match.
5. **Clean Sentence Truncation** — summaries cut only at sentence boundaries (English `. ` and Devanagari `। `), never mid-word.
6. **LLM API-key Fast-Fail** — invalid Gemini keys (e.g., Vertex tokens starting "AQ.") rejected instantly with one warning; deterministic rule-based fallback guarantees a usable verdict.
7. **Stop-word Pollution Control** — generic terms (government, scheme, yojana, भारत, सरकार, योजना) excluded from keyword matching so specific scheme documents outrank generic FALSE hoaxes.

---

## 10. API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/fact-check` | POST | Text claim verification (JSON) |
| `/api/v1/fact-check/image` | POST | Screenshot OCR verification (multipart) |
| `/api/v1/history` | GET | Paginated audit history |
| `/api/v1/stats` | GET | Dashboard statistics |
| `/api/v1/webhooks/telegram` | POST | Telegram bot webhook |
| `/api/v1/webhooks/whatsapp` | GET/POST | Meta verification / Twilio+Meta message webhook |
| `/internal/analyze` | POST | AI-service text pipeline (internal) |
| `/internal/analyze-image` | POST | AI-service OCR pipeline (internal) |

---

## 11. Sample Verification Results

| Query (any language) | Verdict | Confidence | Top Citation |
|----------------------|---------|------------|--------------|
| "Sukanya Samriddhi Yojana interest rate 8.2%" (English) | TRUE | 75% | PIB Press Release PRID=2216748 |
| "सुकन्या समृद्धि योजना खाते की ब्याज दर 8.2%" (Hindi) | TRUE (सत्य) | 75% | PIB Press Release PRID=2216748 |
| "₹50,000 being given to every college student under PM Scholarship" | FALSE | 75% | scholarships.gov.in |
| "PM-KISAN 17th installment released" | TRUE | 75% | PIB PRID=2025877 |
| "Free ₹199 recharge for all citizens" | FALSE | 75% | PIB Fact Check Unit |

---

## 12. Expected Outcomes

1. Citizens can verify any Government of India scheme claim in under 10 seconds, in their own language.
2. Hindi-language users receive fully-Devanagari verdicts with explanations — no mixed-language output.
3. Every verdict is traceable to a working, official `.gov.in` citation.
4. Shareable PNG verdict cards turn each user into a counter-misinformation node.
5. Telegram/WhatsApp bots bring verification inside the very apps where misinformation spreads.

---

## 13. Future Scope

1. Live PIB RSS auto-ingestion for continuous corpus growth without manual runs.
2. WhatsApp Business API for proactive broadcast of debunked claims.
3. Browser extension for one-click verification of any selected text.
4. Expansion to more Indian languages (Tamil, Telugu, Bengali, Marathi) — BAAI/bge-m3 natively supports 100+ languages.
5. Fine-tuned cross-encoder reranker for higher citation precision.
6. Mobile app (React Native / Flutter) wrapping the same REST APIs.

---

## 14. Directory Structure

```
forward-fact/
├── docker-compose.yml          # 3 services + nginx
├── .env                        # secrets (Mongo Atlas, Gemini, Telegram)
├── data-pipeline/              # scraper_pib.py, embed_and_load.py,
│                               # add_hindi_fields.py, evaluate.py,
│                               # scrape_pib.py, fix_source_urls.py
├── ai-service/                 # main.py, config.py, schemas.py,
│                               # embedding_service.py, rag_service.py,
│                               # llm_service.py, ocr_service.py
├── backend-service/            # Spring Boot: controller/, service/,
│   └── src/main/java/          # dto/, model/, repository/, config/
│       └── com/forwardfact/    # FactCheckController, WebhookController,
│                               # FactCheckService, TelegramBotService
└── frontend/                   # index.html, css/matte-theme.css,
                                # js/i18n.js, js/api-client.js, js/app.js
```

---

*Prepared from the implemented codebase — all technologies, endpoints, and results listed are as built (November 2026).*
