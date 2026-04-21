from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from ..redis_client import stream_events

router = APIRouter(tags=["stream"])


@router.get("/stream")
async def stream_traces():
    return StreamingResponse(stream_events(), media_type="text/event-stream")
