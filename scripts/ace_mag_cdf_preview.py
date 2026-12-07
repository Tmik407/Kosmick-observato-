#!/usr/bin/env python3
"""Read-only bounded ACE MAG original-CDF preview; no persistent writes."""
from __future__ import annotations
import datetime as dt, json, math, tempfile, urllib.request
from pathlib import Path
import numpy as np
from cdflib import CDF, cdfepoch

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
                result.add(float(np.asarray(attributes[key]).reshape(-1)[0]))
            except (TypeError, ValueError, IndexError):
                pass
    return result

def validate_records(records):
    start, end = np.datetime64(START.replace("Z", ""), "ms"), np.datetime64(END.replace("Z", ""), "ms")
    accepted = []
    rejected = {"outside_window": 0, "q_flag_nonzero_or_fill": 0, "magnitude_fill_or_nonfinite": 0}
    for row in records:
        epoch = np.datetime64(row["epoch"], "ms")
        if epoch < start or epoch >= end:
            rejected["outside_window"] += 1
            continue
        qflag = row["q_flag"]
        if isinstance(qflag, bool) or not isinstance(qflag, (int, np.integer)) or int(qflag) != 0:
            rejected["q_flag_nonzero_or_fill"] += 1
            continue
        value = row["magnitude"]
        if isinstance(value, bool) or not isinstance(value, (int, float, np.number)):
            rejected["magnitude_fill_or_nonfinite"] += 1
            continue
        value = float(value)
        if not math.isfinite(value) or value <= -1e30 or value == -999.9:
            rejected["magnitude_fill_or_nonfinite"] += 1
            continue
        stamp = np.datetime_as_string(epoch, unit="ms") + "Z"
        accepted.append({"timestamp_utc": stamp, "value": value, "units": "nT",
            "source_id": SOURCE_ID, "dataset_id": DATASET, "dataset_doi": DOI,
            "parameter": "Magnitude", "quality": {"field": "Q_FLAG", "value": 0, "meaning": "good"}})
    accepted.sort(key=lambda x: x["timestamp_utc"])
    grouped = {}
    for item in accepted:
        grouped.setdefault(item["timestamp_utc"], []).append(item["value"])
    duplicates = [{"timestamp_utc": t, "values": v, "kind": "conflict" if len(set(v)) > 1 else "identical_duplicate"}
                  for t, v in grouped.items() if len(v) > 1]
    stamps = [np.datetime64(x["timestamp_utc"].replace("Z", ""), "ms") for x in accepted]
    deltas = np.diff(np.asarray(stamps, dtype="datetime64[ms]")).astype("timedelta64[ms]").astype(int) if len(stamps) > 1 else np.array([], dtype=int)
    cadence_ok = len(accepted) == 5400 and len(grouped) == 5400 and len(deltas) == 5399 and bool(np.all(deltas == CADENCE_MS))
    return {
      "requested_window": {"start_inclusive_utc": START, "end_exclusive_utc": END},
      "source": {"source_id": SOURCE_ID, "provider": "NASA GSFC SPDF / CDAWeb", "dataset_id": DATASET,
        "doi": DOI, "parameter": "Magnitude", "units": "nT", "nominal_cadence_seconds": 16},
      "mode": "read-only original-CDF preview; no persistent writes", "archive_write_enabled": False,
      "records_seen": len(records), "accepted_good_records": len(accepted), "rejected_counts": rejected,
      "unique_accepted_timestamps": len(grouped), "duplicate_groups": duplicates,
      "cadence_validation": {"passed": cadence_ok, "min_ms": int(np.min(deltas)) if len(deltas) else None,
        "median_ms": int(np.median(deltas)) if len(deltas) else None, "max_ms": int(np.max(deltas)) if len(deltas) else None,
        "expected_ms": CADENCE_MS},
      "quality_validation": {"field": "Q_FLAG", "accepted_code": 0,
        "rejected_nonzero_or_fill_count": rejected["q_flag_nonzero_or_fill"],
        "all_accepted_records_good": bool(accepted) and all(x["quality"]["value"] == 0 for x in accepted)},
      "preview_records": accepted[:PREVIEW_LIMIT],
      "status": "preview_passed" if cadence_ok and not duplicates and not any(rejected.values()) else "preview_incomplete_or_rejected_records"
    }

def main():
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
            epochs = np.asarray(cdfepoch.to_datetime(cdf.varget("Epoch")), dtype="datetime64[ms]")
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
