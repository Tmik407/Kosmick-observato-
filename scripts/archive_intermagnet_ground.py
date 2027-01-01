#!/usr/bin/env python3
"""Merge INTERMAGNET ground observations into the existing X-5 global archive.

Uses the same daily JSON schema and index consumed by global-space-data-browser.
No separate archive tree or second browser is created.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

LIVE = Path("data/space-weather/intermagnet-ground.json")
ROOT = Path("data/global-archive/timeseries")
SOURCE_ID = "intermagnet-hapi"
STATIONS = ("NGK", "BEL", "HLP")


def utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def load_day_files(day: str) -> list[Path]:
    return sorted(
        (p for p in ROOT.glob(f"{day}*.json") if p.name != "index.json"),
        key=lambda p: (0 if p.name == f"{day}.json" else 1, p.name),
    )


def rebuild_index() -> dict:
    grouped: dict[str, list[Path]] = defaultdict(list)
    for path in ROOT.glob("????-??-??*.json"):
        if path.name == "index.json":
            continue
        day = path.name[:10]
        if len(day) == 10 and day[4] == "-" and day[7] == "-":
            grouped[day].append(path)

    days = []
    for day, paths in sorted(grouped.items()):
        paths.sort(key=lambda p: (0 if p.name == f"{day}.json" else 1, p.name))
        counts: dict[str, int] = {}
        total = 0
        for path in paths:
            rows = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(rows, list):
                raise SystemExit(f"Archive day file must contain a JSON list: {path}")
            total += len(rows)
            for row in rows:
                if not isinstance(row, dict):
                    raise SystemExit(f"Invalid archive row in {path}")
                source = row.get("source", "unknown")
                counts[source] = counts.get(source, 0) + 1
        entry = {"date": day, "samples": total, "sources": counts}
        if len(paths) == 1:
            entry["file"] = paths[0].name
        else:
            entry["files"] = [p.name for p in paths]
        days.append(entry)

    manifest = {
        "schema_version": "1.0",
        "project": "X-5 GLOBAL SPACE DATA ARCHIVE",
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "days": days,
        "total_days": len(days),
        "total_samples": sum(item["samples"] for item in days),
    }
    temp = ROOT / "index.json.tmp"
    temp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(ROOT / "index.json")
    return manifest


def main() -> None:
    if not LIVE.exists():
        raise SystemExit(f"Missing live INTERMAGNET snapshot: {LIVE}")
    data = json.loads(LIVE.read_text(encoding="utf-8"))
    stations = data.get("stations") or {}
    now = datetime.now(timezone.utc)

    incoming: dict[str, dict[tuple[str, str, str], dict]] = defaultdict(dict)
    eligible = []
    for code in STATIONS:
        station = stations.get(code)
        if not isinstance(station, dict):
            print(f"{code}: skipped; no station snapshot available")
            continue
        latest = station.get("latestTime") or (station.get("latest") or {}).get("Time")
        if not latest:
            print(f"{code}: skipped; latestTime missing")
            continue
        try:
            age = (now - utc(str(latest))).total_seconds() / 60
        except (TypeError, ValueError):
            print(f"{code}: skipped; invalid latestTime {latest!r}")
            continue
        if station.get("stale") is True or age > 30:
            print(f"{code}: skipped; latest sample {latest}; actual age {age:.1f} min")
            continue
        eligible.append(code)
        for row in station.get("rows") or []:
            raw_time = row.get("time") or row.get("Time")
            if not raw_time:
                continue
            stamp = utc(str(raw_time))
            time_utc = stamp.strftime("%Y-%m-%dT%H:%M:%SZ")
            values = {
                "station": code,
                "H": row.get("H"),
                "D": row.get("D"),
                "Z": row.get("Z"),
                "F": row.get("F"),
            }
            if not any(isinstance(values[k], (int, float)) for k in ("H", "D", "Z", "F")):
                continue
            sample = {"source": SOURCE_ID, "time_utc": time_utc, "values": values}
            key = (SOURCE_ID, time_utc, json.dumps(values, sort_keys=True))
            incoming[stamp.strftime("%Y-%m-%d")][key] = sample

    if not incoming:
        print("No fresh operational station rows to archive; existing historical archive left unchanged.")
        return

    ROOT.mkdir(parents=True, exist_ok=True)
    added = 0
    for day, new_rows in sorted(incoming.items()):
        day_files = load_day_files(day)
        target = day_files[-1] if day_files else ROOT / f"{day}.json"
        existing: list[dict] = []
        known: set[tuple[str, str, str]] = set()
        for path in day_files:
            rows = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(rows, list):
                raise SystemExit(f"Archive day file must contain a JSON list: {path}")
            if path == target:
                existing = rows
            for row in rows:
                if isinstance(row, dict):
                    known.add((
                        row.get("source"),
                        row.get("time_utc"),
                        json.dumps(row.get("values", {}), sort_keys=True),
                    ))

        for key, row in new_rows.items():
            if key not in known:
                existing.append(row)
                known.add(key)
                added += 1

        if existing and (not target.exists() or any(r.get("source") == SOURCE_ID for r in existing)):
            existing.sort(key=lambda r: (r.get("time_utc", ""), r.get("source", ""), str((r.get("values") or {}).get("station", ""))))
            target.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{day}: {len(new_rows)} incoming unique INTERMAGNET rows")

    manifest = rebuild_index() if added else None
    if manifest:
        print(
            f"INTERMAGNET merged into existing X-5 archive: {added} new samples; "
            f"{manifest['total_days']} days; {manifest['total_samples']} total samples."
        )
    else:
        print("No new unique samples; historical archive unchanged.")


if __name__ == "__main__":
    main()
