# NASA ACE SWEPAM Level-2 completeness review

Review date: 2026-12-06  
Dataset: `AC_H0_SWE`  
Source ID: `ace-swepam-level2`  
Parameter: `Np`  
Mode: live CDAWeb HAPI bounded dry-run; read-only; no persistent writes.

## Tested interval and results

Requested interval (inclusive): `2024-07-08T23:59:13Z` to `2024-07-09T23:59:13Z`.

| Metric | Result |
|---|---:|
| Rows returned | 1,350 |
| Accepted finite Np values | 483 |
| Rows matching live HAPI fill value | 867 |
| Accepted share | 35.78% |
| Fill-coded share | 64.22% |
| First accepted timestamp | 2024-07-08T23:59:13Z |
| Last accepted timestamp | 2024-07-09T11:47:29Z |
| Longest contiguous fill run | 685 rows |
| Longest fill-run interval | 2024-07-09T11:48:33Z – 2024-07-09T23:58:09Z |
| Longest fill-run duration | 43,776 s (12 h 9 min 36 s) |
| Last accepted to requested end | 43,904 s (12 h 11 min 44 s) |

The HAPI metadata declared `-1.0E31` as the fill value for the selected `Np` parameter. Rejections above are based on that live HAPI declaration, not on an assumed flag interpretation.

## Interpretation

The tested day contains a major contiguous interval of fill-coded rows beginning immediately after the final accepted observation. The accepted fraction is low (35.78%) and most of the requested day's rows are not usable numeric measurements in this HAPI response.

This result does **not** establish why the values are fill-coded. The current evidence cannot distinguish an instrument/telemetry outage, data-processing policy, product limitation, or another provider-side cause. The result also does not establish that the same pattern occurs across all SWEPAM history. One day is a diagnostic sample, not a dataset-wide completeness estimate.

The provider's advertised stop time (`2024-07-09T23:59:13Z`) describes the dataset's advertised temporal coverage; it is not evidence that every timestamp near that endpoint contains a valid measurement. No values have been interpolated, reconstructed, or treated as zero.

## Quality-field limitations

The current HAPI metadata exposed no named quality/flag parameter for `AC_H0_SWE`. The preview therefore has no provider quality field to interpret. Fill-value rejection is a data-availability check, not a substitute for an instrument quality flag.

## Import decision

**Do not authorize a historical SWEPAM import based on this evidence.**

Before reconsidering:
1. Run separate read-only 24-hour previews on multiple dates distributed across the advertised history (early, middle, and late periods).
2. Compare accepted fractions, longest fill runs, and trailing gaps across those windows.
3. Seek provider documentation or clarification about the long fill-coded intervals.
4. Keep every result under `ace-swepam-level2`; do not merge with MAG or NOAA.
5. Require a new explicit review before any persistent staging or production write.

## Safety confirmation

- Read-only HAPI request and in-memory diagnostic only.
- No archive files or rows written.
- No changes to `data/global-archive/timeseries/` or `data/global-archive/latest-status.json`.
- No interpolation, time shifting, synthetic flags, or source substitution.
