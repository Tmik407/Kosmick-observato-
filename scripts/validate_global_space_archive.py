#!/usr/bin/env python3
"""Validate the independent X-5 global archive index and every daily sample file."""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

ROOT = Path("data/global-archive")
ARCHIVE = ROOT / "timeseries"
INDEX_PATH = ARCHIVE / "index.json"


def fail(message: str) -> None:
    raise SystemExit(f"ARCHIVE VALIDATION FAILED: {message}")


def main() -> None:
    if not INDEX_PATH.is_file():
        fail(f"missing index: {INDEX_PATH}")
    try:
        index = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"invalid index JSON: {exc}")

    if index.get("schema_version") != "1.0":
        fail("unsupported index schema")
    days = index.get("days")
    if not isinstance(days, list):
        fail("index days must be a list")
    if index.get("total_days") != len(days):
        fail("total_days does not match index")
    dates = [item.get("date") for item in days if isinstance(item, dict)]
    if len(dates) != len(days) or len(set(dates)) != len(dates):
        fail("invalid or duplicate day entry")
    if dates != sorted(dates):
        fail("index days are not sorted")

    total = 0
    for item in days:
        day = item["date"]
        try:
            date.fromisoformat(day)
        except (TypeError, ValueError):
            fail(f"invalid UTC day: {day!r}")
        filename = item.get("file")
        if filename != f"{day}.json":
            fail(f"unexpected daily filename for {day}: {filename!r}")
        path = ARCHIVE / filename
        if not path.is_file():
            fail(f"missing daily file: {path}")
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            fail(f"invalid JSON in {path}: {exc}")
        if not isinstance(rows, list):
            fail(f"daily file is not a list: {path}")

        seen = set()
        source_counts: dict[str, int] = {}
        previous_sort_key = None
        for position, row in enumerate(rows, start=1):
            if not isinstance(row, dict):
                fail(f"{path}: row {position} is not an object")
            source, stamp, values = row.get("source"), row.get("time_utc"), row.get("values")
            if not isinstance(source, str) or not source:
                fail(f"{path}: row {position} has no source")
            if not isinstance(stamp, str):
                fail(f"{path}: row {position} has no timestamp")
            try:
                parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            except ValueError:
                fail(f"{path}: invalid timestamp {stamp!r}")
            if parsed.tzinfo is None or parsed.date().isoformat() != day:
                fail(f"{path}: timestamp is not timezone-aware or does not match {day}: {stamp}")
            if not isinstance(values, dict) or not values:
                fail(f"{path}: row {position} has empty values")
            key = (source, stamp, json.dumps(values, sort_keys=True, ensure_ascii=False))
            if key in seen:
                fail(f"{path}: duplicate sample {source} {stamp}")
            seen.add(key)
            sort_key = (stamp, source)
            if previous_sort_key is not None and sort_key < previous_sort_key:
                fail(f"{path}: samples are not sorted by timestamp and source")
            previous_sort_key = sort_key
            source_counts[source] = source_counts.get(source, 0) + 1

        if item.get("samples") != len(rows):
            fail(f"{day}: sample count does not match index")
        if item.get("sources") != source_counts:
            fail(f"{day}: source counts do not match index")
        total += len(rows)

    if index.get("total_samples") != total:
        fail("total_samples does not match daily files")
    print(f"Timeseries integrity OK: {len(days)} days, {total} unique samples.")


if __name__ == "__main__":
    main()
