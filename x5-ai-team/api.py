"""Owner-controlled HTTP API for X-5 AI Team."""
from __future__ import annotations

import hmac
import os

from dotenv import load_dotenv
load_dotenv()
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

import storage

app = FastAPI(title="X-5 AI Team API", version="0.1.0")
storage.init_db()

class TaskCreate(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    prompt: str = Field(min_length=5, max_length=int(os.getenv("X5_MAX_TASK_CHARS", "12000")))
    agent_id: Literal["coordinator", "developer", "quality"] = "coordinator"

class Review(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=2000)

def require_owner(x_x5_admin_token: str | None = Header(default=None)):
    expected = os.getenv("X5_ADMIN_TOKEN", "")
    if not expected or not x_x5_admin_token or not hmac.compare_digest(x_x5_admin_token, expected):
        raise HTTPException(status_code=401, detail="Owner authentication required")

@app.get("/health")
def health():
    return {"ok": True, "service": "x5-ai-team", "version": "0.1.0"}

@app.get("/agents", dependencies=[Depends(require_owner)])
def agents():
    return {
        "agents": [
            {"id": "coordinator", "name": "Koordinátor X-5", "state": "configured"},
            {"id": "developer", "name": "Agent 01 – Vývojář X-5", "state": "ready"},
            {"id": "quality", "name": "Agent 04 – Tester a kontrolor kvality", "state": "ready"},
        ],
        "capabilities": "analysis_and_proposals_only",
        "production_access": False,
    }

@app.post("/tasks", status_code=202, dependencies=[Depends(require_owner)])
def submit_task(body: TaskCreate):
    return storage.create_task(body.title.strip(), body.prompt.strip(), body.agent_id)

@app.get("/tasks", dependencies=[Depends(require_owner)])
def tasks(limit: int = 50):
    return {"tasks": storage.list_tasks(limit)}

@app.get("/tasks/{task_id}", dependencies=[Depends(require_owner)])
def task(task_id: int):
    result = storage.get_task(task_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return result

@app.post("/tasks/{task_id}/review", dependencies=[Depends(require_owner)])
def review(task_id: int, body: Review):
    result = storage.review_task(task_id, body.decision, body.note)
    if result is None or result["status"] not in {"approved", "rejected"}:
        raise HTTPException(status_code=409, detail="Task is not awaiting owner review")
    return result
