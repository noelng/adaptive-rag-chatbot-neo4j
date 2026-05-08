from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from contextlib import asynccontextmanager
import uvicorn
import os

from src.workflow.graph import app as rag_app


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("RAG pipeline ready.")
    yield


api = FastAPI(
    title="Adaptive RAG API",
    description="Agentic RAG powered by LangGraph + Gemini + ChromaDB",
    version="1.0.0",
    lifespan=lifespan,
)

api.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # tighten this in production
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Schemas ────────────────────────────────────────────────────────────────────

class QuestionRequest(BaseModel):
    question: str

class AnswerResponse(BaseModel):
    question:   str
    answer:     str
    sources:    list[str]
    retries:    int


# ── Routes ────────────────────────────────────────────────────────────────────

@api.get("/health")
def health():
    return {"status": "ok"}


@api.post("/ask", response_model=AnswerResponse)
def ask(request: QuestionRequest):
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    try:
        result = rag_app.invoke({
            "question":    request.question,
            "retry_count": 0,
        })
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    # Extract source URLs from documents metadata where available
    sources = list({
        doc.metadata.get("source", "local knowledge base")
        for doc in result.get("documents", [])
        if hasattr(doc, "metadata")
    })

    return AnswerResponse(
        question=request.question,
        answer=result.get("generation", "No answer generated."),
        sources=sources,
        retries=result.get("retry_count", 0),
    )


@api.post("/ask/stream")
async def ask_stream(request: QuestionRequest):
    """Server-sent events stream — one token at a time."""
    from fastapi.responses import StreamingResponse
    import asyncio

    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    async def event_generator():
        try:
            for chunk in rag_app.stream({
                "question":    request.question,
                "retry_count": 0,
            }):
                for node, output in chunk.items():
                    if "generation" in output:
                        yield f"data: {output['generation']}\n\n"
                        await asyncio.sleep(0)
        except Exception as e:
            yield f"data: ERROR: {str(e)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


if __name__ == "__main__":
    uvicorn.run("main:api", host="0.0.0.0", port=8000, reload=True)
