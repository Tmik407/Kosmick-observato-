# NASA ACE MAG – bounded historical import proposal (design only)

Date: 2026-12-07  
Repository branch: `feature/ace-level2-source-registry`  
Related PR: #177 – keep open as Draft  
Status: **proposal only; no import execution and no persistent writes approved**

## 1. Purpose and scope

Define a safe, limited first pilot for NASA ACE MAG Level-2 historical data. This document does not enable ingestion. It defines what a later, separately approved implementation would be allowed to do.

In scope:
- Provider: NASA GSFC SPDF / CDAWeb HAPI.
- Source ID: `ace-mag-level2`.
- Dataset: `AC_H0_MFI`.
- Measurement: `Magnitude`, unit `nT`.
- Nominal cadence: 16 seconds.
- Historical-only data; not a real-time feed.

Out of scope:
- ACE SWEPAM (`AC_H0_SWE`) – remains blocked.
- NOAA data, cross-source merging, source substitution, or derived comparisons.
- Production collectors, schedules, dashboards, public pages, or changes to the weather page.
- Any write to `data/global-archive/timeseries/` or `data/global-archive/latest-status.json`.

## 2. Proposed pilot window

If all pre-import gates below are met and the project owner later approves implementation, begin with exactly one already-diagnosed 24-hour window:

- Start: `2026-09-26T23:59:48Z`
- End: `2026-09-27T23:59:48Z`
- Expected nominal samples: approximately 5,400 at 16-second cadence.
- Prior read-only diagnostic: 5,400 rows seen, 5,400 accepted; no duplicate timestamp groups and no intervals above 1.5× nominal cadence.

This historical sample is a pilot candidate, not a promise that a future fetch will return the same data. The live provider metadata, exact returned interval, header, fill declaration, and row counts must be captured again at execution time. Do not silently widen or shift the interval.

## 3. Mandatory pre-import gates

The pilot must not proceed to persistence until every gate is evidenced:

1. **Quality semantics:** review authoritative ACE MAG Level-2 documentation for `Quality`, `fraction_good`, and `N_vectors`; determine which fields are actually present in the selected CDAWeb product and what their documented meanings are. HAPI's lack of a named quality parameter is not proof that quality metadata does not exist.
2. **Metadata snapshot:** save the exact live `/info?id=AC_H0_MFI` response or a provenance-safe snapshot; confirm variable name, units, fill value, time coverage, and time encoding.
3. **Coordinate semantics:** confirm which product variable is being used and whether it is scalar magnitude or a coordinate component. Never mix GSE/GSM components or label a scalar magnitude as a vector component.
4. **Dry-run:** repeat the exact 24-hour query read-only and report rows seen, accepted, rejected by reason, cadence distribution, duplicates, out-of-window rows, and quality-field exposure.
5. **Isolation:** prove every record is tagged `ace-mag-level2` and `AC_H0_MFI`; no NOAA namespace or target is referenced.
6. **Idempotency/conflicts:** pass the tests in section 7, including replay of identical input and conflicting values at the same identity key.
7. **Approval:** obtain explicit project-owner approval for the specific pilot interval and target. This document alone is not that approval.

If quality semantics remain unresolved, the pilot may continue as read-only diagnostics and in-memory preview only. It must not be persisted.

## 4. Proposed normalized record contract

The proposed record is an envelope around the raw provider observation. It must preserve the provider's original timestamp and value without interpolation or transformation.

Required fields:
- `source_id`: fixed `ace-mag-level2`
- `provider`: `NASA GSFC SPDF / CDAWeb`
- `dataset_id`: fixed `AC_H0_MFI`
- `dataset_doi`: `https://doi.org/10.48322/e0dc-0h53`
- `parameter`: exact live provider variable name; expected `Magnitude`
- `value`: finite numeric provider value
- `units`: exact live provider unit; expected `nT`
- `timestamp_utc`: provider timestamp normalized to ISO-8601 UTC without changing the instant
- `nominal_cadence_seconds`: 16
- `retrieved_at_utc`: retrieval timestamp
- `query_start_utc`, `query_end_utc`: exact requested bounds
- `provider_metadata_fingerprint`: stable hash of the captured metadata relevant to parsing
- `quality`: raw provider quality fields, if supplied; documented interpretation/version; otherwise explicit `not_exposed_by_hapi` plus unresolved-review state
- `ingest_contract_version`: version of this record contract
- `parser_version`: source parser version

Do not invent quality flags or assign a quality pass/fail meaning until the official documentation is reviewed. Preserve unknown fields as unknown; do not convert absence into a positive quality assertion.

## 5. Identity, idempotency, and duplicate policy

Proposed deterministic observation identity:

`SHA256(source_id | dataset_id | parameter | timestamp_utc)`

- The key deliberately excludes the measured value, so a changed value for the same observation identity is detected as a conflict rather than silently stored as a second observation.
- Exact replay with the same key and same normalized value/provenance is an idempotent no-op in a future persistence implementation.
- Same key with a different value, unit, or incompatible metadata fingerprint is a hard conflict requiring quarantine and review; never overwrite silently.
- Duplicate timestamps within one fetched batch are reported. Do not deduplicate by keeping an arbitrary first/last row.
- Source ID is part of the key, ensuring NASA and NOAA observations cannot collide or merge.

## 6. Proposed execution boundaries

A later approved implementation must be split into explicit phases:

A. Read-only metadata snapshot  
B. Read-only bounded CSV retrieval  
C. Parse and validate in memory  
D. Generate a machine-readable dry-run report and proposed record sample  
E. Human review of report and quality gate  
F. Persistent write only after separate explicit approval

Until phase F is separately approved, enforce:
- `archive_write_enabled: false`
- no filesystem writes for data rows
- no changes to protected production paths
- no workflow schedules or production collectors
- no merge/deployment

A future persistent target must be a dedicated NASA ACE historical namespace, not the NOAA operational time-series namespace. Its exact path and retention policy are intentionally not selected here.

## 7. Required automated tests

| Test | Expected result |
|---|---|
| Source identity | Reject unknown source IDs and any NASA-to-NOAA relabel |
| Dataset/parameter | Accept only registered `AC_H0_MFI` and the live-confirmed parameter |
| Units | Reject missing or unexpected units |
| Timestamp | Reject timezone-naive, malformed, or out-of-window timestamps |
| UTC normalization | Equivalent timezone representations normalize to the same UTC instant |
| Numeric value | Reject non-numeric, NaN, infinity, and provider-declared fill values |
| Cadence | Report intervals; flag duplicates and gaps above 1.5× 16 s; never synthesize samples |
| Quality metadata | Preserve raw provider fields; do not invent or reinterpret undocumented flags |
| Idempotency | Identical replay produces the same observation key and no duplicate |
| Conflict | Same key with changed value/unit/metadata is quarantined, not overwritten |
| Source isolation | NASA and NOAA records remain distinct even at identical timestamps |
| Provenance | Reject records missing DOI, retrieval time, query bounds, metadata fingerprint, or parser/contract version |
| Write boundary | Dry-run must prove `archive_write_enabled: false` and leave protected paths unchanged |
| Scope boundary | Reject requests outside the approved exact pilot interval |

All tests must pass before any future request for persistence is presented for approval.

## 8. Acceptance report for the pilot

A future pilot report must include:
- exact query and retrieval times;
- metadata fingerprint and dataset DOI;
- rows seen / accepted / rejected by reason;
- first and last accepted timestamps;
- cadence min/median/max and gaps over threshold;
- duplicate and conflict counts;
- quality metadata availability and documented interpretation;
- dry-run record count and sample;
- source-isolation and protected-path checks;
- workflow run URL and commit SHA.

A successful read-only pilot is not itself authorization for a wider historical import.

## 9. Current decision

**Proceed with design and test planning only. Do not implement persistent ingestion yet.**

The twelve-window MAG diagnostic (64,800/64,800 accepted) supports further bounded review but is not a full-coverage audit. Quality-field semantics remain a required gate. SWEPAM remains blocked. PR #177 remains Draft. No production write, merge, or deployment is included in this proposal.
