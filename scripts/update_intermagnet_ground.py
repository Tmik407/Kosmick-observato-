#!/usr/bin/env python3
"""Collect independent INTERMAGNET ground observatory data for X-5.

The feed is intentionally separate from WDC Kyoto indices. It reports station
measurements (H/D/Z/F), not AE/AL/AU or SYM-H/ASY-H indices.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE = "https://imag-data.bgs.ac.uk/GIN_V1/hapi"
OUT = Path("data/space-weather/intermagnet-ground.json")
UTC = timezone.utc
STATIONS = [
    {"code": "NGK", "name": "Niemegk", "country": "Německo"},
    {"code": "BEL", "name": "Belsk", "country": "Polsko"},
    {"code": "HRB", "name": "Hurbanovo", "country": "Slovensko"},
]
DATA_TYPE = "best-avail"
CADENCE = "PT1M"
COMPONENTS = "hdzf"
FRESH_MINUTES = 30


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def get_json(endpoint: str, params: dict, timeout: int = 35) -> dict:
    url = f"{BASE}/{endpoint}?" + urlencode(params)
    req = Request(url, headers={
        "User-Agent": "Observatory-X5/1.0 (INTERMAGNET HAPI collector)",
        "Accept": "application/json",
    })
    with urlopen(req, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8-sig"))
    status = payload.get("status", {}) if isinstance(payload, dict) else {}
    code = status.get("code")
    if code not in (None, 1200):
        raise RuntimeError(f"HAPI {code}: {status.get('message', 'unknown error')}")
    return payload


def parse_rows(payload: dict) -> list[dict]:
    params = payload.get("parameters") or []
    names = [p.get("name") for p in params]
    fills = {p.get("name"): p.get("fill") for p in params}
    result = []
    for raw in payload.get("data") or []:
        if isinstance(raw, dict):
            row = dict(raw)
        elif isinstance(raw, list):
            row = {name: raw[i] for i, name in enumerate(names) if name and i < len(raw)}
        else:
            continue
        stamp = row.get("Time") or row.get("time")
        if not stamp:
            continue
        row["time"] = str(stamp)
        # INTERMAGNET exposes the HDZF vector as one four-element parameter.
        vector_key = next((k for k in row if k.lower() == "field_vector"), None)
        if vector_key and isinstance(row[vector_key], (list, tuple)):
            vector = list(row[vector_key])
            for label, value in zip(("H", "D", "Z", "F"), vector):
                row[label] = value
        valid_components = 0
        for key, value in row.items():
            if key.lower() in ("time", "vectorcomponents", "orientation"):
                continue
            values = value if isinstance(value, (list, tuple)) else [value]
            for part in values:
                try:
                    number = float(part)
                    fill = fills.get(key)
                    if number not in (99999, 99999.0, 999999, 999999.0) and not (fill is not None and number == float(fill)):
                        valid_components += 1
                except (TypeError, ValueError):
                    pass
        if valid_components:
            result.append(row)
    result.sort(key=lambda x: x["time"])
    return result


def collect_station(station: dict) -> dict:
    dataset = f"{station['code'].lower()}/{DATA_TYPE}/{CADENCE}/{COMPONENTS}"
    info = get_json("info", {"dataset": dataset})
    params = info.get("parameters") or []
    meta_stop = info.get("stopDate")
    if not meta_stop:
        raise RuntimeError("HAPI info neobsahuje stopDate")
    stop = datetime.fromisoformat(meta_stop.replace("Z", "+00:00"))
    now = datetime.now(UTC)
    if stop > now:
        stop = now
    if stop <= datetime(1970, 1, 2, tzinfo=UTC):
        raise RuntimeError("neplatný konec časového rozsahu")
    # Ask for the latest day first; if a provider has gaps, progressively widen.
    rows = []
    used_hours = None
    last_error = None
    for hours in (24, 72, 168, 720):
        start = stop - timedelta(hours=hours)
        try:
            payload = get_json("data", {
                "dataset": dataset, "parameters": "Field_Vector", "start": iso(start), "stop": iso(stop),
                "format": "json",
            })
            rows = parse_rows(payload)
            if rows:
                used_hours = hours
                break
            sample = (payload.get("data") or [])[:2]
            parameter_names = [p.get("name") for p in (payload.get("parameters") or [])]
            last_error = (
                "HAPI bez použitelných řádků; "
                f"parameters={parameter_names}; sample={sample}; "
                f"responseKeys={list(payload.keys())}"
            )
        except Exception as exc:
            last_error = str(exc)
            if "1201" not in last_error and "no data" not in last_error.lower():
                break
    if not rows:
        raise RuntimeError(last_error or "bez dat")
    latest = rows[-1]
    latest_dt = datetime.fromisoformat(latest["time"].replace("Z", "+00:00"))
    age = max(0, int((now - latest_dt).total_seconds() // 60))
    return {
        **station,
        "dataset": dataset,
        "source": BASE,
        "status": "aktuální" if age <= FRESH_MINUTES else "zpožděná",
        "stale": age > FRESH_MINUTES,
        "ageMinutes": age,
        "latestTime": latest["time"],
        "latest": latest,
        "parameters": [
            {"name": p.get("name"), "units": p.get("units"), "type": p.get("type")}
            for p in params
        ],
        "rows": rows[-360:],
        "rowsReturned": len(rows),
        "requestedHours": used_hours,
        "metadataStop": meta_stop,
    }


def main() -> None:
    now = datetime.now(UTC)
    result = {
        "schemaVersion": 1,
        "generatedAt": iso(now),
        "source": "INTERMAGNET HAPI · Best Available · 1 minute · HDZF",
        "methodNote": (
            "Samostatná měření observatoří H/D/Z/F. Nejde o indexy AE, AL, AU, "
            "SYM-H ani ASY-H a tento feed je nenahrazuje."
        ),
        "freshnessThresholdMinutes": FRESH_MINUTES,
        "stations": {},
        "errors": {},
    }
    for station in STATIONS:
        code = station["code"]
        try:
            result["stations"][code] = collect_station(station)
            item = result["stations"][code]
            print(f"{code}: {item['rowsReturned']} rows; latest {item['latestTime']}; {item['status']}")
        except Exception as exc:
            result["errors"][code] = str(exc)[:400]
            print(f"{code}: ERROR: {exc}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT}; stations={len(result['stations'])}; errors={len(result['errors'])}")


if __name__ == "__main__":
    main()
