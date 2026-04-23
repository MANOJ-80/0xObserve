from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TraceCreate(BaseModel):
    trace_id: UUID = Field(default_factory=uuid4)
    session_id: str | None = None
    model: str
    prompt: str
    response: str | None = None
    latency_ms: int | None = None
    token_in: int | None = None
    token_out: int | None = None
    cost_usd: float = 0.0
    tags: list[str] = Field(default_factory=list)
    error: str | None = None
    timestamp: datetime = Field(default_factory=utc_now)


class TraceRecord(TraceCreate):
    model_config = ConfigDict(from_attributes=True)

    created_at: datetime = Field(default_factory=utc_now)


class TraceDetail(TraceRecord):
    eval_results: list["EvalResult"] = Field(default_factory=list)


class IngestRequest(BaseModel):
    traces: list[TraceCreate]


class EvalCreate(BaseModel):
    name: str
    criteria: str
    trace_ids: list[UUID]
    judge_model: str = "gemma4"


class EvalResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    trace_id: UUID
    score: float
    reasoning: str


class EvalRun(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(default_factory=uuid4)
    name: str
    criteria: str
    trace_ids: list[UUID]
    judge_model: str
    status: str = "pending"
    avg_score: float | None = None
    error_message: str | None = None
    results: list[EvalResult] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime | None = None
    completed_at: datetime | None = None


class EvalRunSummary(BaseModel):
    id: UUID
    name: str
    judge_model: str
    status: str
    avg_score: float | None = None
    error_message: str | None = None
    trace_count: int
    result_count: int
    created_at: datetime
    completed_at: datetime | None = None


class TraceFilters(BaseModel):
    model: str | None = None
    session_id: str | None = None
    has_error: bool | None = None
    has_eval: bool | None = None
    tag: str | None = None
    q: str | None = None


class TraceListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[TraceRecord]


class CostBucket(BaseModel):
    model: str
    total_cost_usd: float
    calls: int


class LatencyStats(BaseModel):
    model: str
    p50: float
    p90: float
    p95: float


class VolumeBucket(BaseModel):
    model: str
    calls: int


class OverviewStats(BaseModel):
    total_calls: int
    total_cost_usd: float
    avg_latency_ms: float
    active_models: list[str]


class StreamEvent(BaseModel):
    type: str
    payload: dict[str, Any]


class HealthResponse(BaseModel):
    status: str
    services: dict[str, str]


class PlaygroundChatRequest(BaseModel):
    model: str = "gemma2:2b"
    prompt: str
    system_prompt: str | None = None
    temperature: float = 0.2
    max_tokens: int | None = None
    session_id: str | None = None
    tags: list[str] = Field(default_factory=lambda: ["playground"])


class PlaygroundChatResponse(BaseModel):
    trace_id: UUID
    model: str
    session_id: str | None = None
    response: str
    latency_ms: int
    token_in: int | None = None
    token_out: int | None = None
