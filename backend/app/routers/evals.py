from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import require_write_access
from ..db import get_db
from ..repository import get_eval_run, list_eval_runs, process_eval_run, queue_eval_run
from ..schemas import EvalCreate

router = APIRouter(prefix="/evals", tags=["evals"])


@router.post("", status_code=202)
async def create_eval(
    payload: EvalCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _: None = Depends(require_write_access),
):
    try:
        run = queue_eval_run(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    background_tasks.add_task(process_eval_run, run.id)
    return run


@router.get("")
async def list_evals(db: Session = Depends(get_db)):
    return list_eval_runs(db)


@router.get("/{eval_id}")
async def get_eval(eval_id: UUID, db: Session = Depends(get_db)):
    run = get_eval_run(db, eval_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Eval run not found")
    return run
