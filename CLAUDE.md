# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

**Run with Docker (recommended):**
```bash
docker-compose up --build
```
Backend at `http://localhost:8000`, frontend at `http://localhost:8501`.

**Run locally:**
```bash
# Backend (from repo root)
cd backend && uvicorn main:api --reload

# Frontend (separate terminal)
cd frontend && streamlit run app.py

# CLI (from repo root, backend must be running or graph imported directly)
cd backend && python -m src.cli.main
```

**Lint / format:**
```bash
ruff check .
black .
isort .
```

**Environment:** Copy `.env.example` to `.env` and fill in `GOOGLE_API_KEY`, `TAVILY_API_KEY`, `NEO4J_URI`, `NEO4J_USERNAME`, and `NEO4J_PASSWORD`.

> AuraDB Free instances pause after inactivity — resume at https://console.neo4j.io before starting the app.

## Architecture

Three-layer system: Streamlit frontend → FastAPI backend → LangGraph workflow.

```
frontend/app.py          Streamlit UI — calls backend /ask or /ask/stream
backend/main.py          FastAPI — exposes /health, /ask, /ask/stream
backend/src/workflow/    LangGraph state machine (the core RAG logic)
backend/data/ingestion.py  Populates Neo4j AuraDB from URLs on first import
```

### LangGraph workflow (`backend/src/workflow/`)

The workflow is a stateful graph compiled in `graph.py` with `MAX_RETRIES = 3`. All nodes share `GraphState` (defined in `state.py`):

```python
GraphState = { question, generation, web_search, documents, retry_count }
```

**Always pass `retry_count: 0`** when invoking `app.invoke()` or `app.stream()`.

Node flow:

```
route_question → RETRIEVE → grade_documents ─┐
                                              ├─ (relevant) → increment_retry → generate → grade_generation
route_question → WEBSEARCH ──────────────────┘                                                  │
                    ▲                                                                             │
                    └─── not useful ─────────────────────────────────────────────────────────────┘
                    ▲
                    └─── not supported (hallucination) → increment_retry → generate ...
                                                                               │
                                                                         max_retries → END
```

`increment_retry` is a lightweight node inserted before every generation call — it is the only place `retry_count` is bumped.

### Chains (`backend/src/workflow/chains/`)

The four grader/router chains use structured output (Pydantic `binary_score: bool`) via `llm.with_structured_output(...)`. The generation chain is different — it uses `StrOutputParser` and returns a plain string.

| Chain | Output type | Purpose | Key input fields |
|---|---|---|---|
| `router.py` | `RouteQuery` (structured) | Routes to `"vectorstore"` or `"websearch"` | `question` |
| `retrieval_grader.py` | `binary_score: bool` | Is this document relevant? | `question`, `document` (plain text) |
| `hallucination_grader.py` | `binary_score: bool` | Is generation grounded in docs? | `documents` (plain text), `generation` |
| `answer_grader.py` | `binary_score: bool` | Does generation answer the question? | `question`, `generation` |
| `generation.py` | `str` | Generate the final answer | `context`, `question` |

**Critical:** `hallucination_grader` requires `documents` as concatenated plain text — never pass `Document` objects directly or `binary_score` will always be `False`. The fix is already applied in `graph.py:44-49`.

### LLM and embeddings (`backend/src/models/model.py`)

- **LLM:** `gemini-2.0-flash` via `ChatGoogleGenerativeAI` (temperature=0)
- **Embeddings:** `all-MiniLM-L6-v2` via `HuggingFaceEmbeddings` — runs locally, no API quota

Commented-out Ollama/Gemma3 code is left in place for local-model switching.

### Knowledge base (`backend/data/ingestion.py`)

On first import, documents are fetched from URLs, chunked (250 tokens, no overlap), embedded, and stored in **Neo4j AuraDB** under a vector index named `rag_index`. Subsequent startups call `from_existing_index` to reconnect without re-ingesting. Batched in groups of 20 with a 2-second delay to avoid rate limits.

Default URLs are three Lilian Weng blog posts covering agents, prompt engineering, and adversarial attacks.

**When changing the knowledge base:** update both the `urls` list in `backend/data/ingestion.py` and the router system prompt in `backend/src/workflow/chains/router.py` — the router prompt hardcodes the topics the vectorstore covers.
