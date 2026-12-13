#!/usr/bin/env python3
"""Update GOES-18/19 position context from NASA SSCWeb (GEO and GSE)."""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

BASE = "https://sscweb.gsfc.nasa.gov/WS/sscr/2"
OUT = Path("data/space-weather/goes-ephemeris.json")
NOW = datetime.now(timezone.utc)


def get_json(url: str, timeout: int = 90):
    request = Request(url, headers={
        "User-Agent": "Kosmicka-observator-X5/1.0",
        "Accept": "application/json",
    })
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def unwrap(value):
    """Unwrap SSCWeb's mapped JSON representation of Java/XML objects."""
    if (
        isinstance(value, list) and len(value) == 2
        and isinstance(value[0], str)
        and (value[0].startswith("java.") or value[0].startswith("javax.")
             or value[0].startswith("gov.nasa."))
    ):
        return value[1]
    return value


def as_list(value):
    value = unwrap(value)
    return value if isinstance(value, list) else []


def as_float(values, index):
    values = as_list(values)
    if index >= len(values) or values[index] is None:
        return None
    try:
        number = float(values[index])
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def parse_time(value):
    value = unwrap(value)
    if isinstance(value, list) and len(value) == 2:
        value = unwrap(value)
    if not isinstance(value, str):
        raise ValueError(f"Unexpected SSCWeb time value: {value!r}")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc)


def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def get_observatory_ids():
    catalog = get_json(BASE + "/observatories")
    matches = {}
    for obj in walk(catalog):
        name = str(obj.get("Name", "")).strip()
        ident = str(obj.get("Id", "")).strip()
        compact = name.upper().replace("-", "").replace(" ", "")
        for sat in (18, 19):
            if compact == f"GOES{sat}" and ident:
                matches[str(sat)] = ident
    missing = [sat for sat in ("18", "19") if sat not in matches]
    if missing:
        raise RuntimeError("NASA SSCWeb catalog is missing GOES-" + ", GOES-".join(missing))
    return matches


def extract_satellite(sat_obj, sat: int, request_url: str):
    sat_obj = unwrap(sat_obj)
    if not isinstance(sat_obj, dict):
        raise RuntimeError(f"NASA SSCWeb returned an invalid GOES-{sat} record")

    times = [parse_time(item) for item in as_list(sat_obj.get("Time"))]
    coordinates = {}
    for entry in as_list(sat_obj.get("Coordinates")):
        coord = unwrap(entry)
        if isinstance(coord, dict):
            coordinates[str(coord.get("CoordinateSystem", "")).upper()] = coord

    geo = coordinates.get("GEO")
    gse = coordinates.get("GSE")
    if not times or geo is None or gse is None:
        raise RuntimeError(f"NASA SSCWeb response for GOES-{sat} lacks time, GEO, or GSE data")

    arrays = {}
    for system, coord in (("geo", geo), ("gse", gse)):
        arrays[system] = {
            key: as_list(coord.get(key))
            for key in ("X", "Y", "Z", "Latitude", "Longitude", "LocalTime")
        }
    radial = as_list(sat_obj.get("RadialLength"))

    count = min(
        len(times),
        *(len(v) for group in arrays.values() for v in group.values() if v),
    )
    if count <= 0:
        raise RuntimeError(f"NASA SSCWeb returned empty coordinate arrays for GOES-{sat}")
    index = count - 1
    stamp = times[index]

    geo_lat = as_float(arrays["geo"]["Latitude"], index)
    geo_lon = as_float(arrays["geo"]["Longitude"], index)
    if geo_lon is not None and geo_lon > 180:
        geo_lon -= 360

    radius = as_float(radial, index)
    if radius is None:
        gx = as_float(arrays["geo"]["X"], index)
        gy = as_float(arrays["geo"]["Y"], index)
        gz = as_float(arrays["geo"]["Z"], index)
        if None not in (gx, gy, gz):
            radius = math.sqrt(gx * gx + gy * gy + gz * gz)

    return {
        "satellite": sat,
        "time_utc": stamp.isoformat().replace("+00:00", "Z"),
        "geo_lat_deg": geo_lat,
        "geo_lon_deg": geo_lon,
        "geo_radius_km": radius,
        "geo_local_time_hours": as_float(arrays["geo"]["LocalTime"], index),
        "gse_x_km": as_float(arrays["gse"]["X"], index),
        "gse_y_km": as_float(arrays["gse"]["Y"], index),
        "gse_z_km": as_float(arrays["gse"]["Z"], index),
        "gse_local_time_hours": as_float(arrays["gse"]["LocalTime"], index),
        "source_file": f"NASA SSCWeb REST · goes{sat}",
        "source_url": request_url,
        "source_day": stamp.strftime("%Y%m%d"),
    }


def main():
    try:
        observatories = get_observatory_ids()
        start = (NOW - timedelta(hours=8)).strftime("%Y%m%dT%H%M%SZ")
        stop = NOW.strftime("%Y%m%dT%H%M%SZ")
        ids = ",".join(observatories[sat] for sat in ("18", "19"))
        url = (
            BASE + "/locations/" + quote(ids, safe=",") + "/"
            + start + "," + stop + "/geo,gse/?resolutionFactor=1"
        )
        response = get_json(url)
        root = unwrap(response)
        result = unwrap(root.get("Result", root)) if isinstance(root, dict) else root
        if not isinstance(result, dict) or result.get("StatusCode") != "SUCCESS":
            raise RuntimeError(f"NASA SSCWeb returned unsuccessful status: {result!r}")

        data = as_list(result.get("Data"))
        by_id = {}
        for entry in data:
            item = unwrap(entry)
            if isinstance(item, dict) and item.get("Id"):
                by_id[str(item["Id"]).lower()] = item

        satellites = {}
        for sat in (18, 19):
            ident = observatories[str(sat)].lower()
            if ident not in by_id:
                raise RuntimeError(f"NASA SSCWeb location response is missing GOES-{sat}")
            satellites[str(sat)] = extract_satellite(by_id[ident], sat, url)

        oldest = min(datetime.fromisoformat(v["time_utc"].replace("Z", "+00:00"))
                     for v in satellites.values())
        if (NOW - oldest).total_seconds() > 2 * 3600:
            raise RuntimeError("NASA SSCWeb returned GOES positions older than two hours")

    except Exception as exc:
        if OUT.exists():
            print(
                "WARNING: NASA SSCWeb GOES ephemeris refresh failed: "
                f"{exc}. Previous snapshot preserved with its original timestamp."
            )
            return
        raise

    output = {
        "generated_at": NOW.isoformat().replace("+00:00", "Z"),
        "source": "NASA SSCWeb REST · GOES-18/19 ephemeris · GEO/GSE",
        "cadence": "PT1M",
        "note": (
            "Poloha GEO a GSE z NASA SSCWeb, přibližně minutové rozlišení. "
            "GEO LT není magnetický místní čas (MLT); služba zde neposkytuje "
            "geomagnetickou šířku."
        ),
        "satellites": satellites,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        sat: {
            "time_utc": row["time_utc"],
            "geo_lat_deg": row["geo_lat_deg"],
            "geo_lon_deg": row["geo_lon_deg"],
            "geo_local_time_hours": row["geo_local_time_hours"],
            "gse_z_km": row["gse_z_km"],
        }
        for sat, row in satellites.items()
    }, ensure_ascii=False, indent=2))
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
