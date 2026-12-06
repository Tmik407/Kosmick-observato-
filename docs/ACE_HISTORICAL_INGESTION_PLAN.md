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
2. Reject timestamps without timezone, malformed timestamps, timestamps outside the requested interval, non-finite numbers, and provider-declared fill values. Apply a provider quality flag as an acceptance/rejection rule only when the exact field and its value semantics are exposed by the selected CDAWeb dataset and confirmed by the corresponding ACE instrument documentation. If the documentation defines a field that HAPI does not expose, record the discrepancy; do not infer, synthesize, or substitute a flag.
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

## Quality-field review (2026-12-06)

The ACE Science Center MAG Level 2 documentation defines `Quality` as an int32 period-quality field: `0` normal data, `1` spacecraft maneuver and subsequent high-nutation period, and `2` bad/missing data (excised and replaced with fill data). It also documents `fraction_good` and `N_vectors` as quality-related context. However, the successful CDAWeb HAPI dry-run on 2026-12-06 discovered no named quality/flag parameters for `AC_H0_MFI`; the current HAPI preview therefore preserves no such raw field. Do not treat this as proof that the MAG product has no quality information. A future adapter may only use `Quality` if CDAWeb exposes the field in live metadata/data or a separately validated provider product supplies it with exact provenance.

The ACE Science Center SWEPAM Level 2 documentation identifies `-9999.9` as a bad/missing data value. The current HAPI metadata for the selected `Np` parameter advertises fill `-1.0E31`; the importer must use the live HAPI `fill` value for HAPI responses and must not apply the documentation sentinel to a differently encoded HAPI stream without an explicit mapping. No separate SWEPAM quality flag was confirmed in the reviewed Level 2 documentation. The current HAPI dry-run likewise discovered no named quality/flag parameter for `AC_H0_SWE`.

See `docs/ACE_QUALITY_FLAGS_REVIEW.md` for source references, observed HAPI behavior, and the decision record.

## SWEPAM completeness review (2026-12-06)

A bounded 24-hour HAPI preview for `AC_H0_SWE` was evaluated separately from MAG. Of 1,350 returned rows, 483 were accepted and 867 matched the live HAPI-declared `Np` fill value. This is 35.78% accepted and 64.22% fill-coded rows in this one-day sample. The longest contiguous fill-coded run contained 685 rows from `2024-07-09T11:48:33Z` through `2024-07-09T23:58:09Z` (43,776 seconds / 12 h 9 min 36 s). The last accepted sample was `2024-07-09T11:47:29Z`, leaving 43,904 seconds (12 h 11 min 44 s) between the last accepted sample and the requested interval end.

This indicates a substantial contiguous data-availability/validity gap in the tested day, not merely scattered invalid samples. The dry-run does not identify why the provider encoded these rows as fill values; no cause (instrument outage, telemetry issue, processing rule, or other) is inferred. No values are interpolated or reconstructed. The overall advertised dataset stop time must not be interpreted as proof that valid measurements exist at every timestamp up to that stop time.

The dry-run now emits a machine-readable `data_completeness` summary with accepted/fill percentages, the longest rejection run, and the trailing interval from the latest accepted sample to the requested end. These are sample-level diagnostics, not a dataset-wide completeness guarantee. See `docs/ACE_SWEPAM_COMPLETENESS_REVIEW.md` for the detailed decision record.

**Gate decision:** do not approve historical SWEPAM import from this single-day evidence. Before any future import proposal, inspect additional bounded windows on different dates, establish whether long fill runs recur, and obtain provider clarification/documentation for the fill-coded intervals. A reproducible read-only diagnostic now selects three 24-hour windows from the live advertised coverage (beginning, midpoint, and end) and is run by the ACE validation workflow. Its output is diagnostic only; it does not persist data. Continue to keep SWEPAM separate and historical-only.

## SWEPAM multi-window diagnostic (2026-12-06)

A live read-only comparison queried three separate 24-hour windows selected from current HAPI coverage (`1998-02-04T00:00:31Z` through `2024-07-09T23:59:13Z`):
- Early 1998: 1/1,350 accepted (0.07%); 1,349 declared-fill rows (99.93%).
- Middle 2011: 0/1,350 in-window rows accepted (0.00%); all 1,350 were declared fill. One additional returned row was outside the requested interval.
- Late 2024: 483/1,350 accepted (35.78%); 867 declared-fill rows (64.22%), with a 685-row fill run lasting 43,776 seconds and a 43,904-second trailing gap.

No duplicate groups or named provider quality/flag parameters were exposed. These three samples show poor validity in all selected windows, but they are sparse diagnostic samples and cannot establish dataset-wide completeness or explain the cause of fill-coded periods. No interpolation or reconstruction is permitted.

The reproducible implementation is `scripts/ace_swepam_completeness_windows.py`; tests and live validation passed in X-5 NASA ACE Level-2 Read-only Validation #63. Global Archive CI #171 and Guardian phase 2 #77 also passed on code commit `3c6c2bacb1276cd73d843c0a65ba69f100b2ba28`. The detailed live measurements are in `docs/ACE_SWEPAM_MULTIWINDOW_REVIEW.md`.

**Updated gate decision:** do not approve historical SWEPAM import. The three windows strengthen the evidence that the sampled portions contain extensive fill-coded periods, but provider clarification and a separately reviewed persistence design remain prerequisites. Keep the source separate and historical-only.

## Current gate

The read-only live validation has confirmed sample availability for both datasets, but the latest advertised coverage is historical (MAG through 2026-09-27; SWEPAM through 2024-07-09, as checked on 2026-12-04). The quality-field review is documentary only and does not authorize new interpretation, real-time use, or production ingestion. Keep PR #177 in draft until a separately reviewed importer and its tests satisfy this contract.
