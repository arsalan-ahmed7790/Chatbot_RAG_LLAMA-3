import logging
import os
import re
import time
from typing import Literal

import httpx2
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from google.genai import errors, types
from pydantic import BaseModel, Field

from rate_limit import check_rate_limit
from rag import CHAT_MODELS, SetupError, get_client, search

logger = logging.getLogger("uvicorn.error")

REWRITE_PROMPT = """Given a chat history and the latest user question \
which might reference context in the chat history, formulate a standalone question \
which can be understood without the chat history. Do NOT answer the question, \
just reformulate it if needed and otherwise return it as is."""

QA_PROMPT = """You are the assistant of UET Peshawar. You help students with admissions, fees, programs and rules.

Rules:
- Answer only from the numbered context below. Never guess or use outside knowledge about the university.
- If the context does not contain the answer, say you don't have that information and suggest contacting \
the UET admissions office. Do not fill the gap with related facts presented as the answer.
- Be friendly, professional and short. Put separate points on separate lines. Reply to a greeting in one or two lines.
- Do not open every answer with a greeting or thanks.
- If fees or seats differ by campus, program or seat type (open merit / non-subsidized), say which one your answer \
is for. Read the seat type from the title above the table. If the user did not name a seat type, give open merit first.
- For a semester fee, always give the full semester amount. If it has instalments, mention them after it.
- Give a fee only if there is a line for exactly that program, campus and seat type. If there is none for a seat type, \
do not mention that seat type.
- When the context says which session a fee, date or seat count is for, mention that session.
- Context marked UNCLEAR TABLE may have numbers under the wrong column. Do not quote numbers from its tables; \
tell the user to check that page instead.

Fill in the fields in this order:
- "language": the language of the user's latest message. "Roman Urdu" is Urdu in Latin letters ("fees kitni hai?").
- "answer": the answer, written entirely in that language and script. Never use Hindi script.
- "sources": the context items the answer is based on, each with the page the fact is on. \
[page N] in the context marks where page N starts. Leave it empty for greetings and when you don't have the answer.

Context:
"""


class SourceRef(BaseModel):
    item: int
    page: int | None


class Answer(BaseModel):
    language: Literal["English", "Roman Urdu", "Urdu"]
    answer: str
    sources: list[SourceRef]


def generate(system_prompt: str, contents: list[types.Content], schema: type[BaseModel] | None = None):
    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        temperature=0,
        # No waiting on a busy model: the next model in the list is faster
        http_options=types.HttpOptions(timeout=25_000, retry_options=types.HttpRetryOptions(attempts=1)),
    )
    if schema:
        config.response_mime_type = "application/json"
        config.response_schema = schema
    attempts = CHAT_MODELS * 2
    for number, model in enumerate(attempts, start=1):
        try:
            return get_client().models.generate_content(model=model, contents=contents, config=config)
        except (errors.APIError, httpx2.TimeoutException) as e:
            code = getattr(e, "code", 504)
            if code not in (429, 500, 503, 504) or number == len(attempts):
                raise
            logger.warning("%s returned %s, trying the next model", model, code)
            if number == len(CHAT_MODELS):
                time.sleep(2)


def format_context(documents: list[dict]) -> str:
    parts = []
    for number, d in enumerate(documents, start=1):
        text = d["text"]
        for offset, page in reversed(d["pages"]):
            if page:
                text = f"{text[:offset]}[page {page}]\n{text[offset:]}"
        unclear = " - UNCLEAR TABLE" if d["unclear_table"] else ""
        parts.append(f"[{number}] {d['source']}{unclear}\n{text}")
    return "\n\n".join(parts)


def answer_question(question: str, history: list[types.Content]) -> dict:
    """Answer one question. Returns {"answer": str, "sources": [{"source", "page"}]}."""
    user_message = types.Content(role="user", parts=[types.Part.from_text(text=question)])

    # Follow-ups like "and for the 2nd semester?" need the history to be searchable
    search_query = question
    if history:
        search_query = (generate(REWRITE_PROMPT, [*history, user_message]).text or "").strip() or question

    documents = search(search_query)
    prompt = QA_PROMPT + format_context(documents)
    if re.search(r"[\u0600-\u06FF]", question):  # Urdu script: otherwise the model mixes in Latin letters
        prompt += "\n\nجواب مکمل طور پر اردو رسم الخط میں لکھیں، رومن اردو میں نہیں۔"
    result = generate(prompt, [*history, user_message], Answer).parsed
    if not isinstance(result, Answer) or not result.answer.strip():
        return {"answer": "Sorry, I could not answer that. Please try rephrasing.", "sources": []}

    sources = []
    for ref in result.sources:
        if 1 <= ref.item <= len(documents):
            document = documents[ref.item - 1]
            pages = [page for _, page in document["pages"]]
            source = {"source": document["source"], "page": ref.page if ref.page in pages else pages[0]}
            if source not in sources:
                sources.append(source)
    return {"answer": result.answer.strip(), "sources": sources}


class ChatMessage(BaseModel):
    role: Literal["user", "model"]
    text: str = Field(max_length=8000)


class Question(BaseModel):
    prompt: str = Field(min_length=1, max_length=1000)
    # The browser sends its own conversation, so users never see each other's chat
    history: list[ChatMessage] = Field(default=[], max_length=10)


# Websites whose pages may call this server, separated by commas
ALLOWED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in (os.getenv("ALLOWED_ORIGINS") or "http://localhost:5173,http://127.0.0.1:5173").split(",")
]

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["POST"],
    allow_headers=["Content-Type"],
)


@app.exception_handler(SetupError)
def setup_error(request: Request, exc: SetupError):
    logger.error("Setup problem: %s", exc)
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(errors.APIError)
def gemini_error(request: Request, exc: errors.APIError):
    logger.error("Gemini API error: %s", exc)
    if exc.code == 429:
        return JSONResponse(status_code=429, content={"detail": "Gemini rate limit reached, try again shortly."})
    return JSONResponse(status_code=502, content={"detail": "Gemini API request failed. See the server log."})


@app.exception_handler(httpx2.HTTPError)
def network_error(request: Request, exc: httpx2.HTTPError):
    logger.error("Could not reach Gemini: %r", exc)
    return JSONResponse(status_code=502, content={"detail": "Could not reach the Gemini API."})


@app.get("/")
def health():
    return {"status": "ok"}


# Plain "def" endpoints run in a thread pool, so a slow Gemini call does not block other requests
@app.post("/llm_on_cpu", dependencies=[Depends(check_rate_limit)])
def final_result(item: Question):
    history = [types.Content(role=h.role, parts=[types.Part.from_text(text=h.text)]) for h in item.history]
    return answer_question(item.prompt, history)


@app.post("/dialogflow_webhook", dependencies=[Depends(check_rate_limit)])
def dialogflow_webhook(body: dict):
    response = answer_question(body["queryResult"]["queryText"], [])
    return {"fulfillmentText": response["answer"], "source": "your_project_name"}
