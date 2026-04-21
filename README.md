# 0xObserve

0xObserve is a local-first LLM observability and evaluation platform for OpenAI-compatible model traffic.

It captures prompts, responses, latency, token usage, cost metadata, and eval outcomes, then surfaces them through a FastAPI backend, a React dashboard, and a lightweight Python SDK.

## Why 0xObserve

When you are building LLM applications, the biggest problem is usually visibility:

- what prompt was actually sent
- what response came back
- which model handled the call
- how long it took
- how much it cost
- whether a prompt change improved or regressed output quality

0xObserve gives you that visibility without depending on a hosted vendor platform.

## What It Includes

- `backend/`: FastAPI API with trace ingestion, stats, health, evals, and SSE streaming
- `sdk/`: Python `oxobserve` package with decorator, context manager, and manual trace submission
- `frontend/`: React dashboard for traces, filters, compare view, and eval management
- `docker-compose.yml`: local stack for backend, frontend, Postgres, and Redis
- `examples/`: sample script for sending traces through the SDK

## Core Features

- Local-first deployment
- OpenAI-compatible model endpoint support
- Persistent trace storage in PostgreSQL
- Redis-backed live event streaming with graceful fallback behavior
- Trace search, filtering, and pagination
- Trace detail view with stored eval results
- Side-by-side trace comparison
- Background eval execution with persisted status
- API key protection for write endpoints
- Python SDK with batching, retries, redaction option, and queue limits

## Architecture

```text
Application / LLM client
        |
        v
   oxobserve SDK
        |
        v
 FastAPI ingestion API
        |
        +--> PostgreSQL (traces, eval_runs, eval_results)
        |
        +--> Redis pub/sub (live SSE events)
        |
        +--> Eval execution (Ollama-compatible judge model)
        |
        v
 React dashboard
```

## Tech Stack

- Backend: FastAPI, SQLAlchemy, Pydantic, PostgreSQL, Redis
- Frontend: React, Vite
- SDK: Python
- Infra: Docker Compose, Nginx
- Local judge: Ollama via OpenAI-compatible API

## Repository Layout

```text
backend/
  app/
    main.py
    repository.py
    auth.py
    db.py
    models.py
    schemas.py
    judge.py
    redis_client.py
    routers/
frontend/
  src/
sdk/
  src/oxobserve/
examples/
docker-compose.yml
README.md
```

## Quick Start

### 1. Start the full stack

```bash
docker compose up --build
```

Services:

- frontend: `http://localhost:3000`
- backend: `http://localhost:8000`
- backend docs: `http://localhost:8000/docs`

### 2. Run Ollama locally for evals

0xObserve can still run without Ollama, but evals will fall back to a placeholder scorer if the judge model is unavailable.

Example:

```bash
ollama serve
ollama pull gemma4
```

### 3. Send a sample trace

```bash
python3 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -r backend/requirements.txt
pip install -e ./sdk
OXOBSERVE_API_KEY=your-key backend/.venv/bin/python examples/send_sample_trace.py
```

## Environment Variables

### Backend

Use [backend/.env.example](/home/itachi/2_Projects/0xObserve/backend/.env.example) as the template.

Important values:

- `OXOBSERVE_DATABASE_URL`
- `OXOBSERVE_REDIS_URL`
- `OXOBSERVE_OLLAMA_URL`
- `OXOBSERVE_API_KEY`
- `OXOBSERVE_CORS_ORIGINS`

### Frontend

Use [frontend/.env.example](/home/itachi/2_Projects/0xObserve/frontend/.env.example) as the template.

Important values:

- `VITE_API_BASE_URL`
- `VITE_API_KEY`

## Backend API

Main routes:

- `GET /health`
- `POST /traces`
- `GET /traces`
- `GET /traces/{trace_id}`
- `GET /stats/overview`
- `GET /stats/cost`
- `GET /stats/latency`
- `GET /stats/volume`
- `GET /stream`
- `POST /evals`
- `GET /evals`
- `GET /evals/{eval_id}`

Write routes are protected when `OXOBSERVE_API_KEY` is set.

## SDK Usage

### Decorator

```python
from oxobserve import configure, track

configure(
    endpoint="http://localhost:8000",
    api_key="your-api-key",
    async_mode=True,
)

@track(model="gemma4", session_id="user-123", tags=["demo"])
def ask(prompt: str) -> str:
    return "sample response"
```

### Context Manager

```python
from oxobserve import Tracer

with Tracer(model="gemma4", prompt="Explain observability") as tracer:
    result = "observability tells you what happened inside the system"
    tracer.set_output(result)
```

### Manual Trace

```python
from oxobserve import trace

trace(
    model="gemma4",
    prompt="What is 0xObserve?",
    response="A local-first LLM observability platform.",
    latency_ms=128,
    token_in=24,
    token_out=18,
    session_id="manual-demo",
)
```

## Local Development

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

### SDK

```bash
pip install -e ./sdk
```

## Tests

```bash
cd backend
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

## Production Notes

Current hardening in this repo:

- persistent storage for traces and eval runs
- API key support for protected writes
- background eval execution
- health checks for database and Redis
- frontend production image served by Nginx
- backend test coverage for auth, ingestion, pagination, and eval flow

Still worth adding for a larger deployment:

- Alembic migrations instead of startup schema repair
- dedicated worker queue for evals
- read-side auth / tenant isolation
- CI pipeline and deployment manifests
- structured logging and metrics export

## Status

This repository is past scaffold stage and works end to end:

- traces are ingested and persisted
- dashboard reads live and historical data
- evals are queued and stored
- Ollama can be used as the local judge model

## License

MIT
