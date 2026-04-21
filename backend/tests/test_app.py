import os
import sys
from pathlib import Path

os.environ["OXOBSERVE_DATABASE_URL"] = "sqlite:///./test_oxobserve.db"
os.environ["OXOBSERVE_REDIS_URL"] = ""
os.environ["OXOBSERVE_API_KEY"] = "test-key"

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
import pytest

from app.db import engine
from app.main import app
from app.models import Base
import app.repository as repository


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def auth_headers():
    return {"X-API-Key": "test-key"}


def test_health(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ingest_requires_api_key(client):
    response = client.post(
        "/traces",
        json={"traces": [{"model": "gemma4", "prompt": "hello"}]},
    )

    assert response.status_code == 401


def test_ingest_and_paginate_traces(client):
    payload = {
        "traces": [
            {"model": "gemma4", "prompt": "first prompt", "response": "first response", "session_id": "alpha"},
            {"model": "gemma4", "prompt": "second prompt", "response": "second response", "session_id": "beta"},
        ]
    }

    ingest_response = client.post("/traces", json=payload, headers=auth_headers())
    list_response = client.get("/traces", params={"limit": 1, "offset": 0, "q": "second"})

    assert ingest_response.status_code == 202
    assert list_response.status_code == 200
    data = list_response.json()
    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["session_id"] == "beta"


def test_eval_run_is_processed_in_background(client, monkeypatch):
    async def fake_judge_trace(*, criteria, prompt, response, judge_model):
        return 0.92, f"Scored by {judge_model} against {criteria}"

    monkeypatch.setattr(repository, "judge_trace", fake_judge_trace)

    ingest_response = client.post(
        "/traces",
        json={
            "traces": [
                {
                    "trace_id": "11111111-1111-1111-1111-111111111111",
                    "model": "gemma4",
                    "prompt": "Explain observability.",
                    "response": "Observability shows what happened inside the system.",
                }
            ]
        },
        headers=auth_headers(),
    )
    assert ingest_response.status_code == 202

    create_response = client.post(
        "/evals",
        json={
            "name": "quality gate",
            "criteria": "Must answer directly",
            "trace_ids": ["11111111-1111-1111-1111-111111111111"],
            "judge_model": "gemma4",
        },
        headers=auth_headers(),
    )
    assert create_response.status_code == 202

    eval_id = create_response.json()["id"]
    detail_response = client.get(f"/evals/{eval_id}")

    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["status"] == "complete"
    assert detail["avg_score"] == 0.92
    assert detail["results"][0]["reasoning"].startswith("Scored by gemma4")
