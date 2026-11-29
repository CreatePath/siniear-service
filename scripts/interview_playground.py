"""Local-only, stateless interview UI. Never mount this app in the production API."""

import hashlib
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import Field, StringConstraints, model_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.core.config import get_settings
from app.core.errors import DomainError
from app.core.schemas import Input
from app.integrations import interview_model
from app.modules.interviews.schemas import Question

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


class Turn(Input):
    question: Question
    answer: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
        | None
    )

    @model_validator(mode="after")
    def known_topic(self):
        if self.question.key.partition(".")[0] not in interview_model.TOPICS:
            raise ValueError("Unknown topic")
        return self


class Conversation(Input):
    turns: list[Turn] = Field(max_length=interview_model.MAX_QUESTIONS)


@app.middleware("http")
async def no_cache(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get("/")
def index():
    return FileResponse(Path(__file__).with_suffix(".html"))


@app.get("/config")
def config():
    settings = get_settings()
    prompts = interview_model.CONVERSATION_SYSTEM_PROMPT + interview_model.SUMMARY_SYSTEM_PROMPT
    return {
        "model": settings.gemini_interview_model,
        "provider": settings.interview_provider,
        "prompt_version": hashlib.sha256(prompts.encode()).hexdigest()[:8],
    }


@app.get("/api/health/ready")
def health():
    return {"ready": True}


@app.post("/step")
def step(data: Conversation, x_interview_playground: Annotated[str, Header()]):
    if x_interview_playground != "1":
        raise HTTPException(403)
    turns = [turn.model_dump() for turn in data.turns]
    try:
        question = interview_model.next_question(turns)
        draft = interview_model.summarize(turns) if question is None else None
        return {"next_question": question, "draft": draft}
    except DomainError:
        return JSONResponse(
            status_code=503,
            content={"detail": "Gemini 응답을 받지 못했습니다. 같은 답변으로 다시 시도해 주세요."},
        )
