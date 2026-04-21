from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..config import settings
from ..auth import require_write_access
from ..db import get_db
from ..repository import get_trace, ingest_traces, query_traces
from ..schemas import IngestRequest, TraceFilters

router = APIRouter(prefix="", tags=["traces"])


@router.post("/traces", status_code=202)
async def create_traces(
    payload: IngestRequest,
    db: Session = Depends(get_db),
    _: None = Depends(require_write_access),
) -> dict[str, int]:
    records = await ingest_traces(db, payload.traces)
    return {"accepted": len(records)}


@router.get("/traces")
async def list_traces(
    model: str | None = Query(default=None),
    session_id: str | None = Query(default=None),
    has_error: bool | None = Query(default=None),
    has_eval: bool | None = Query(default=None),
    tag: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=settings.default_trace_limit, ge=1, le=settings.max_trace_limit),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    filters = TraceFilters(model=model, session_id=session_id, has_error=has_error, has_eval=has_eval, tag=tag, q=q)
    return query_traces(db, filters, limit=limit, offset=offset)


@router.get("/traces/{trace_id}")
async def get_trace_by_id(trace_id: UUID, db: Session = Depends(get_db)):
    trace = get_trace(db, trace_id)
    if trace is None:
        raise HTTPException(status_code=404, detail="Trace not found")
    return trace
