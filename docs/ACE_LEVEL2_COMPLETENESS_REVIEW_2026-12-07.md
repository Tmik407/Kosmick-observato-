# NASA ACE Level-2 completeness review – MAG and SWEPAM

Review date: 2026-12-07 09:32:55 UTC  
Provider: NASA GSFC SPDF / CDAWeb HAPI  
Mode: live metadata + six bounded 24-hour queries; read-only  
Workflow: [X-5 NASA ACE Level-2 Read-only Validation #64](https://github.com/Tmik407/Kosmick-observato-/actions/runs/47791055982)

## Method

The workflow fetched live HAPI `/info` metadata independently for each dataset, then selected three non-overlapping-in-purpose diagnostic locations in the advertised time coverage: first 24 hours, 24 hours around the midpoint, and final 24 hours. Every window was queried independently. The selected measurement parameters were MAG `Magnitude` (nT, nominal 16 s) and SWEPAM `Np` (cm^-3, nominal 64 s).

The preview rejects the live provider-declared fill value and non-finite/non-numeric values, reports observed cadence and duplicate timestamps, and preserves provider quality-field discovery status. It does not interpolate, reconstruct, shift timestamps, or write archive data. The six windows are diagnostic samples, not a statistically representative survey of every day in either dataset.

## Live coverage

| Dataset | Advertised start UTC | Advertised end UTC | Parameter | Nominal cadence |
|---|---|---|---|---:|
| ACE MAG `AC_H0_MFI` | 1997-09-02 00:00:12 | 2026-09-27 23:59:48 | `Magnitude` (nT) | 16 s |
| ACE SWEPAM `AC_H0_SWE` | 1998-02-04 00:00:31 | 2024-07-09 23:59:13 | `Np` (cm^-3) | 64 s |

Both advertised stop times are historical relative to the review timestamp. Neither dataset is classified as a real-time source by this review.

## ACE MAG results

| Window | UTC interval | Rows seen | Accepted | Rejected | Accepted share | Median cadence | Max interval | Duplicates |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Early | 1997-09-02 00:00:12 – 1997-09-03 00:00:12 | 5,400 | 5,400 | 0 | 100.00% | 16 s | 16 s | 0 |
| Middle | 2012-03-15 12:00:00 – 2012-03-16 12:00:00 | 5,400 | 5,400 | 0 | 100.00% | 16 s | 16 s | 0 |
| Late | 2026-09-26 23:59:48 – 2026-09-27 23:59:48 | 5,400 | 5,400 | 0 | 100.00% | 16 s | 16 s | 0 |

All three sampled MAG windows had no rejected rows, no declared fill values, no duplicate timestamp groups, and no intervals above 1.5 times nominal cadence. The latest accepted sample in each window was 5–16 seconds before the requested end.

No named quality/flag parameter was exposed in the HAPI metadata for the selected MAG dataset during these queries. This does not prove that the underlying instrument product has no quality information; the separate quality-field review remains applicable.

**MAG gate:** the three samples are encouraging and support moving MAG to a broader, bounded historical coverage review. They do not by themselves authorize persistent ingestion. Before any import proposal, review additional windows distributed across the full advertised interval, verify the provider's quality-field availability/documentation, and prepare a separate ACE-only persistence and duplicate-handling design.

## ACE SWEPAM results

| Window | UTC interval | Rows seen | Accepted | Declared fill | Accepted share | Fill share |
|---|---|---:|---:|---:|---:|---:|
| Early | 1998-02-04 00:00:31 – 1998-02-05 00:00:31 | 1,350 | 1 | 1,349 | 0.07% | 99.93% |
| Middle | 2011-04-22 23:59:52 – 2011-04-23 23:59:52 | 1,351 | 0 | 1,350 | 0.00% | 99.93% |
| Late | 2024-07-08 23:59:13 – 2024-07-09 23:59:13 | 1,350 | 483 | 867 | 35.78% | 64.22% |

The middle interval returned one extra row outside the requested window; that row was rejected. In the late window, the longest contiguous fill run contained 685 rows over 43,776 seconds (12 h 9 min 36 s), and the trailing interval from the latest accepted sample to the requested end was 43,904 seconds. The early window contained a 1,349-row fill run spanning 86,272 seconds. The middle window had all 1,350 in-window rows fill-coded.

No duplicate groups or named quality/flag parameter were exposed. The HAPI-declared fill value was used; no reason for the fill-coded intervals is inferred.

**SWEPAM gate:** historical import remains blocked. These three samples show extensive fill-coded intervals, but they do not establish why they occur or provide a dataset-wide completeness estimate. Provider clarification/documentation and a separate review are prerequisites. Do not interpolate or reconstruct missing plasma observations.

## Source isolation and safety checks

- MAG remains `ace-mag-level2` / `AC_H0_MFI`; SWEPAM remains `ace-swepam-level2` / `AC_H0_SWE`.
- Neither source is relabelled as NOAA or merged into `noaa-mag` / `noaa-wind`.
- The new MAG diagnostic reuses the bounded read-only preview and its unit-tested early/middle/late window selector.
- Unit tests and syntax checks passed.
- Both live diagnostics completed with no errors.
- The final protected-path check passed: no changes to `data/global-archive/timeseries/` or `data/global-archive/latest-status.json`.
- `archive_write_enabled: false`; no persistent staging or production archive writes occurred.

## Decision

1. **MAG:** advance to a second, broader read-only coverage review; not yet approved for persistent import.
2. **SWEPAM:** keep blocked from import pending provider clarification and a separate technical review.
3. Keep PR #177 in draft. This review does not authorize merge, production workflow changes, or a production deployment.
