#!/usr/bin/env python3
"""Fetch the newest NOAA GOES-19 SUVI L2 coronal-hole boundary product."""
import json
import re
import time
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

import boto3
import numpy as np
from botocore import UNSIGNED
from botocore.config import Config
from netCDF4 import Dataset

LEGACY_BASE = "https://data.ngdc.noaa.gov/platforms/solar-space-observing-satellites/goes/goes19/l2/data/suvi-l2-chbnd/"
S3_ENDPOINT = "https://archive.data.noaa.gov"
S3_BUCKET = "satellite-spaceweather"
S3_ROOTS = ("GOES-R/",)
OUT = Path("coronal-hole-history.json")


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.hrefs.append(href)


def legacy_listing(url):
    candidates = [url, url + ("?C=N;O=D" if "?" not in url else "&C=N;O=D")]
    last_error = None
    for candidate in candidates:
        for attempt in range(2):
            try:
                req = urllib.request.Request(candidate, headers={
                    "User-Agent": "Mozilla/5.0 (compatible; Kosmicka-Observator-X5/1.0)",
                    "Accept": "text/html,application/xhtml+xml"
                })
                with urllib.request.urlopen(req, timeout=30) as response:
                    final_url = response.geturl()
                    html = response.read().decode("utf-8", "replace")
                parser = Links()
                parser.feed(html)
                hrefs = [h for h in parser.hrefs if h and not h.rstrip("/").endswith("..")]
                if hrefs:
                    return hrefs
                if "space-weather-portal" in final_url or "enable JavaScript" in html:
                    last_error = "legacy NOAA directory redirects to SPOT"
                else:
                    last_error = "legacy NOAA directory contains no links"
            except Exception as exc:
                last_error = str(exc)
            if attempt == 0:
                time.sleep(1)
    raise RuntimeError(f"Legacy NOAA SUVI listing unavailable: {last_error}")


def newest_legacy_product():
    years = sorted([x.strip("/") for x in legacy_listing(LEGACY_BASE)
                    if re.fullmatch(r"20\d{2}/?", x)], reverse=True)
    for year in years:
        year_url = LEGACY_BASE + year + "/"
        months = sorted([x.strip("/") for x in legacy_listing(year_url)
                         if re.fullmatch(r"\d{2}/?", x)], reverse=True)
        for month in months:
            month_url = year_url + month + "/"
            days = sorted([x.strip("/") for x in legacy_listing(month_url)
                           if re.fullmatch(r"\d{2}/?", x)], reverse=True)
            for day in days:
                day_url = month_url + day + "/"
                files = sorted(x for x in legacy_listing(day_url)
                               if x.endswith(".nc") and "_s" in x)
                if files:
                    return day_url + files[-1], files[-1], None
    raise RuntimeError("No NetCDF products found in legacy NOAA SUVI archive")


def s3_client():
    return boto3.client(
        "s3",
        endpoint_url=S3_ENDPOINT,
        region_name="us-east-1",
        config=Config(
            signature_version=UNSIGNED,
            s3={"addressing_style": "path"},
            connect_timeout=10,
            read_timeout=20,
            retries={"max_attempts": 2, "mode": "standard"}
        )
    )


def list_level(client, prefix):
    response = client.list_objects_v2(
        Bucket=S3_BUCKET, Prefix=prefix, Delimiter="/", MaxKeys=1000
    )
    files = [item["Key"] for item in response.get("Contents", [])]
    folders = [item["Prefix"] for item in response.get("CommonPrefixes", [])]
    return files, folders


def newest_spot_product():
    """Read only the documented GOES-19 SUVI CHBND prefix; avoid crawling other products."""
    client = s3_client()
    root = "GOES-R/GOES-19/SUVI/suvi-l2-chbnd/"

    def folders(prefix):
        _, children = list_level(client, prefix)
        return sorted(children, reverse=True)

    def numeric_folders(prefix, pattern):
        values = [item for item in folders(prefix)
                  if re.fullmatch(pattern, item.rstrip("/").rsplit("/", 1)[-1])]
        return values

    years = numeric_folders(root, r"20\d{2}")
    if not years:
        raise RuntimeError(f"No year folders found under NOAA SUVI CHBND prefix {root}")
    checked_days = 0

    for year_prefix in years:
        months = numeric_folders(year_prefix, r"\d{2}")
        for month_prefix in months:
            days = numeric_folders(month_prefix, r"\d{2}")
            for day_prefix in days:
                checked_days += 1
                response = client.list_objects_v2(
                    Bucket=S3_BUCKET, Prefix=day_prefix, MaxKeys=1000
                )
                matches = []
                for item in response.get("Contents", []):
                    key = item["Key"]
                    name = key.rsplit("/", 1)[-1].lower()
                    if (name.endswith(".nc") and "chbnd" in name
                            and ("g19" in name or "goes-19" in name)):
                        matches.append(key)

                if matches:
                    def product_time(key):
                        match = re.search(r"_s(\d{8}T\d{6})Z", key)
                        return match.group(1) if match else key

                    key = max(matches, key=product_time)
                    filename = key.rsplit("/", 1)[-1]
                    url = f"{S3_ENDPOINT}/{S3_BUCKET}/{key}"
                    print(
                        f"NOAA SUVI CHBND located directly: {key}; "
                        f"checked {checked_days} date folders",
                        flush=True
                    )
                    return url, filename, key, client

    raise RuntimeError(
        f"No GOES-19 SUVI CHBND NetCDF found under {root}; "
        f"checked {checked_days} date folders"
    )

def newest_product():
    try:
        url, filename, key, client = newest_spot_product()
        print(f"Using NOAA SPOT S3 product: s3://{S3_BUCKET}/{key}", flush=True)
        return url, filename, ("s3", key, client)
    except Exception as spot_error:
        print(f"SPOT S3 discovery failed: {spot_error}", flush=True)
        try:
            url, filename, key = newest_legacy_product()
            print("Using legacy NOAA SUVI archive as fallback", flush=True)
            return url, filename, ("http", key, None)
        except Exception as legacy_error:
            raise RuntimeError(
                f"NOAA SUVI sources unavailable. SPOT: {spot_error}; legacy: {legacy_error}"
            ) from legacy_error


def scalar(ds, name, default=None):
    if name not in ds.variables:
        return default
    values = np.ma.asarray(ds.variables[name][:]).filled(np.nan)
    if values.size == 0:
        return default
    value = np.asarray(values).reshape(-1)[0]
    value = value.item() if hasattr(value, "item") else value
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else value


def arr(ds, name):
    if name not in ds.variables:
        return []
    values = np.ma.asarray(ds.variables[name][:]).filled(np.nan)
    return np.asarray(values).tolist()


def parse_file(url, filename, source):
    local = Path("/tmp/suvi-chbnd.nc")
    kind, key, client = source
    if kind == "s3":
        response = client.get_object(Bucket=S3_BUCKET, Key=key)
        local.write_bytes(response["Body"].read())
    else:
        request = urllib.request.Request(url, headers={
            "User-Agent": "Kosmicka-Observator-X5/1.0"
        })
        with urllib.request.urlopen(request, timeout=60) as response:
            local.write_bytes(response.read())

    with Dataset(local) as ds:
        count = int(scalar(ds, "num_chbnd", 0) or 0)
        areas = np.asarray(arr(ds, "chbnd_area"), dtype=float).reshape(-1).tolist()
        extent = np.asarray(arr(ds, "chbnd_extent_hg"), dtype=float)
        extent = extent.reshape((-1, 4)).tolist() if extent.size else []
        # NOAA stores each boundary as (time, feature_number, vertex, lon/lat).
        # Preserve the actual Heliographic Stonyhurst polygon vertices.
        boundary_raw = np.ma.asarray(ds.variables["chbnd_loc_hg"][:]).filled(np.nan) if "chbnd_loc_hg" in ds.variables else np.asarray([])
        if boundary_raw.ndim == 4:
            boundary_raw = boundary_raw[0]
        elif boundary_raw.ndim != 3:
            boundary_raw = np.asarray([])
        degraded = scalar(ds, "degraded_status", "unknown")
        raw_time = scalar(ds, "time", None)
        observed = None
        if raw_time is not None and np.isfinite(float(raw_time)):
            from datetime import timedelta
            observed = (
                datetime(2000, 1, 1, 12, tzinfo=timezone.utc)
                + timedelta(seconds=float(raw_time))
            ).isoformat().replace("+00:00", "Z")

        holes = []
        for index in range(count):
            bounds = extent[index] if index < len(extent) else [None] * 4
            area = areas[index] if index < len(areas) else None
            polygon = []
            if index < len(boundary_raw):
                for vertex in np.asarray(boundary_raw[index], dtype=float):
                    if len(vertex) < 2:
                        continue
                    lon, lat = float(vertex[0]), float(vertex[1])
                    if not np.isfinite(lon) or not np.isfinite(lat):
                        continue
                    if lon <= -9998 or lat <= -9998:
                        continue
                    polygon.append({"lon_deg": lon, "lat_deg": lat})

            def finite(value):
                return float(value) if value is not None and np.isfinite(float(value)) else None

            holes.append({
                "id": index + 1,
                "area_px2": finite(area),
                "north_deg": finite(bounds[0]),
                "south_deg": finite(bounds[1]),
                "east_deg": finite(bounds[2]),
                "west_deg": finite(bounds[3]),
                "boundary_hgs": polygon
            })

        return {
            "source": "NOAA GOES-19 SUVI L2 CHBND",
            "product": filename,
            "url": url,
            "archive": "NOAA SPOT S3" if kind == "s3" else "NOAA legacy archive",
            "observed_utc": observed,
            "retrieved_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "num_coronal_holes": count,
            "degraded_status": degraded,
            "holes": holes
        }


def main():
    url, filename, source = newest_product()
    current = parse_file(url, filename, source)
    try:
        old = json.loads(OUT.read_text(encoding="utf-8"))
    except Exception:
        old = {"rows": []}

    rows = old.get("rows", [])
    previous_latest = old.get("latest", {}) if isinstance(old, dict) else {}
    previous_time = previous_latest.get("observed_utc")
    current_time = current.get("observed_utc")
    if previous_time and current_time and current_time < previous_time:
        raise RuntimeError(
            f"Refusing archive rollback: fetched {filename} observed at "
            f"{current_time}, older than archived {previous_time}"
        )
    existing_index = next(
        (index for index, row in enumerate(rows) if row.get("product") == filename),
        None
    )
    if existing_index is None:
        rows.append(current)
    else:
        # Refresh the same product so newly extracted polygon vertices are added
        # without duplicating or discarding its historical record.
        rows[existing_index] = current
    rows = rows[-180:]
    events = old.get("events", []) if isinstance(old, dict) else []
    payload = {
        "source": "NOAA NCEI GOES-19 SUVI Level 2 Coronal Hole Boundaries",
        "updated_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "latest": current,
        "rows": rows,
        "events": events
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"NOAA product {filename}: {current['num_coronal_holes']} holes; "
        f"degraded_status={current['degraded_status']}"
    )


if __name__ == "__main__":
    main()
