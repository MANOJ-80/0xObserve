from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from statistics import mean
from uuid import UUID

from sqlalchemy import Select, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.orm import Session, selectinload

from .db import SessionLocal
from .judge import judge_trace
from .models import EvalResultModel, EvalRunModel, TraceModel
from .redis_client import publish_event
from .schemas import (
    CostBucket,
    EvalCreate,
    EvalResult,
    EvalRun,
    EvalRunSummary,
    LatencyStats,
    OverviewStats,
    StreamEvent,
    TraceCreate,
    TraceDetail,
    TraceFilters,
    TraceListResponse,
    TraceRecord,
    VolumeBucket,
)


def percentile(values: list[int], value: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, round((len(ordered) - 1) * value))
    return float(ordered[index])


def serialize_trace(trace: TraceModel) -> TraceRecord:
    return TraceRecord.model_validate(trace)


def serialize_trace_detail(trace: TraceModel) -> TraceDetail:
    payload = serialize_trace(trace).model_dump()
    payload["eval_results"] = [EvalResult.model_validate(result) for result in trace.eval_results]
    return TraceDetail.model_validate(payload)


def serialize_eval_result(result: EvalResultModel) -> EvalResult:
    return EvalResult.model_validate(result)


def serialize_eval_run(run: EvalRunModel) -> EvalRun:
    return EvalRun.model_validate(
        {
            "id": run.id,
            "name": run.name,
            "criteria": run.criteria,
            "trace_ids": [UUID(value) for value in run.trace_ids],
            "judge_model": run.judge_model,
            "status": run.status,
            "avg_score": run.avg_score,
            "error_message": run.error_message,
            "created_at": run.created_at,
            "updated_at": run.updated_at,
            "completed_at": run.completed_at,
            "results": [serialize_eval_result(result) for result in run.results],
        }
    )


def serialize_eval_summary(run: EvalRunModel) -> EvalRunSummary:
    return EvalRunSummary(
        id=run.id,
        name=run.name,
        judge_model=run.judge_model,
        status=run.status,
        avg_score=run.avg_score,
        error_message=run.error_message,
        trace_count=len(run.trace_ids),
        result_count=len(run.results),
        created_at=run.created_at,
        completed_at=run.completed_at,
    )


def _base_trace_query(filters: TraceFilters) -> Select[tuple[TraceModel]]:
    query = select(TraceModel)
    if filters.model:
        query = query.where(TraceModel.model == filters.model)
    if filters.session_id:
        query = query.where(TraceModel.session_id == filters.session_id)
    if filters.has_error is True:
        query = query.where(TraceModel.error.is_not(None))
    if filters.has_error is False:
        query = query.where(TraceModel.error.is_(None))
    if filters.tag:
        query = query.where(TraceModel.tags.contains([filters.tag]))
    if filters.q:
        search = f"%{filters.q.strip()}%"
        query = query.where(
            or_(
                TraceModel.prompt.ilike(search),
                TraceModel.response.ilike(search),
                TraceModel.session_id.ilike(search),
            )
        )
    if filters.has_eval is not None:
        has_eval = exists(select(EvalResultModel.id).where(EvalResultModel.trace_id == TraceModel.trace_id))
        query = query.where(has_eval if filters.has_eval else ~has_eval)
    return query


def _persist_traces(db: Session, values: list[dict]) -> None:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        insert_stmt = postgres_insert(TraceModel).values(values)
        update_columns = {
            column.name: getattr(insert_stmt.excluded, column.name)
            for column in TraceModel.__table__.columns
            if column.name not in {"trace_id", "created_at"}
        }
        db.execute(insert_stmt.on_conflict_do_update(index_elements=[TraceModel.trace_id], set_=update_columns))
        db.commit()
        return

    for value in values:
        db.merge(TraceModel(**value))
    db.commit()


async def ingest_traces(db: Session, traces: list[TraceCreate]) -> list[TraceRecord]:
    if not traces:
        return []

    values = [trace.model_dump() for trace in traces]
    _persist_traces(db, values)

    trace_ids = [trace.trace_id for trace in traces]
    rows = db.scalars(select(TraceModel).where(TraceModel.trace_id.in_(trace_ids))).all()
    by_id = {row.trace_id: row for row in rows}
    ordered = [by_id[trace_id] for trace_id in trace_ids if trace_id in by_id]

    for record in ordered:
        await publish_event(
            StreamEvent(
                type="trace.created",
                payload={
                    "trace_id": str(record.trace_id),
                    "model": record.model,
                    "latency_ms": record.latency_ms,
                    "session_id": record.session_id,
                },
            )
        )
    return [serialize_trace(record) for record in ordered]


def query_traces(db: Session, filters: TraceFilters, *, limit: int, offset: int) -> TraceListResponse:
    base_query = _base_trace_query(filters)
    total = db.scalar(select(func.count()).select_from(base_query.subquery())) or 0
    rows = db.scalars(base_query.order_by(TraceModel.created_at.desc()).offset(offset).limit(limit)).all()
    return TraceListResponse(total=total, limit=limit, offset=offset, items=[serialize_trace(row) for row in rows])


def get_trace(db: Session, trace_id: UUID) -> TraceDetail | None:
    trace = db.scalar(
        select(TraceModel)
        .options(selectinload(TraceModel.eval_results))
        .where(TraceModel.trace_id == trace_id)
    )
    if trace is None:
        return None
    return serialize_trace_detail(trace)


def get_overview_stats(db: Session) -> OverviewStats:
    traces = db.scalars(select(TraceModel)).all()
    latencies = [trace.latency_ms for trace in traces if trace.latency_ms is not None]
    return OverviewStats(
        total_calls=len(traces),
        total_cost_usd=round(sum(trace.cost_usd for trace in traces), 6),
        avg_latency_ms=round(mean(latencies), 2) if latencies else 0.0,
        active_models=sorted({trace.model for trace in traces}),
    )


def get_cost_stats(db: Session) -> list[CostBucket]:
    rows = db.execute(
        select(TraceModel.model, func.count(TraceModel.trace_id), func.coalesce(func.sum(TraceModel.cost_usd), 0.0))
        .group_by(TraceModel.model)
        .order_by(TraceModel.model.asc())
    ).all()
    return [
        CostBucket(model=model, calls=call_count, total_cost_usd=round(float(total_cost), 6))
        for model, call_count, total_cost in rows
    ]


def get_latency_stats(db: Session) -> list[LatencyStats]:
    buckets: dict[str, list[int]] = defaultdict(list)
    rows = db.scalars(select(TraceModel).where(TraceModel.latency_ms.is_not(None))).all()
    for trace in rows:
        if trace.latency_ms is not None:
            buckets[trace.model].append(trace.latency_ms)
    return [
        LatencyStats(model=model, p50=percentile(values, 0.5), p90=percentile(values, 0.9), p95=percentile(values, 0.95))
        for model, values in sorted(buckets.items())
    ]


def get_volume_stats(db: Session) -> list[VolumeBucket]:
    rows = db.execute(
        select(TraceModel.model, func.count(TraceModel.trace_id)).group_by(TraceModel.model).order_by(TraceModel.model.asc())
    ).all()
    return [VolumeBucket(model=model, calls=call_count) for model, call_count in rows]


def queue_eval_run(db: Session, payload: EvalCreate) -> EvalRunSummary:
    trace_ids = [str(trace_id) for trace_id in dict.fromkeys(payload.trace_ids)]
    existing_count = db.scalar(select(func.count()).select_from(TraceModel).where(TraceModel.trace_id.in_(payload.trace_ids))) or 0
    if existing_count == 0:
        raise ValueError("No matching traces were found for this eval run.")

    run = EvalRunModel(
        name=payload.name,
        criteria=payload.criteria,
        trace_ids=trace_ids,
        judge_model=payload.judge_model,
        status="pending",
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return serialize_eval_summary(run)


async def process_eval_run(run_id: UUID) -> None:
    with SessionLocal() as db:
        run = db.scalar(
            select(EvalRunModel)
            .options(selectinload(EvalRunModel.results))
            .where(EvalRunModel.id == run_id)
        )
        if run is None:
            return

        run.status = "running"
        run.error_message = None
        db.commit()

        try:
            traces = db.scalars(select(TraceModel).where(TraceModel.trace_id.in_([UUID(value) for value in run.trace_ids]))).all()
            if not traces:
                raise ValueError("No traces available to evaluate.")

            for trace in traces:
                score, reasoning = await judge_trace(
                    criteria=run.criteria,
                    prompt=trace.prompt,
                    response=trace.response,
                    judge_model=run.judge_model,
                )
                db.merge(
                    EvalResultModel(
                        eval_run_id=run.id,
                        trace_id=trace.trace_id,
                        score=score,
                        reasoning=reasoning,
                    )
                )

            db.flush()
            refreshed = db.scalars(select(EvalResultModel).where(EvalResultModel.eval_run_id == run.id)).all()
            run.status = "complete"
            run.avg_score = round(mean([item.score for item in refreshed]), 3) if refreshed else 0.0
            run.completed_at = datetime.now(timezone.utc)
            db.commit()

            await publish_event(
                StreamEvent(
                    type="eval.completed",
                    payload={
                        "eval_id": str(run.id),
                        "name": run.name,
                        "avg_score": run.avg_score,
                        "status": run.status,
                    },
                )
            )
        except Exception as exc:
            run.status = "failed"
            run.error_message = str(exc)
            db.commit()
            await publish_event(
                StreamEvent(
                    type="eval.failed",
                    payload={"eval_id": str(run.id), "name": run.name, "status": run.status, "error": run.error_message},
                )
            )


def list_eval_runs(db: Session) -> list[EvalRunSummary]:
    runs = db.scalars(
        select(EvalRunModel)
        .options(selectinload(EvalRunModel.results))
        .order_by(EvalRunModel.created_at.desc())
    ).all()
    return [serialize_eval_summary(run) for run in runs]


def get_eval_run(db: Session, run_id: UUID) -> EvalRun | None:
    run = db.scalar(
        select(EvalRunModel)
        .options(selectinload(EvalRunModel.results))
        .where(EvalRunModel.id == run_id)
    )
    if run is None:
        return None
    return serialize_eval_run(run)
