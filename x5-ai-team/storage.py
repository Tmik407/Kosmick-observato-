"""Small durable SQLite task queue for the first single-worker deployment."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any

DB_PATH = os.getenv("X5_DATABASE_PATH", "./data/x5_agents.sqlite3")
VALID_STATUSES = {"queued", "running", "awaiting_approval", "approved", "rejected", "failed"}

def connect() -> sqlite3.Connection:
    path = Path(DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db() -> None:
    with connect() as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            prompt TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued',
            assigned_agent TEXT,
            result TEXT,
            error TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            started_at TEXT,
            finished_at TEXT,
            reviewed_at TEXT,
            review_note TEXT
        )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_status_created ON tasks(status, created_at)")

def create_task(title: str, prompt: str, agent_id: str) -> dict[str, Any]:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO tasks(title,prompt,agent_id,status) VALUES(?,?,?,'queued')",
            (title, prompt, agent_id),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id=?", (cur.lastrowid,)).fetchone()
        return dict(row)

def get_task(task_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        return dict(row) if row else None

def list_tasks(limit: int = 50) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM tasks ORDER BY id DESC LIMIT ?", (min(max(limit, 1), 100),)
        ).fetchall()
        return [dict(row) for row in rows]

def claim_next_task() -> dict[str, Any] | None:
    """Atomically claim one queued task; intended for exactly one worker process."""
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM tasks WHERE status='queued' ORDER BY id ASC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "UPDATE tasks SET status='running', started_at=CURRENT_TIMESTAMP WHERE id=? AND status='queued'",
            (row["id"],),
        )
        claimed = conn.execute("SELECT * FROM tasks WHERE id=?", (row["id"],)).fetchone()
        return dict(claimed)

def complete_task(task_id: int, assigned_agent: str, result: str) -> None:
    with connect() as conn:
        conn.execute(
            """UPDATE tasks SET status='awaiting_approval', assigned_agent=?,
               result=?, finished_at=CURRENT_TIMESTAMP, error=NULL WHERE id=? AND status='running'""",
            (assigned_agent, result, task_id),
        )

def fail_task(task_id: int, error: str) -> None:
    with connect() as conn:
        conn.execute(
            """UPDATE tasks SET status='failed', error=?, finished_at=CURRENT_TIMESTAMP
               WHERE id=? AND status='running'""",
            (error[:2000], task_id),
        )

def review_task(task_id: int, decision: str, note: str = "") -> dict[str, Any] | None:
    if decision not in {"approved", "rejected"}:
        raise ValueError("Invalid review decision")
    with connect() as conn:
        conn.execute(
            """UPDATE tasks SET status=?, review_note=?, reviewed_at=CURRENT_TIMESTAMP
               WHERE id=? AND status='awaiting_approval'""",
            (decision, note[:2000], task_id),
        )
    return get_task(task_id)
