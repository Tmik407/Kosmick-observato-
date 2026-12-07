#!/usr/bin/env python3
"""Read-only bounded ACE MAG original-CDF preview; no persistent writes."""
from __future__ import annotations
import datetime as dt, json, math, tempfile, urllib.request
from pathlib import Path

DATASET = "AC_H0_MFI"
SOURCE_ID = "ace-mag-level2"
DOI = "https://doi.org/10.48322/e0dc-0h53"
START = "2026-09-26T23:59:48Z"
END = "2026-09-27T23:59:48Z"  # exclusive
START_CDA, END_CDA = "20260926T235948Z", "20260927T235948Z"
CADENCE_MS = 16000
PREVIEW_LIMIT = 5

def request(url, limit=16 * 1024 * 1024):
    req = urllib.request.Request(url, headers={"User-Agent": "X5-ACE-MAG-CDF-PREVIEW/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as response:
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("CDAWeb response exceeds safety limit")
    return raw

def fill_values(attributes):
    result = set()
    for key in ("FILLVAL", "PAD"):
        if key in attributes:
            try:
                value = attributes[key]
                if hasattr(value, "reshape"):
                    value = value.reshape(-1)[0]
                elif isinstance(value, (list, tuple)):
                    value = value[0]
                result.add(float(value))
            except (TypeError, ValueError, IndexError):
                pass
    return result

def parse_time(value):
    if hasattr(value, "isoformat"):
        value = value.isoformat()
    parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)

def validate_records(records):
    start, end = parse_time(START), parse_time(END)
    accepted = []
    rejected = {"outside_window": 0, "q_flag_nonzero_or_fill": 0, "magnitude_fill_or_nonfinite": 0}
    for row in records:
        epoch = parse_time(row["epoch"])
        if epoch < start or epoch >= end:
            rejected["outside_window"] += 1
            continue
        qflag = row["q_flag"]
        if isinstance(qflag, bool) or not isinstance(qflag, int) or qflag != 0:
            rejected["q_flag_nonzero_or_fill"] += 1
            continue
        value = row["magnitude"]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            rejected["magnitude_fill_or_nonfinite"] += 1
            continue
        value = float(value)
        if not math.isfinite(value) or value <= -1e30 or value == -999.9:
            rejected["magnitude_fill_or_nonfinite"] += 1
            continue
        stamp = epoch.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        accepted.append({"timestamp_utc": stamp, "value": value, "units": "nT",
            "source_id": SOURCE_ID, "dataset_id": DATASET, "dataset_doi": DOI,
            "parameter": "Magnitude", "quality": {"field": "Q_FLAG", "value": 0, "meaning": "good"}})
    accepted.sort(key=lambda x: x["timestamp_utc"])
    grouped = {}
    for item in accepted:
        grouped.setdefault(item["timestamp_utc"], []).append(item["value"])
    duplicates = [{"timestamp_utc": t, "values": v, "kind": "conflict" if len(set(v)) > 1 else "identical_duplicate"}
                  for t, v in grouped.items() if len(v) > 1]
    stamps = [parse_time(x["timestamp_utc"]) for x in accepted]
    deltas = [int((b - a).total_seconds() * 1000) for a, b in zip(stamps, stamps[1:])]
    cadence_ok = len(accepted) == 5400 and len(grouped) == 5400 and len(deltas) == 5399 and all(x == CADENCE_MS for x in deltas)
    return {
      "requested_window": {"start_inclusive_utc": START, "end_exclusive_utc": END},
      "source": {"source_id": SOURCE_ID, "provider": "NASA GSFC SPDF / CDAWeb", "dataset_id": DATASET,
        "doi": DOI, "parameter": "Magnitude", "units": "nT", "nominal_cadence_seconds": 16},
      "mode": "read-only original-CDF preview; no persistent writes", "archive_write_enabled": False,
      "records_seen": len(records), "accepted_good_records": len(accepted), "rejected_counts": rejected,
      "unique_accepted_timestamps": len(grouped), "duplicate_groups": duplicates,
      "cadence_validation": {"passed": cadence_ok, "min_ms": min(deltas) if deltas else None,
        "median_ms": sorted(deltas)[len(deltas)//2] if deltas else None, "max_ms": max(deltas) if deltas else None,
        "expected_ms": CADENCE_MS},
      "quality_validation": {"field": "Q_FLAG", "accepted_code": 0,
        "rejected_nonzero_or_fill_count": rejected["q_flag_nonzero_or_fill"],
        "all_accepted_records_good": bool(accepted) and all(x["quality"]["value"] == 0 for x in accepted)},
      "preview_records": accepted[:PREVIEW_LIMIT],
      "status": "preview_passed" if cadence_ok and not duplicates and rejected["q_flag_nonzero_or_fill"] == 0 and rejected["magnitude_fill_or_nonfinite"] == 0 else "preview_incomplete_or_rejected_records"
    }

def main():
    import numpy as np
    from cdflib import CDF, cdfepoch
    base = f"https://cdaweb.gsfc.nasa.gov/WS/cdasr/1/dataviews/sp_phys/datasets/{DATASET}"
    metadata = json.loads(request(f"{base}/orig_data/{START_CDA},{END_CDA}"))
    urls = [x["Name"] for x in metadata.get("FileDescription", []) if isinstance(x.get("Name"), str) and x["Name"].startswith("https://")]
    if not urls:
        raise RuntimeError("CDAWeb returned no original CDF URLs")
    rows, files = [], []
    with tempfile.TemporaryDirectory(prefix="x5-ace-mag-preview-") as tmp:
        for i, url in enumerate(urls):
            raw = request(url, 8 * 1024 * 1024)
            path = Path(tmp) / f"ace_mag_{i}.cdf"
            path.write_bytes(raw)
            cdf = CDF(str(path))
            info = cdf.cdf_info()
            variables = set(info.zVariables or []) | set(info.rVariables or [])
            required = {"Epoch", "Magnitude", "Q_FLAG"}
            if not required.issubset(variables):
                raise RuntimeError(f"Missing CDF variables: {sorted(required - variables)}")
            epochs = list(cdfepoch.to_datetime(cdf.varget("Epoch")) )
            mags, flags = np.asarray(cdf.varget("Magnitude")).reshape(-1), np.asarray(cdf.varget("Q_FLAG")).reshape(-1)
            if not (len(epochs) == len(mags) == len(flags)):
                raise RuntimeError("Epoch/Magnitude/Q_FLAG record counts do not align")
            mfills, qfills = fill_values(cdf.varattsget("Magnitude")), fill_values(cdf.varattsget("Q_FLAG"))
            for epoch, mag, flag in zip(epochs, mags, flags):
                q = int(flag) if np.isfinite(flag) else -2147483648
                m = float(mag)
                if q in qfills: q = -2147483648
                if m in mfills: m = -1.0e31
                rows.append({"epoch": epoch, "magnitude": m, "q_flag": q})
            files.append({"file_url": url, "downloaded_bytes": len(raw), "records": len(epochs),
                "variables": sorted(variables), "magnitude_fill_values_from_cdf": sorted(mfills),
                "q_flag_fill_values_from_cdf": sorted(qfills)})
    result = validate_records(rows)
    result["retrieved_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")
    result["provider_files"] = files
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["status"] == "preview_passed" else 1

if __name__ == "__main__":
    raise SystemExit(main())
