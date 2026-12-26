#!/usr/bin/env python3
"""Append validated INTERMAGNET minute observations to immutable daily JSONL files.

The live snapshot is intentionally short (rolling window). This script turns
that rolling window into a deduplicated historical archive, partitioned by UTC
day. It archives only the operational X-5 stations NGK, BEL and HLP.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

SOURCE = Path("data/space-weather/intermagnet-ground.json")
ARCHIVE = Path("data/space-weather/intermagnet-archive")
REQUIRED = ("NGK", "BEL", "HLP")


def parse_time(value: str) -> datetime:
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc)


def main() -> None:
    if not SOURCE.exists():
        raise SystemExit(f"Missing live snapshot: {SOURCE}")

    snapshot = json.loads(SOURCE.read_text(encoding="utf-8"))
    if snapshot.get("collectorStatus") != "ok":
        raise SystemExit("Live INTERMAGNET snapshot is not healthy; archive skipped.")

    stations = snapshot.get("stations") or {}
    missing = [code for code in REQUIRED if code not in stations]
    if missing:
        raise SystemExit("Missing required stations: " + ", ".join(missing))

    grouped: dict[str, dict[tuple[str, str], dict]] = defaultdict(dict)
    for code in REQUIRED:
        station = stations[code]
        for raw in station.get("rows") or []:
            value = raw.get("time") or raw.get("Time")
            if not value:
                continue
            stamp = parse_time(str(value))
            day = stamp.strftime("%Y/%m/%d")
            record = {
                "time": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "station": code,
                "H": raw.get("H"),
                "D": raw.get("D"),
                "Z": raw.get("Z"),
                "F": raw.get("F"),
            }
            # Stable identity: one record per station and UTC minute.
            grouped[day][(code, record["time"])] = record

    if not grouped:
        raise SystemExit("No usable minute rows found in live snapshot.")

    added = 0
    total = 0
    for day, incoming in sorted(grouped.items()):
        target = ARCHIVE / f"{day}.jsonl"
        target.parent.mkdir(parents=True, exist_ok=True)
        existing: dict[tuple[str, str], dict] = {}
        if target.exists():
            for line_number, line in enumerate(target.read_text(encoding="utf-8").splitlines(), 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                    key = (str(row["station"]), str(row["time"]))
                except (json.JSONDecodeError, KeyError, TypeError) as exc:
                    raise SystemExit(f"Invalid archive row {target}:{line_number}: {exc}")
                existing[key] = row

        before = len(existing)
        existing.update(incoming)
        added += len(existing) - before
        total += len(existing)
        ordered = sorted(existing.values(), key=lambda row: (row["time"], row["station"]))
        payload = "".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in ordered)
        if not target.exists() or target.read_text(encoding="utf-8") != payload:
            target.write_text(payload, encoding="utf-8")
        print(f"{target}: {len(ordered)} records; {len(existing) - before} new")

    print(f"INTERMAGNET archive complete: {added} new records across {len(grouped)} UTC day(s).")


if __name__ == "__main__":
    main()
