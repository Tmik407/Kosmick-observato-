#!/usr/bin/env python3
"""Retrieve GOES-18/19 position context from NASA SSCWeb."""
from __future__ import annotations
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from urllib.request import Request, urlopen

BASE = "https://sscweb.gsfc.nasa.gov/WS/sscr/2"
OUT = "data/space-weather/goes-ephemeris.json"
NOW = datetime.now(timezone.utc)

def get_json(url: str):
    req = Request(url, headers={
        "User-Agent": "Kosmicka-observator-X5/1.0",
        "Accept": "application/json",
    })
    with urlopen(req, timeout=90) as response:
        return json.loads(response.read().decode("utf-8"))

def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)

def obs_fields(obj):
    lower = {str(k).lower(): v for k, v in obj.items()}
    ident = next((lower[k] for k in ("id", "observatoryid", "observatory_id") if k in lower), None)
    name = next((lower[k] for k in ("name", "observatoryname", "observatory_name") if k in lower), None)
    return ident, name

def locate_observatory(payload, sat):
    matches = []
    for obj in walk(payload):
        ident, name = obs_fields(obj)
        if ident is None and name is None:
            continue
        label = " ".join(str(x) for x in (ident, name) if x is not None).lower()
        compact = label.replace("-", "").replace("_", "").replace(" ", "")
        if f"goes{sat}" in compact or f"goes-{sat}" in label or f"goes {sat}" in label:
            matches.append((ident, name, obj))
    print(f"GOES-{sat} observatory matches: {json.dumps(matches[:5], ensure_ascii=False)[:1800]}")
    if not matches:
        raise RuntimeError(f"NASA SSCWeb does not list GOES-{sat} in its observatory catalog")
    ident = matches[0][0]
    if not ident:
        raise RuntimeError(f"NASA SSCWeb GOES-{sat} entry has no identifier")
    return str(ident)

def main():
    catalog = get_json(BASE + "/observatories")
    print("SSCWeb catalog top-level:", list(catalog) if isinstance(catalog, dict) else type(catalog).__name__)
    ids = {sat: locate_observatory(catalog, sat) for sat in (18, 19)}
    start = (NOW - timedelta(hours=6)).strftime("%Y%m%dT%H%M%SZ")
    stop = NOW.strftime("%Y%m%dT%H%M%SZ")
    path = "/locations/" + quote(",".join(ids.values()), safe=",") + "/" + start + "," + stop + "/geo,gse/"
    url = BASE + path + "?resolutionFactor=1"
    result = get_json(url)
    print("SSCWeb location response keys:", list(result) if isinstance(result, dict) else type(result).__name__)
    print("SSCWeb response sample:", json.dumps(result, ensure_ascii=False)[:7000])
    raise RuntimeError("SSCWeb diagnostic completed; parser and data schema need verification before publishing.")
if __name__ == "__main__":
    main()
