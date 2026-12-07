# NASA ACE MAG Level-2 – twelve-window review

Review timestamp: 2026-12-07 09:38:04 UTC  
Provider: NASA GSFC SPDF / CDAWeb HAPI  
Dataset: `AC_H0_MFI`  
Parameter: `Magnitude` (nT)  
Nominal cadence: 16 seconds  
Advertised coverage: 1997-09-02 00:00:12 UTC – 2026-09-27 23:59:48 UTC  
Workflow: [X-5 NASA ACE Level-2 Read-only Validation #75](https://github.com/Tmik407/Kosmick-observato-/actions/runs/47791919076)

## Method

The read-only diagnostic selected twelve evenly distributed, non-overlapping 24-hour windows, including the first and final advertised day. Each window was queried independently from CDAWeb HAPI. The provider-declared fill value and non-finite/non-numeric values are rejected by the shared preview logic. Cadence, duplicates, quality-parameter discovery, and rejection summaries are recorded. No interpolation, reconstruction, timestamp shifting, or archive writes are performed.

## Results

All twelve windows returned 5,400 rows and accepted all 5,400 numeric `Magnitude` observations (100.00% accepted in each window).

| Window | Start UTC | Accepted / seen | Completeness |
|---|---|---:|---:|
| 01 | 1997-09-02 00:00:12 | 5,400 / 5,400 | 100.00% |
| 02 | 2000-04-24 04:21:58.909091 | 5,400 / 5,400 | 100.00% |
| 03 | 2002-12-15 08:43:45.818182 | 5,400 / 5,400 | 100.00% |
| 04 | 2005-08-06 13:05:32.727273 | 5,400 / 5,400 | 100.00% |
| 05 | 2008-03-28 17:27:19.636364 | 5,400 / 5,400 | 100.00% |
| 06 | 2010-11-18 21:49:06.545455 | 5,400 / 5,400 | 100.00% |
| 07 | 2013-07-11 02:10:53.454545 | 5,400 / 5,400 | 100.00% |
| 08 | 2016-03-02 06:32:40.363636 | 5,400 / 5,400 | 100.00% |
| 09 | 2018-10-23 10:54:27.272727 | 5,400 / 5,400 | 100.00% |
| 10 | 2021-06-14 15:16:14.181818 | 5,400 / 5,400 | 100.00% |
| 11 | 2024-02-04 19:38:01.090909 | 5,400 / 5,400 | 100.00% |
| 12 | 2026-09-26 23:59:48 | 5,400 / 5,400 | 100.00% |

Across the twelve samples: 64,800 rows seen, 64,800 accepted, zero rejected, zero duplicate timestamp groups, and zero intervals above 1.5 times the nominal cadence. Every window reported a 16-second median, minimum, and maximum interval.

## Quality-field limitation

The selected HAPI metadata did not expose a named quality/flag parameter for this MAG query. This does not establish that the underlying instrument product has no quality information. Product documentation and the quality-field review remain prerequisites before any persistence decision.

## Interpretation and gate

The twelve sampled days are distributed across almost the entire advertised 29-year interval and all have complete, regular samples. This is strong evidence for the sampled windows only; it is not a census of every day or a statistically representative estimate of full-dataset completeness.

**Decision:** MAG may proceed to a separate design review for a bounded, historical-only import proposal, but is not yet approved for persistent ingestion. That review must define quality handling, duplicate/idempotency behavior, source isolation, provenance, and explicit limits. SWEPAM remains blocked from import due to extensive fill-coded intervals and unresolved provider interpretation.

## Safety and CI

- Workflow run #75 completed successfully.
- Python syntax compilation passed.
- All 26 ACE unit tests passed.
- Live CDAWeb validation, historical dry-run, SWEPAM diagnostics, and this twelve-window MAG diagnostic completed without errors.
- The protected-path check passed; no changes were made to `data/global-archive/timeseries/` or `data/global-archive/latest-status.json`.
- `archive_write_enabled: false`; no persistent staging or production archive writes occurred.
- PR #177 remains open as draft; no merge or deployment was performed.
