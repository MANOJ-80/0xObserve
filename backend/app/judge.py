from __future__ import annotations

import asyncio
import json
from urllib import error, request

from .config import settings


def fallback_score(response: str | None) -> tuple[float, str]:
    response_length = len(response or "")
    if response_length == 0:
        return 0.5, "Fallback scoring was used because the judge model returned no output."
    return (
        min(1.0, round(0.3 + response_length / 800.0, 3)),
        "Fallback scoring was used because the Ollama judge was unavailable or returned invalid JSON.",
    )


def extract_json(text: str) -> dict[str, object]:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        stripped = stripped.replace("json\n", "", 1).strip()
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("Judge response did not contain JSON")
    return json.loads(stripped[start : end + 1])


def call_ollama_judge(
    *,
    criteria: str,
    prompt: str,
    response: str | None,
    judge_model: str,
) -> tuple[float, str]:
    rubric = (
        "You are an expert evaluator for LLM outputs.\n\n"
        f"Eval Criteria: {criteria}\n\n"
        "Prompt sent to LLM:\n"
        f"{prompt}\n\n"
        "Response from LLM:\n"
        f"{response or ''}\n\n"
        'Score the response from 0.0 to 1.0 based on the criteria.\n'
        'Return ONLY valid JSON: {"score": 0.85, "reasoning": "..."}'
    )
    payload = {
        "model": judge_model,
        "messages": [{"role": "user", "content": rubric}],
        "temperature": 0,
        "stream": False,
    }
    req = request.Request(
        url=f"{settings.ollama_url.rstrip('/')}/v1/chat/completions",
        headers={"Content-Type": "application/json"},
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
    )
    with request.urlopen(req, timeout=settings.judge_timeout_seconds) as result:
        body = json.loads(result.read().decode("utf-8"))
    content = body["choices"][0]["message"]["content"]
    parsed = extract_json(content)
    score = max(0.0, min(1.0, float(parsed["score"])))
    reasoning = str(parsed.get("reasoning", "")).strip() or "Judge returned no reasoning."
    return round(score, 3), reasoning


async def judge_trace(
    *,
    criteria: str,
    prompt: str,
    response: str | None,
    judge_model: str,
) -> tuple[float, str]:
    try:
        return await asyncio.to_thread(
            call_ollama_judge,
            criteria=criteria,
            prompt=prompt,
            response=response,
            judge_model=judge_model,
        )
    except (error.URLError, error.HTTPError, TimeoutError, ValueError, KeyError, json.JSONDecodeError):
        return fallback_score(response)
