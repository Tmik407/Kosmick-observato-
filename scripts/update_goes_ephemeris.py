#!/usr/bin/env python3
"""Extract the latest daily GOES-R geographic/GSE ephemeris records from NOAA NCEI."""
from __future__ import annotations
import json, re
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from netCDF4 import Dataset, num2date
import numpy as np

ROOT = "https://data.ngdc.noaa.gov/platforms/solar-space-observing-satellites/goes"
OUT = Path("data/space-weather/goes-ephemeris.json")
NOW = datetime.now(timezone.utc)

def get(url: str, timeout: int = 120) -> bytes:
    req = Request(url, headers={"User-Agent": "Kosmicka-observator-X5/1.0"})
    with urlopen(req, timeout=timeout) as response:
        return response.read()

def latest_file(sat: int) -> tuple[str, str]:
    """Find the newest available daily, yearly, or merged NOAA ephemeris file."""
    from html import unescape

    base = f"{ROOT}/goes{sat}/l2/data/ephe-l2-orb1m/"
    folders = [base, f"{base}{NOW.year:04d}/", f"{base}{NOW.year - 1:04d}/"]
    file_pattern = re.compile(
        r"dn_ephe-l2-orb1m_g" + str(sat) + r"_[A-Za-z0-9_.-]+\.nc",
        re.I,
    )
    candidates = {}
    for folder in folders:
        try:
            html = unescape(get(folder, timeout=45).decode("utf-8", "replace"))
        except Exception as exc:
            print(f"Directory listing unavailable ({folder}): {exc}")
            continue
        if "cloud-access/space-weather-portal" in html:
            raise RuntimeError(
                "NOAA NCEI legacy directory has been replaced by the cloud Space Weather Portal; "
                "the old directory listing is no longer available."
            )
        found = set(file_pattern.findall(html))
        print(f"NOAA listing {folder}: {len(found)} matching GOES-{sat} NetCDF files")
        for filename in found:
            daily = re.search(r"_d(\d{8})_", filename, re.I)
            yearly = re.search(r"_y(\d{4})_", filename, re.I)
            merged = re.search(r"_s\d{8}_e(\d{8})_", filename, re.I)
            if daily:
                day, priority = daily.group(1), 3
            elif merged:
                day, priority = merged.group(1), 2
            elif yearly:
                day, priority = yearly.group(1) + "1231", 1
            else:
                continue
            url = folder + filename
            candidates[url] = (day, priority, url)
    if not candidates:
        raise RuntimeError(f"No supported ephemeris NetCDF file found for GOES-{sat}")
    day, _priority, url = max(candidates.values(), key=lambda item: (item[0], item[1]))
    print(f"GOES-{sat}: selected {url.rsplit('/', 1)[-1]}")
    return day, url

def value(var, index):
    raw = var[index]
    if np.ma.is_masked(raw):
        return None
    try:
        arr = np.asarray(raw, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    arr = [float(x) if np.isfinite(x) and abs(float(x)) < 1e20 else None for x in arr]
    return arr[0] if len(arr) == 1 else arr

def extract(sat: int) -> dict:
    day, url = latest_file(sat)
    raw = get(url)
    with Dataset("inmemory.nc", mode="r", memory=raw) as ds:
        variables = {name.lower(): var for name, var in ds.variables.items()}
        def find(name):
            if name.lower() not in variables:
                raise RuntimeError(f"GOES-{sat}: missing NetCDF variable {name}; available: {list(ds.variables)}")
            return variables[name.lower()]
        epoch = find("time")
        geo = find("geo_llr")
        local_time = find("local_time")
        gse = find("gse_xyz")
        gse_local_time = find("gse_local_time")
        units = getattr(epoch, "units", "")
        if "since" not in units.lower():
            raise RuntimeError(f"GOES-{sat}: unsupported time units {units!r}")
        times = num2date(epoch[:], units=units, calendar=getattr(epoch, "calendar", "standard"),
                         only_use_cftime_datetimes=False, only_use_python_datetimes=True)
        rows = []
        for i, stamp in enumerate(times):
            geo_value, gse_value = value(geo, i), value(gse, i)
            if geo_value is None and gse_value is None:
                continue
            dt = stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp.astimezone(timezone.utc)
            rows.append((dt, geo_value, value(local_time, i), gse_value, value(gse_local_time, i)))
        if not rows:
            raise RuntimeError(f"GOES-{sat}: no valid ephemeris records")
        dt, geo_value, geo_lt, gse_value, gse_lt = max(rows, key=lambda row: row[0])
        geo_value = geo_value if isinstance(geo_value, list) else []
        gse_value = gse_value if isinstance(gse_value, list) else []
        return {
            "satellite": sat,
            "time_utc": dt.isoformat().replace("+00:00", "Z"),
            "geo_lat_deg": geo_value[0] if len(geo_value) > 0 else None,
            "geo_lon_deg": geo_value[1] if len(geo_value) > 1 else None,
            "geo_radius_km": geo_value[2] if len(geo_value) > 2 else None,
            "geo_local_time_hours": geo_lt,
            "gse_x_km": gse_value[0] if len(gse_value) > 0 else None,
            "gse_y_km": gse_value[1] if len(gse_value) > 1 else None,
            "gse_z_km": gse_value[2] if len(gse_value) > 2 else None,
            "gse_local_time_hours": gse_lt,
            "source_file": url.rsplit("/", 1)[-1],
            "source_url": url,
            "source_day": day,
        }

def main():
    try:
        satellites = {"18": extract(18), "19": extract(19)}
    except Exception as exc:
        if OUT.exists():
            print(
                "WARNING: NOAA GOES ephemeris could not be refreshed: "
                f"{exc}. Existing snapshot is preserved with its original timestamp; "
                "the page's stale-data guard must keep it out of current screening."
            )
            return
        raise

    result = {
        "generated_at": NOW.isoformat().replace("+00:00", "Z"),
        "source": "NOAA NCEI GOES-R Level-2 Ephemeris, 1-minute daily files",
        "cadence": "PT1M",
        "note": "Produkt poskytuje GEO a GSE souřadnice a GEO místní čas; neobsahuje MLT ani geomagnetickou šířku.",
        "satellites": satellites,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: {"time": v["time_utc"], "geo_local_time": v["geo_local_time_hours"],
                          "geo_llr": [v["geo_lat_deg"], v["geo_lon_deg"], v["geo_radius_km"]]}
                      for k, v in result["satellites"].items()}, indent=2))
    print(f"Wrote {OUT}")

if __name__ == "__main__":
    main()
