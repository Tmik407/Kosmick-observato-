#!/usr/bin/env python3
"""Collect hourly Kyoto WDC Dst index through its official HAPI service."""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import math
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path("data/global-archive")
ARCHIVE = ROOT / "timeseries"
STATUS = ROOT / "geomagnetic" / "dst-status.json"
ENDPOINT = "https://wdc.kugi.kyoto-u.ac.jp/hapi/data"
LOOKBACK_DAYS = 45


def parse_utc(value):
    try:
        stamp = dt.datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            return None
        return stamp.astimezone(dt.timezone.utc)
    except (TypeError, ValueError):
        return None


def parse_hapi_csv(body):
    """Parse HAPI CSV without assuming column order; preserve missing values as null."""
    reader = csv.reader(io.StringIO(body))
    rows = list(reader)
    header_index = None
    time_index = dst_index = None
    for i, row in enumerate(rows[:10]):
        names = [cell.strip().lower() for cell in row]
        t = next((j for j, name in enumerate(names) if name in ("time", "timestamp", "datetime")), None)
        d = next((j for j, name in enumerate(names) if name in ("dst", "dst_index")), None)
        if t is not None and d is not None:
            header_index, time_index, dst_index = i, t, d
            break
    if header_index is None:
        raise ValueError("Kyoto HAPI CSV has no recognizable time and Dst columns")
    output = []
    for row in rows[header_index + 1:]:
        if max(time_index, dst_index) >= len(row):
            continue
        stamp = parse_utc(row[time_index])
        if stamp is None:
            continue
        raw = row[dst_index].strip()
        try:
            value = float(raw)
            if not math.isfinite(value) or abs(value) > 5000:
                value = None
        except (TypeError, ValueError):
            value = None
        output.append({"source": "kyoto-dst", "time_utc": stamp.isoformat().replace("+00:00", "Z"),
                       "values": {"dst_nt": value, "dataset": "hour_dst", "provisional_state": "best_available"}})
    if not output:
        raise ValueError("Kyoto HAPI returned no parseable hourly Dst records")
    unique = {row["time_utc"]: row for row in output}
    return [unique[key] for key in sorted(unique)]


def persist(rows):
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    by_day = {}
    for row in rows:
        by_day.setdefault(row["time_utc"][:10], []).append(row)
    added = 0
    for day, incoming in by_day.items():
        path = ARCHIVE / f"{day}.json"
        existing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        if not isinstance(existing, list):
            raise ValueError(f"Existing daily archive is not a JSON list: {path}")
        known = {(r.get("source"), r.get("time_utc")) for r in existing if isinstance(r, dict)}
        for row in incoming:
            key = (row["source"], row["time_utc"])
            if key not in known:
                existing.append(row)
                known.add(key)
                added += 1
        existing.sort(key=lambda r: (r.get("time_utc", ""), r.get("source", "")))
        path.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return added


def rebuild_index():
    grouped = {}
    for path in ARCHIVE.glob("????-??-??*.json"):
        if path.name == "index.json":
            continue
        day = path.name[:10]
        if len(day) == 10 and day[4] == "-" and day[7] == "-":
            grouped.setdefault(day, []).append(path)
    days = []
    for day, paths in sorted(grouped.items()):
        paths.sort(key=lambda p: (0 if p.name == f"{day}.json" else 1, p.name))
        counts, total = {}, 0
        filenames = []
        for path in paths:
            filenames.append(path.name)
            chunk = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(chunk, list):
                raise ValueError(f"Invalid archive JSON list: {path}")
            total += len(chunk)
            for row in chunk:
                source = row.get("source", "unknown")
                counts[source] = counts.get(source, 0) + 1
        entry = {"date": day, "samples": total, "sources": counts}
        entry["file" if len(filenames) == 1 else "files"] = filenames[0] if len(filenames) == 1 else filenames
        days.append(entry)
    manifest = {"schema_version": "1.0", "project": "X-5 GLOBAL SPACE DATA ARCHIVE",
                "updated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "days": days, "total_days": len(days),
                "total_samples": sum(item["samples"] for item in days)}
    (ARCHIVE / "index.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main():
    now = dt.datetime.now(dt.timezone.utc)
    start = now - dt.timedelta(days=LOOKBACK_DAYS)
    params = {"id": "hour_dst", "time.min": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
              "time.max": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "format": "csv"}
    url = ENDPOINT + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": "X5-Global-Space-Archive/1.0",
                                                    "Accept": "text/csv"})
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read(8 * 1024 * 1024 + 1).decode("utf-8-sig", errors="replace")
        http_status = response.status
    if len(body.encode("utf-8")) > 8 * 1024 * 1024:
        raise ValueError("Kyoto Dst response exceeds 8 MiB safety limit")
    rows = parse_hapi_csv(body)
    added = persist(rows)
    index = rebuild_index()
    values = [r["values"]["dst_nt"] for r in rows if r["values"]["dst_nt"] is not None]
    status = {
        "schema_version": "1.0", "source": "World Data Center for Geomagnetism, Kyoto University",
        "dataset_id": "hour_dst", "dataset_title": "Dst Index (Best Available, 1-hour)",
        "endpoint": ENDPOINT, "doi": "10.17593/14515-74000",
        "checked_at_utc": now.isoformat().replace("+00:00", "Z"),
        "requested_from_utc": start.isoformat().replace("+00:00", "Z"),
        "requested_to_utc": now.isoformat().replace("+00:00", "Z"),
        "http_status": http_status, "records_received": len(rows), "records_added": added,
        "valid_numeric_records": len(values),
        "latest_data_time_utc": rows[-1]["time_utc"],
        "latest_dst_nt": values[-1] if values else None,
        "minimum_dst_nt_in_window": min(values) if values else None,
        "archive_days": index["total_days"], "archive_samples": index["total_samples"],
        "quality_note": "Best Available hourly Dst; may include quicklook/provisional/final revisions. Values are not labelled final unless provider supplies that status."
    }
    STATUS.parent.mkdir(parents=True, exist_ok=True)
    STATUS.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(status, ensure_ascii=False))


if __name__ == "__main__":
    main()
