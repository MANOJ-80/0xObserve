from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..repository import get_cost_stats, get_latency_stats, get_overview_stats, get_volume_stats

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get("/overview")
async def overview(db: Session = Depends(get_db)):
    return get_overview_stats(db)


@router.get("/cost")
async def cost_stats(db: Session = Depends(get_db)):
    return get_cost_stats(db)


@router.get("/latency")
async def latency_stats(db: Session = Depends(get_db)):
    return get_latency_stats(db)


@router.get("/volume")
async def volume_stats(db: Session = Depends(get_db)):
    return get_volume_stats(db)
