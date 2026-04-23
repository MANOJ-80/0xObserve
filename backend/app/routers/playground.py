import asyncio
import json
import time
from urllib import error, request

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import require_write_access
from ..config import settings
from ..db import get_db
from ..repository import ingest_traces
from ..schemas import PlaygroundChatRequest, PlaygroundChatResponse, TraceCreate

router = APIRouter(prefix="/playground", tags=["playground"])


def _parse_content(payload: dict) -> str:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError("Model response was missing choices")
    first_choice = choices[0]
    if not isinstance(first_choice, dict):
        raise ValueError("Model response had invalid choice payload")
    message = first_choice.get("message")
    if not isinstance(message, dict):
        raise ValueError("Model response was missing message content")
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        text_parts = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                text_parts.append(item["text"])
        if text_parts:
            return "\n".join(text_parts)
    return str(content or "")


def call_chat_completion(
    payload: PlaygroundChatRequest,
) -> tuple[str, int | None, int | None]:
    messages = []
    if payload.system_prompt:
        messages.append({"role": "system", "content": payload.system_prompt})
    messages.append({"role": "user", "content": payload.prompt})

    body = {
        "model": payload.model,
        "messages": messages,
        "temperature": payload.temperature,
        "stream": False,
    }
    if payload.max_tokens is not None:
        body["max_tokens"] = payload.max_tokens

    req = request.Request(
        url=f"{settings.ollama_url.rstrip('/')}/v1/chat/completions",
        headers={"Content-Type": "application/json"},
        data=json.dumps(body).encode("utf-8"),
        method="POST",
    )
    with request.urlopen(req, timeout=settings.judge_timeout_seconds) as result:
        response_body = json.loads(result.read().decode("utf-8"))

    content = _parse_content(response_body)
    usage = response_body.get("usage") if isinstance(response_body, dict) else None
    token_in = usage.get("prompt_tokens") if isinstance(usage, dict) else None
    token_out = usage.get("completion_tokens") if isinstance(usage, dict) else None
    return content, token_in, token_out


@router.post("/chat", response_model=PlaygroundChatResponse)
async def playground_chat(
    payload: PlaygroundChatRequest,
    db: Session = Depends(get_db),
    _: None = Depends(require_write_access),
):
    started_at = time.perf_counter()
    try:
        response_text, token_in, token_out = await asyncio.to_thread(
            call_chat_completion, payload
        )
    except (
        error.URLError,
        error.HTTPError,
        TimeoutError,
        ValueError,
        KeyError,
        json.JSONDecodeError,
    ) as exc:
        raise HTTPException(
            status_code=502, detail=f"Playground model call failed: {exc}"
        ) from exc

    latency_ms = int((time.perf_counter() - started_at) * 1000)
    trace = TraceCreate(
        model=payload.model,
        prompt=payload.prompt,
        response=response_text,
        latency_ms=latency_ms,
        token_in=token_in,
        token_out=token_out,
        session_id=payload.session_id,
        tags=payload.tags,
    )
    await ingest_traces(db, [trace])
    return PlaygroundChatResponse(
        trace_id=trace.trace_id,
        model=payload.model,
        session_id=payload.session_id,
        response=response_text,
        latency_ms=latency_ms,
        token_in=token_in,
        token_out=token_out,
    )
