#!/usr/bin/env python3
"""Build a shared Open-Meteo forecast snapshot for the X-5 Czech weather map."""
import datetime as dt
import json
import os
import time
from pathlib import Path

import requests

CITIES = [
    ("Praha", 50.0755, 14.4378), ("Most", 50.503, 13.636),
    ("Ústí nad Labem", 50.661, 14.032), ("Chomutov", 50.46, 13.417),
    ("Liberec", 50.767, 15.056), ("Karlovy Vary", 50.231, 12.871),
    ("Plzeň", 49.738, 13.373), ("České Budějovice", 48.975, 14.48),
    ("Jihlava", 49.396, 15.591), ("Hradec Králové", 50.21, 15.832),
    ("Pardubice", 50.034, 15.781), ("Brno", 49.195, 16.608),
    ("Olomouc", 49.593, 17.25), ("Ostrava", 49.82, 18.262),
    ("Zlín", 49.224, 17.662),
]
GRID_LATS = [48.65, 49.05, 49.45, 49.85, 50.25, 50.65, 51.05]
GRID_LONS = [12.25, 12.95, 13.65, 14.35, 15.05, 15.75, 16.45, 17.15, 17.85, 18.55]
POINTS = [(lat, lon) for lat, lon in [(p[1], p[2]) for p in CITIES]]
POINTS += [(lat, lon) for lat in GRID_LATS for lon in GRID_LONS]
URL = "https://api.open-meteo.com/v1/forecast"
PARAMS = {
    "latitude": ",".join(str(p[0]) for p in POINTS),
    "longitude": ",".join(str(p[1]) for p in POINTS),
    "hourly": "temperature_2m,precipitation,rain,snowfall,wind_speed_10m,wind_direction_10m",
    "forecast_days": 2,
    "timezone": "Europe/Prague",
}

session = requests.Session()
session.headers.update({"User-Agent": "Kosmicka-Observator-X5/1.0 (scheduled forecast snapshot)"})
last_error = None
for attempt in range(6):
    try:
        response = session.get(URL, params=PARAMS, timeout=90)
        if response.status_code == 429:
            wait = int(response.headers.get("Retry-After", min(90, 15 * (attempt + 1))))
            print(f"Open-Meteo HTTP 429; čekám {wait} s (pokus {attempt + 1}/6).")
            time.sleep(wait)
            continue
        response.raise_for_status()
        payload = response.json()
        rows = payload if isinstance(payload, list) else [payload]
        if len(rows) != len(POINTS):
            raise RuntimeError(f"Očekáváno {len(POINTS)} bodů, poskytovatel vrátil {len(rows)}.")
        times = rows[0].get("hourly", {}).get("time", [])
        if not times:
            raise RuntimeError("Chybí hodinová časová osa.")
        required = ("temperature_2m", "precipitation", "rain", "snowfall", "wind_speed_10m", "wind_direction_10m")
        for idx, row in enumerate(rows):
            hourly = row.get("hourly", {})
            if hourly.get("time") != times:
                raise RuntimeError(f"Neshodná časová osa v bodě {idx}.")
            for key in required:
                values = hourly.get(key)
                if not isinstance(values, list) or len(values) != len(times):
                    raise RuntimeError(f"Chybí nebo nesouhlasí {key} v bodě {idx}.")
        doc = {
            "schema": "x5-weather-forecast-v1",
            "provider": "Open-Meteo",
            "model": "best_match",
            "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "point_count": len(rows),
            "city_count": len(CITIES),
            "grid_count": len(GRID_LATS) * len(GRID_LONS),
            "times": times,
            "rows": rows,
        }
        target = Path("data/weather-forecast-x5.json")
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(".json.tmp")
        temp.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        temp.replace(target)
        print(f"Uloženo {len(rows)} bodů, {len(times)} hodin; čas UTC {doc['generated_utc']}.")
        break
    except Exception as exc:
        last_error = exc
        if attempt < 5:
            time.sleep(min(60, 10 * (attempt + 1)))
else:
    raise SystemExit(f"Nepodařilo se vytvořit novou předpověď; existující snapshot zůstává nedotčen. Poslední chyba: {last_error}")
