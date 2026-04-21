from __future__ import annotations

import atexit
import json
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import wraps
from threading import Lock
from typing import Any, Callable
from urllib import error, request
from uuid import uuid4


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class SDKConfig:
    endpoint: str = "http://localhost:8000"
    flush_interval: float = 2.0
    batch_size: int = 50
    async_mode: bool = True
    redact_prompts: bool = False
    api_key: str | None = None
    request_timeout_seconds: float = 5.0
    max_retries: int = 3
    retry_backoff_seconds: float = 0.5
    max_queue_size: int = 1000


@dataclass
class TracePayload:
    model: str
    prompt: str
    response: str | None = None
    latency_ms: int | None = None
    token_in: int | None = None
    token_out: int | None = None
    cost_usd: float = 0.0
    session_id: str | None = None
    tags: list[str] = field(default_factory=list)
    error: str | None = None
    trace_id: str = field(default_factory=lambda: str(uuid4()))
    timestamp: str = field(default_factory=utc_now_iso)

    def as_dict(self, redact_prompts: bool) -> dict[str, Any]:
        payload = {
            "trace_id": self.trace_id,
            "session_id": self.session_id,
            "model": self.model,
            "prompt": "[REDACTED]" if redact_prompts else self.prompt,
            "response": self.response,
            "latency_ms": self.latency_ms,
            "token_in": self.token_in,
            "token_out": self.token_out,
            "cost_usd": self.cost_usd,
            "tags": self.tags,
            "error": self.error,
            "timestamp": self.timestamp,
        }
        return payload


class TraceClient:
    def __init__(self) -> None:
        self.config = SDKConfig()
        self._queue: list[TracePayload] = []
        self._lock = Lock()
        self._executor = ThreadPoolExecutor(max_workers=1)
        self._flush_scheduled = False
        atexit.register(self.flush)

    def configure(self, **kwargs: Any) -> None:
        self.config = SDKConfig(**{**self.config.__dict__, **kwargs})

    def enqueue(self, payload: TracePayload) -> None:
        with self._lock:
            if len(self._queue) >= self.config.max_queue_size:
                self._queue = self._queue[-(self.config.max_queue_size - 1) :]
            self._queue.append(payload)
            should_flush = len(self._queue) >= self.config.batch_size or not self.config.async_mode
            should_schedule = self.config.async_mode and not should_flush and not self._flush_scheduled
            if should_schedule:
                self._flush_scheduled = True
        if should_flush:
            self.flush()
        elif should_schedule:
            self._executor.submit(self._flush_if_due)

    def _flush_if_due(self) -> None:
        try:
            time.sleep(self.config.flush_interval)
            self.flush()
        finally:
            with self._lock:
                self._flush_scheduled = False

    def flush(self) -> None:
        with self._lock:
            if not self._queue:
                return
            batch = self._queue[: self.config.batch_size]
            self._queue = self._queue[self.config.batch_size :]
        self._send(batch)
        if self._queue:
            self.flush()

    def _send(self, batch: list[TracePayload]) -> None:
        body = json.dumps(
            {"traces": [payload.as_dict(self.config.redact_prompts) for payload in batch]}
        ).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["X-API-Key"] = self.config.api_key
        req = request.Request(
            url=f"{self.config.endpoint.rstrip('/')}/traces",
            data=body,
            headers=headers,
            method="POST",
        )
        for attempt in range(self.config.max_retries + 1):
            try:
                with request.urlopen(req, timeout=self.config.request_timeout_seconds):
                    return
            except error.URLError:
                if attempt == self.config.max_retries:
                    with self._lock:
                        self._queue = batch + self._queue
                    return
                time.sleep(self.config.retry_backoff_seconds * (attempt + 1))


client = TraceClient()


def configure(**kwargs: Any) -> None:
    client.configure(**kwargs)


def flush() -> None:
    client.flush()


def trace(**kwargs: Any) -> str:
    payload = TracePayload(**kwargs)
    client.enqueue(payload)
    return payload.trace_id


class Tracer(AbstractContextManager["Tracer"]):
    def __init__(
        self,
        *,
        model: str,
        prompt: str = "",
        session_id: str | None = None,
        tags: list[str] | None = None,
    ) -> None:
        self.model = model
        self.prompt = prompt
        self.session_id = session_id
        self.tags = tags or []
        self.response: str | None = None
        self.error: str | None = None
        self._started_at = 0.0

    def __enter__(self) -> "Tracer":
        self._started_at = time.perf_counter()
        return self

    def set_output(self, response: Any) -> Any:
        self.response = stringify_response(response)
        return response

    def __exit__(self, exc_type, exc_value, traceback) -> bool | None:
        latency_ms = int((time.perf_counter() - self._started_at) * 1000)
        if exc_value is not None:
            self.error = str(exc_value)
        trace(
            model=self.model,
            prompt=self.prompt,
            response=self.response,
            latency_ms=latency_ms,
            session_id=self.session_id,
            tags=self.tags,
            error=self.error,
        )
        return None


def stringify_response(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if "message" in value and isinstance(value["message"], dict):
            return str(value["message"].get("content", value))
        return json.dumps(value, default=str)
    return str(value)


def track(*, model: str, session_id: str | None = None, tags: list[str] | None = None) -> Callable:
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            prompt = kwargs.get("prompt")
            if prompt is None and args:
                prompt = args[0]
            with Tracer(model=model, prompt=str(prompt or ""), session_id=session_id, tags=tags) as tracer:
                result = func(*args, **kwargs)
                tracer.set_output(result)
                return result

        return wrapper

    return decorator
