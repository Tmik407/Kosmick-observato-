#!/usr/bin/env python3
"""Archive hourly CHMI observations for the isolated X-5 weather experiment."""
import datetime as dt
import json
from pathlib import Path
from urllib.request import urlopen

SOURCE = "https://raw.githubusercontent.com/Tmik407/Kosmick-observato-/main/data/chmi-stations-latest.json"
STATIONS = {
    "0-20000-0-11509",  # Doksany
    "0-20000-0-11433",  # Kopisty
    "0-20000-0-11464",  # Milešovka
    "0-20000-0-11438",  # Tušimice
    "0-20000-0-11502",  # Ústí nad Labem – Kočkov
}
ROOT = Path("data/weather-intelligence")
UTC = dt.timezone.utc


def main():
    with urlopen(SOURCE, timeout=30) as response:
        doc = json.load(response)
    generated = doc.get("generated_utc")
    if not generated:
        raise SystemExit("ČHMÚ snapshot nemá generated_utc.")
    generated_dt = dt.datetime.fromisoformat(generated.replace("Z", "+00:00"))
    if generated_dt.tzinfo is None:
        generated_dt = generated_dt.replace(tzinfo=UTC)
    age_min = (dt.datetime.now(UTC) - generated_dt.astimezone(UTC)).total_seconds() / 60
    if age_min > 120 or age_min < -10:
        raise SystemExit(f"ČHMÚ snapshot je příliš starý nebo má chybný čas: {age_min:.0f} min.")

    now = dt.datetime.now(UTC)
    target = ROOT / f"{now:%Y-%m-%d}.jsonl"
    ROOT.mkdir(parents=True, exist_ok=True)
    existing = set()
    if target.exists():
        for line in target.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
                existing.add((row.get("station_id"), row.get("observed_utc")))
            except json.JSONDecodeError:
                raise SystemExit("Archiv obsahuje neplatný JSONL řádek; bezpečně přerušuji zápis.")

    rows = []
    for station in doc.get("stations", []):
        if station.get("id") not in STATIONS:
            continue
        m = station.get("measurements") or {}
        def value(key):
            item = m.get(key)
            return item.get("value") if isinstance(item, dict) else None
        observed = station.get("observed_utc")
        row = {
            "archived_utc": now.isoformat(timespec="seconds"),
            "source_generated_utc": generated,
            "station_id": station["id"],
            "station": station.get("name"),
            "observed_utc": observed,
            "temperature_c": station.get("temperature_c", value("T")),
            "pressure_hpa": station.get("pressure_hpa", value("P")),
            "humidity_pct": station.get("humidity_pct", value("H")),
            "wind_ms": station.get("wind_ms", value("F")),
            "precipitation_mm": value("SRA10M"),
            "quality": {k: (station.get("quality_fields") or {}).get(k) for k in ("T", "P", "H", "F", "SRA10M")},
        }
        if not observed or all(row[k] is None for k in ("temperature_c", "pressure_hpa", "humidity_pct")):
            continue
        key = (row["station_id"], observed)
        if key not in existing:
            rows.append(row)
            existing.add(key)

    if not rows:
        print("Bez nových měření: archiv zůstává beze změny.")
        return
    with target.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"Uloženo {len(rows)} nových měření do {target}; snapshot {generated}; stáří {age_min:.0f} min.")


if __name__ == "__main__":
    main()
