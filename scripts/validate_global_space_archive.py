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
    try:
        index = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"missing or invalid index: {exc}")
    if index.get("schema_version") != "1.0":
        fail("unsupported index schema")
    days = index.get("days")
    if not isinstance(days, list) or index.get("total_days") != len(days):
        fail("invalid days list or total_days")
    dates = [item.get("date") for item in days if isinstance(item, dict)]
    if len(dates) != len(days) or len(set(dates)) != len(dates) or dates != sorted(dates):
        fail("invalid, duplicate, or unsorted day entries")

    latest_path = ROOT / "latest-status.json"
    try:
        latest = json.loads(latest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"missing or invalid latest status: {exc}")
    archive_status = latest.get("timeseries_archive", {})
    if archive_status.get("total_days") != index.get("total_days"):
        fail("latest-status total_days does not match timeseries index")
    if archive_status.get("total_samples") != index.get("total_samples"):
        fail("latest-status total_samples does not match timeseries index")

    total = 0
    for item in days:
        day = item["date"]
        try:
            date.fromisoformat(day)
        except (TypeError, ValueError):
            fail(f"invalid UTC day: {day!r}")
        files = item.get("files")
        if files is None:
            files = [item.get("file")]
        if not isinstance(files, list) or not files or any(not isinstance(x, str) for x in files):
            fail(f"{day}: expected file or non-empty files list")
        if len(files) != len(set(files)):
            fail(f"{day}: duplicate filenames in index")
        day_total = 0
        source_counts: dict[str, int] = {}
        seen = set()
        for filename in files:
            if Path(filename).name != filename or not filename.startswith(day) or not filename.endswith(".json"):
                fail(f"{day}: unsafe or mismatched filename {filename!r}")
            path = ARCHIVE / filename
            try:
                rows = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                fail(f"cannot read {path}: {exc}")
            if not isinstance(rows, list):
                fail(f"daily file is not a list: {path}")
            for position, row in enumerate(rows, start=1):
                if not isinstance(row, dict):
                    fail(f"{path}: row {position} is not an object")
                source, stamp, values = row.get("source"), row.get("time_utc"), row.get("values")
                if not isinstance(source, str) or not source or not isinstance(stamp, str):
                    fail(f"{path}: row {position} missing source or timestamp")
                try:
                    parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                except ValueError:
                    fail(f"{path}: invalid timestamp {stamp!r}")
                if parsed.tzinfo is None or parsed.date().isoformat() != day:
                    fail(f"{path}: timestamp does not match UTC day {day}: {stamp}")
                if not isinstance(values, dict) or not values:
                    fail(f"{path}: row {position} has empty values")
                key = (source, stamp, json.dumps(values, sort_keys=True, ensure_ascii=False))
                if key in seen:
                    fail(f"{day}: duplicate sample {source} {stamp}")
                seen.add(key)
                source_counts[source] = source_counts.get(source, 0) + 1
                day_total += 1
        if item.get("samples") != day_total or item.get("sources") != source_counts:
            fail(f"{day}: sample or source counts do not match index")
        total += day_total
    if index.get("total_samples") != total:
        fail("total_samples does not match daily files")
    if archive_status.get("total_samples") != total:
        fail("latest-status total_samples does not match actual daily files")
    print(f"Timeseries integrity OK: {len(days)} days, {total} unique samples; latest-status synchronized.")


if __name__ == "__main__":
    main()
