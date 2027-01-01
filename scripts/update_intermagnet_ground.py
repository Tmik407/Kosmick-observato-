#!/usr/bin/env python3
"""Collect independent INTERMAGNET ground observatory data for X-5.

The feed is intentionally separate from WDC Kyoto indices. It reports station
measurements (H/D/Z/F), not AE/AL/AU or SYM-H/ASY-H indices.
"""
from __future__ import annotations

# X-5: trigger a fresh scheduled-equivalent collection after freshness validation update.

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
import time

BASE = "https://imag-data.bgs.ac.uk/GIN_V1/hapi"
OUT = Path("data/space-weather/intermagnet-ground.json")
UTC = timezone.utc
STATIONS = [
    {"code": "NGK", "name": "Niemegk", "country": "Německo"},
    {"code": "BEL", "name": "Belsk", "country": "Polsko"},
    {"code": "HRB", "name": "Hurbanovo", "country": "Slovensko"},
    {"code": "HLP", "name": "Hel", "country": "Polsko", "role": "provozní náhradní stanice X-5; nejde o oficiální náhradu INTERMAGNET"},
]
DATA_TYPE = "best-avail"
CADENCE = "PT1M"
COMPONENTS = "hdzf"
# Collection is scheduled every 10 minutes; 30-minute threshold is for live screening only.
FRESH_MINUTES = 30
REQUIRED_STATIONS = ("NGK", "BEL", "HLP")  # HRB není součástí provozní kontroly X-5.


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def get_json(endpoint: str, params: dict, timeout: int = 20) -> dict:
    url = f"{BASE}/{endpoint}?" + urlencode(params)
    req = Request(url, headers={
        "User-Agent": "Observatory-X5/1.1 (INTERMAGNET HAPI collector)",
        "Accept": "application/json",
    })
    last_error = None
    for attempt in range(1, 4):
        try:
            with urlopen(req, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8-sig"))
            status = payload.get("status", {}) if isinstance(payload, dict) else {}
            code = status.get("code")
            if code not in (None, 1200):
                raise RuntimeError(f"HAPI {code}: {status.get('message', 'unknown error')}")
            return payload
        except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError, RuntimeError) as exc:
            last_error = exc
            # HAPI transient failures must not abort the other stations.
            if attempt < 3:
                time.sleep(2 * attempt)
    raise RuntimeError(f"HAPI {endpoint} failed after 3 attempts: {last_error}")


def parse_rows(payload: dict, parameters: list[dict]) -> list[dict]:
    names = [p.get('name') for p in parameters]
    fills = {p.get('name'): p.get('fill') for p in parameters}
    result = []
    for raw in payload.get('data') or []:
        if isinstance(raw, dict):
            row = dict(raw)
        elif isinstance(raw, list) and raw:
            row = {}
            for index, name in enumerate(names):
                if name and index < len(raw):
                    row[name] = raw[index]
        else:
            continue
        stamp = row.get('Time') or row.get('time')
        if not stamp:
            continue
        row['time'] = str(stamp)
        vector_key = next((k for k in row if k.lower() == 'field_vector'), None)
        if vector_key and isinstance(row[vector_key], (list, tuple)):
            for label, value in zip(('H', 'D', 'Z'), list(row[vector_key])):
                try:
                    numeric = float(value)
                    fill = fills.get(vector_key)
                    row[label] = None if numeric in (99999, 999999) or (fill is not None and numeric == float(fill)) else numeric
                except (TypeError, ValueError):
                    row[label] = None
        magnitude_key = next((k for k in row if k.lower() == 'field_magnitude'), None)
        if magnitude_key is not None:
            try:
                numeric = float(row[magnitude_key])
                fill = fills.get(magnitude_key)
                row['F'] = None if numeric in (99999, 999999) or (fill is not None and numeric == float(fill)) else numeric
            except (TypeError, ValueError):
                row['F'] = None
        valid = 0
        for key in ('H', 'D', 'Z', 'F'):
            try:
                number = float(row.get(key))
                if number not in (99999, 99999.0, 999999, 999999.0):
                    valid += 1
            except (TypeError, ValueError):
                pass
        if valid:
            result.append(row)
    result.sort(key=lambda x: x['time'])
    return result

def collect_station(station: dict) -> dict:
    dataset = f"{station['code'].lower()}/{DATA_TYPE}/{CADENCE}/{COMPONENTS}"
    info = get_json("info", {"dataset": dataset})
    params = info.get("parameters") or []
    meta_stop = info.get("stopDate")
    if not meta_stop:
        raise RuntimeError("HAPI info neobsahuje stopDate")
    # HAPI rejects data requests whose stop is later than the dataset stopDate.
    # Use the provider's advertised boundary; keep it in metadataStop for diagnostics.
    now = datetime.now(UTC)
    metadata_stop_dt = datetime.fromisoformat(str(meta_stop).replace("Z", "+00:00"))
    if metadata_stop_dt.tzinfo is None:
        metadata_stop_dt = metadata_stop_dt.replace(tzinfo=UTC)
    stop = min(now, metadata_stop_dt)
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
                "dataset": dataset, "parameters": "Field_Vector,Field_Magnitude", "start": iso(start), "stop": iso(stop),
                "format": "json",
            })
            rows = parse_rows(payload, params)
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
    previous = {}
    if OUT.exists():
        try:
            previous = json.loads(OUT.read_text(encoding="utf-8"))
            if not isinstance(previous, dict):
                raise ValueError("existing snapshot root is not an object")
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            raise SystemExit(f"Existing INTERMAGNET snapshot is unreadable; refusing to replace it: {exc}")

    previous_stations = previous.get("stations") or {}
    if not isinstance(previous_stations, dict):
        raise SystemExit("Existing INTERMAGNET stations field is invalid; refusing to replace it")

    result = {
        "schemaVersion": 1,
        "collectorVersion": "1.5",
        "generatedAt": None,
        "collectionAttemptUtc": None,
        "lastFullySuccessfulAt": previous.get("lastFullySuccessfulAt") or (
            previous.get("generatedAt") if previous.get("collectorStatus") == "ok" else None
        ),
        "source": "INTERMAGNET HAPI · Best Available · 1 minute · HDZF (H/D/Z vector + F magnitude)",
        "methodNote": (
            "H, D a Z pocházejí z vektorového parametru Field_Vector; F je samostatný skalární Field_Magnitude. Nejde o indexy AE, AL, AU, "
            "SYM-H ani ASY-H a tento feed je nenahrazuje."
        ),
        "freshnessThresholdMinutes": FRESH_MINUTES,
        # Keep last-known station records if a provider times out. Their age is
        # recalculated below; retained data are never presented as fresh.
        "stations": dict(previous_stations),
        "errors": {},
    }

    attempted_at = iso(now)
    for station in STATIONS:
        code = station["code"]
        try:
            item = collect_station(station)
            item["lastAttemptUtc"] = attempted_at
            item.pop("lastCollectionError", None)
            result["stations"][code] = item
            print(f"{code}: {item['rowsReturned']} rows; latest {item['latestTime']}; {item['status']}")
        except Exception as exc:
            message = str(exc)[:400]
            result["errors"][code] = message
            old = result["stations"].get(code)
            if isinstance(old, dict):
                latest = old.get("latestTime") or (old.get("latest") or {}).get("Time")
                if latest:
                    try:
                        latest_dt = datetime.fromisoformat(str(latest).replace("Z", "+00:00"))
                        if latest_dt.tzinfo is None:
                            latest_dt = latest_dt.replace(tzinfo=UTC)
                        age = max(0, int((datetime.now(UTC) - latest_dt).total_seconds() // 60))
                        old["ageMinutes"] = age
                        old["stale"] = age > FRESH_MINUTES
                        old["status"] = "zpožděná" if age > FRESH_MINUTES else "poslední známá data; zdroj nedostupný"
                    except (TypeError, ValueError):
                        old["stale"] = True
                        old["status"] = "neověřitelná poslední data"
                old["lastAttemptUtc"] = attempted_at
                old["lastCollectionError"] = message
                result["stations"][code] = old
                print(f"{code}: ERROR; retaining last-known sample without marking it fresh: {message}")
            else:
                print(f"{code}: ERROR; no previous station snapshot to retain: {message}")

    # Recalculate actual age for every required station, including retained
    # records, so stale flags never depend on an old ageMinutes value.
    for code in REQUIRED_STATIONS:
        station_data = result["stations"].get(code)
        if not isinstance(station_data, dict):
            continue
        latest = station_data.get("latestTime") or (station_data.get("latest") or {}).get("Time")
        if not latest:
            station_data["stale"] = True
            station_data["status"] = "chybí čas posledního měření"
            continue
        try:
            latest_dt = datetime.fromisoformat(str(latest).replace("Z", "+00:00"))
            if latest_dt.tzinfo is None:
                latest_dt = latest_dt.replace(tzinfo=UTC)
            age = max(0, int((datetime.now(UTC) - latest_dt).total_seconds() // 60))
            station_data["ageMinutes"] = age
            station_data["stale"] = age > FRESH_MINUTES
            if age > FRESH_MINUTES:
                station_data["status"] = "zpožděná"
            elif code in result["errors"]:
                station_data["status"] = "poslední známá data; zdroj nedostupný"
        except (TypeError, ValueError):
            station_data["stale"] = True
            station_data["status"] = "neplatný čas posledního měření"

    result["generatedAt"] = iso(datetime.now(UTC))
    result["collectionAttemptUtc"] = result["generatedAt"]
    missing = [code for code in REQUIRED_STATIONS if not isinstance(result["stations"].get(code), dict)]
    stale_required = [
        code for code in REQUIRED_STATIONS
        if code in result["stations"] and result["stations"][code].get("stale") is True
    ]
    required_errors = any(code in result["errors"] for code in REQUIRED_STATIONS)
    fully_successful = not missing and not required_errors and not stale_required
    result["operationalStations"] = list(REQUIRED_STATIONS)
    result["staleStations"] = stale_required
    result["collectorStatus"] = "ok" if fully_successful else "degraded"
    if missing:
        result["errors"]["requiredStationsMissing"] = ", ".join(missing)
    if fully_successful:
        result["lastFullySuccessfulAt"] = result["generatedAt"]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT}; stations={len(result['stations'])}; errors={len(result['errors'])}; collectorStatus={result['collectorStatus']}")
    for code in REQUIRED_STATIONS:
        item = result["stations"].get(code)
        if item:
            print(f"CHECK {code}: latest={item.get('latestTime')} age={item.get('ageMinutes')}m stale={item.get('stale')} error={result['errors'].get(code)}")
        else:
            print(f"CHECK {code}: MISSING")
    for code, error in result["errors"].items():
        print(f"CHECK ERROR {code}: {error}")


if __name__ == "__main__":
    main()

# Trigger a fresh INTERMAGNET run after resilient partial-publication changes.
