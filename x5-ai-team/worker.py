"""Single-process background worker. Run separately from the API service."""
from __future__ import annotations

import asyncio
import logging
import os

from dotenv import load_dotenv
load_dotenv()

from agents import execute_task
import storage

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
log = logging.getLogger("x5-ai-worker")
POLL_SECONDS = max(1, int(os.getenv("X5_WORKER_POLL_SECONDS", "3")))

async def process_one() -> bool:
    task = storage.claim_next_task()
    if task is None:
        return False
    try:
        agent_name, output = await execute_task(task["agent_id"], task["prompt"])
        storage.complete_task(task["id"], agent_name, output)
        log.info("Task %s completed; awaiting owner review", task["id"])
    except Exception as exc:  # noqa: BLE001
        storage.fail_task(task["id"], f"{type(exc).__name__}: {exc}")
        log.exception("Task %s failed", task["id"])
    return True

async def main() -> None:
    storage.init_db()
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY is required to start the worker")
    log.info("X-5 worker started; polling every %s seconds", POLL_SECONDS)
    while True:
        worked = await process_one()
        if not worked:
            await asyncio.sleep(POLL_SECONDS)

if __name__ == "__main__":
    asyncio.run(main())
