# NASA ACE Level-2 historical ingestion design

Status: design only — no persistent ingestion is enabled.

## Scope

Prepare a later, isolated historical import for the two registered NASA CDAWeb datasets:

| Archive source ID | CDAWeb dataset | Nominal cadence | Initial variable |
|---|---|---:|---|
| `ace-mag-level2` | `AC_H0_MFI` | 16 s | `Magnitude` (nT) |
| `ace-swepam-level2` | `AC_H0_SWE` | 64 s | `Np` (#/cc) |

The selected variable is only the first validation target. A production schema must preserve all accepted variables as separate named parameters with their own units and quality metadata. Never rename ACE observations as NOAA observations and never merge ACE rows into `noaa-mag` or `noaa-wind`.

## Required row contract

Every candidate row must carry:

- `source_id`: exactly one of the ACE registry IDs;
- `provider`: `NASA GSFC SPDF / CDAWeb`;
- `dataset_id`: the exact CDAWeb ID;
- `doi`: the dataset DOI from the source registry;
- `timestamp_utc`: the provider timestamp parsed as timezone-aware UTC, without cadence rounding;
- `parameter` and `value`: the exact parameter name and finite numeric value;
- `units`: the unit declared by live HAPI metadata;
- `cadence_seconds`: registry cadence, checked against actual sample intervals;
- `quality`: original provider quality fields when supplied, plus a local validation status;
- `ingested_at_utc`: importer execution time, distinct from observation time.

Do not synthesize quality flags when CDAWeb does not provide them. Record their absence explicitly.

## Validation and rejection rules

1. Fetch live HAPI `/info` before each retrieval. Require a valid HAPI status, a timezone-bearing Time parameter, requested parameter metadata, units, fill values, and advertised coverage.
2. Reject timestamps without timezone, malformed timestamps, timestamps outside the requested interval, non-finite numbers, declared fill values, and rows with invalid provider quality flags.
3. Preserve duplicate timestamps in the dry-run report. Before any future persistent write, define a deterministic duplicate key (`source_id + dataset_id + parameter + timestamp_utc`) and report conflicting values; never silently overwrite.
4. Check cadence using observed adjacent timestamps. Gaps are reported, not interpolated. Do not compare 16 s or 64 s samples directly with one-minute NOAA cadence.
5. Keep MAG and SWEPAM in separate source namespaces and separate time-series partitions. No cross-source merge, substitution, time shifting, or inferred L1-to-Earth arrival time.
6. Restrict retrieval to the provider-advertised time coverage. A stale `stopDate` is a historical-coverage warning, not a reason to fabricate recent records.

## Dry-run output contract

A future importer must default to read-only mode and emit a machine-readable report containing:

- source and dataset IDs, DOI, requested interval, actual returned interval;
- rows seen, accepted, rejected by reason, duplicates and conflicting duplicates;
- observed cadence distribution and gap count;
- parameter names and units from live metadata;
- earliest/latest accepted timestamps;
- coverage age and explicit `historical_only` / `realtime_eligible` classification;
- confirmation that no archive files were written.

A persistent-write mode must not exist until the dry-run and all tests pass, and should require an explicit opt-in flag. Even then, it may write only to a new ACE-specific directory; never modify existing NOAA series or `latest-status.json`.

## Required tests before implementation

- HAPI metadata parsing, including missing/malformed metadata;
- UTC parsing and preservation of original timestamp precision;
- fill-value, NaN and infinity rejection;
- quality-flag handling without invented flags;
- cadence and gap reporting for 16 s and 64 s data;
- duplicate and conflicting-duplicate detection;
- out-of-coverage and out-of-request-window rejection;
- source isolation (ACE rows cannot enter NOAA series);
- dry-run filesystem test proving no writes to `data/global-archive/timeseries/` or `latest-status.json`;
- regression run of the existing Global Archive CI and X-5 Guardian checks.

## Current gate

The read-only live validation has confirmed sample availability for both datasets, but the latest advertised coverage is historical (MAG through 2026-09-27; SWEPAM through 2024-07-09, as checked on 2026-12-04). Therefore this design does not authorize real-time use or production ingestion. Keep PR #177 in draft until a separately reviewed importer and its tests satisfy this contract.
