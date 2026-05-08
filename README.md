# Adaptive RAG Chatbot

An agentic Retrieval-Augmented Generation (RAG) system built with [LangGraph](https://github.com/langchain-ai/langgraph), **Google Gemini** as the LLM, and **Neo4j AuraDB** as the vector store. The system dynamically routes questions between a local knowledge base and web search, grades retrieved documents for relevance, and validates generated answers for hallucinations — retrying automatically up to a configurable limit.

---

## How it works

1. **Route** — Decides whether the question is best answered from the local Neo4j vector store or a live web search.
2. **Retrieve / Search** — Fetches relevant documents from Neo4j or Tavily web search.
3. **Grade documents** — Filters out irrelevant documents; triggers web search as a fallback.
4. **Generate** — Produces an answer with Gemini.
5. **Grade generation** — Checks for hallucinations and answer quality. Retries up to `MAX_RETRIES` times before exiting gracefully.

---

## Architecture

```
User Question
      │
      ▼
 Route Question
  ┌───┴────┐
  │        │
Retrieve  Web Search ◄─────────────────────┐
  │        │                               │
  ▼        │                               │
Grade    ──┘                               │
Documents                                  │
  │                                        │
  ├── not relevant ──► Web Search          │
  │                                        │
  └── relevant ──► increment_retry         │
                         │                 │
                         ▼                 │
                      Generate             │
                         │                 │
                         ▼                 │
               Grade Generation            │
                 ┌────┬──────┐             │
              useful  │  not supported     │
                 │  not  (hallucination) ──┘
                 ▼ useful
                END   │
                      ▼
                  Web Search → increment_retry → Generate ...
                                                     │
                                              (max retries)
                                                     ▼
                                                    END
```

The system is structured as three layers:

```
frontend/app.py           Streamlit UI — calls backend /ask or /ask/stream
backend/main.py           FastAPI — exposes /health, /ask, /ask/stream
backend/src/workflow/     LangGraph state machine (the core RAG logic)
backend/data/ingestion.py Populates Neo4j AuraDB from URLs on first run
```

**Stack:**
- **LLM:** `gemini-2.0-flash` via Google Gemini API
- **Embeddings:** `all-MiniLM-L6-v2` via HuggingFace (runs locally, no API quota)
- **Vector store:** Neo4j AuraDB (cloud-hosted graph + vector DB)
- **Web search:** Tavily Search API
- **Workflow:** LangGraph state machine
- **Backend:** FastAPI
- **Frontend:** Streamlit

---

## Setup

### Prerequisites

- Python 3.10+ (for local runs) or Docker
- A [Google AI Studio](https://aistudio.google.com/) API key (free tier available)
- A [Tavily](https://tavily.com/) API key (free tier available)
- A [Neo4j AuraDB Free](https://console.neo4j.io/) instance

> **AuraDB Free note:** Free instances pause after inactivity. Resume yours at https://console.neo4j.io before starting the app, or the backend will retry the connection up to 10 times (150 seconds total) before failing.

### 1. Clone the repository

```bash
git clone https://github.com/your-username/adaptive-rag-chatbot-neo4j.git
cd adaptive-rag-chatbot-neo4j
```

### 2. Configure environment variables

```bash
cp .env.example .env
```

Fill in `.env`:

```env
GOOGLE_API_KEY=your_google_api_key_here
TAVILY_API_KEY=your_tavily_api_key_here
NEO4J_URI=neo4j+s://xxxxxxxx.databases.neo4j.io
NEO4J_USERNAME=neo4j
NEO4J_PASSWORD=your_neo4j_password_here
```

### 3. Run

**With Docker (recommended):**

```bash
docker-compose up --build
```

- Frontend: http://localhost:8501
- Backend: http://localhost:8000

**Locally (two terminals):**

```bash
# Terminal 1 — backend
cd backend && uvicorn main:api --reload

# Terminal 2 — frontend
cd frontend && streamlit run app.py
```

On first startup, the backend fetches and ingests documents from the configured URLs into Neo4j. This takes ~1–2 minutes. Subsequent startups reconnect to the existing index instantly.

---

## Usage

### Web UI

Open http://localhost:8501, type a question, and the chatbot will answer. Each response shows the sources used and the number of generation retries.

### CLI

```bash
cd backend && python -m src.cli.main
```

### API

**POST /ask**

```bash
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "What is prompt engineering?"}'
```

Response:

```json
{
  "question": "What is prompt engineering?",
  "answer": "Prompt engineering is ...",
  "sources": ["https://lilianweng.github.io/posts/2023-03-15-prompt-engineering/"],
  "retries": 1
}
```

**POST /ask/stream** — Server-sent events, one generation chunk at a time.

**GET /health** — Returns `{"status": "ok"}` when the backend is ready.

---

## Configuration

| Variable | Location | Description |
|---|---|---|
| `GOOGLE_API_KEY` | `.env` | Google Gemini API key |
| `TAVILY_API_KEY` | `.env` | Tavily web search API key |
| `NEO4J_URI` | `.env` | AuraDB connection URI (`neo4j+s://...`) |
| `NEO4J_USERNAME` | `.env` | AuraDB username (usually `neo4j`) |
| `NEO4J_PASSWORD` | `.env` | AuraDB password |
| `MAX_RETRIES` | `backend/src/workflow/graph.py` | Max generate→grade loop iterations (default: `3`) |
| `API_URL` | frontend env / Docker | Backend URL seen by the frontend (default: `http://localhost:8000`) |

**Changing the knowledge base:** update the `urls` list in `backend/data/ingestion.py` **and** the topics listed in the router system prompt in `backend/src/workflow/chains/router.py` — the router prompt hardcodes which subjects belong in the vector store.

---

## Troubleshooting

**Backend fails to start with a Neo4j connection error**
Resume your AuraDB instance at https://console.neo4j.io. Free instances pause after inactivity. The backend will retry for ~150 seconds before giving up.

**Hallucination grader always returns `False`**
The `documents` field passed to `hallucination_grader` must be a plain concatenated string, not a list of `Document` objects. See `graph.py:44-49` for the correct pattern:
```python
docs_text = "\n\n".join(
    d.page_content if hasattr(d, "page_content") else str(d)
    for d in documents
)
```

**Generation loops unexpectedly**
Always pass `retry_count: 0` when invoking the graph. If you pass a non-zero value, the retry limit will be reached sooner than expected.

**Frontend shows "Cannot connect to the API"**
The frontend uses the `API_URL` environment variable (default: `http://localhost:8000`). In Docker, this is automatically set to `http://backend:8000` via `docker-compose.yml`.

---

## Contributing

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/your-feature-name`
3. Commit your changes: `git commit -m "feat: your change"`
4. Push and open a Pull Request

Run linting before submitting:

```bash
ruff check .
black .
isort .
```
