import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .db import check_database, init_db, repair_schema
from .redis_client import check_redis, close_redis
from .schemas import HealthResponse
from .routers import evals, playground, stats, stream, traces


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    repair_schema()
    try:
        yield
    finally:
        await close_redis()


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(traces.router)
app.include_router(stats.router)
app.include_router(evals.router)
app.include_router(stream.router)
app.include_router(playground.router)


@app.get("/health", response_model=HealthResponse)
async def healthcheck() -> HealthResponse:
    services = {"database": "ok", "redis": "disabled"}
    try:
        check_database()
    except Exception:
        services["database"] = "error"
    if settings.redis_url:
        try:
            await asyncio.wait_for(check_redis(), timeout=2.0)
            services["redis"] = "ok"
        except Exception:
            services["redis"] = "error"
    status = (
        "ok"
        if services["database"] == "ok" and services["redis"] != "error"
        else "degraded"
    )
    return HealthResponse(status=status, services=services)
