#!/usr/bin/env python3
"""Collect hourly Kyoto WDC Dst index through its official HAPI service."""
from __future__ import annotations

import datetime as dt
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


def parse_hapi_json(payload):
    """Parse HAPI JSON using parameter metadata and its explicit fill value."""
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("Kyoto HAPI JSON response has no data array")
    params = payload.get("parameters", [])
    names = [str(p.get("name", "")).lower() for p in params if isinstance(p, dict)]
    dst_index = next((i for i, name in enumerate(names)
                      if name in ("dstvalue", "dst", "dst_nt")), None)
    time_index = next((i for i, p in enumerate(params)
                       if isinstance(p, dict) and (p.get("type") == "isotime" or str(p.get("name", "")).lower() in ("time", "timestamp"))), 0)
    version_index = next((i for i, name in enumerate(names) if name == "versioncode"), None)
    if dst_index is None:
        raise ValueError("Kyoto HAPI JSON metadata has no Dst parameter")
    fill = params[dst_index].get("fill") if dst_index < len(params) else 99999
    if not payload["data"]:
        raise ValueError("Kyoto HAPI returned an empty Dst data array")
    output = []
    levels = {0: "real_time", 1: "provisional", 2: "final"}
    for record in payload["data"]:
        if not isinstance(record, list) or max(time_index, dst_index) >= len(record):
            continue
        stamp = parse_utc(record[time_index])
        if stamp is None:
            continue
        raw = record[dst_index]
        try:
            value = float(raw)
            if not math.isfinite(value) or (fill is not None and value == float(fill)) or abs(value) > 5000:
                value = None
        except (TypeError, ValueError):
            value = None
        version = None
        if version_index is not None and version_index < len(record):
            try:
                version = int(record[version_index])
            except (TypeError, ValueError):
                pass
        level = levels.get(version // 10) if version is not None else "unknown"
        output.append({"source": "kyoto-dst", "time_utc": stamp.isoformat().replace("+00:00", "Z"),
                       "values": {"dst_nt": value, "dataset": "hour_dst",
                                  "version_code": version, "processing_level": level}})
    if not output:
        raise ValueError("Kyoto HAPI returned no parseable hourly Dst records")
    unique = {row["time_utc"]: row for row in output}
    return [unique[key] for key in sorted(unique)]

