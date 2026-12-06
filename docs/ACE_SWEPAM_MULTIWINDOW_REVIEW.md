# NASA ACE SWEPAM multi-window completeness review

Review date: 2026-12-06  
Dataset: `AC_H0_SWE`  
Source ID: `ace-swepam-level2`  
Parameter: `Np`  
Mode: live CDAWeb HAPI, three bounded 24-hour windows; read-only.

## Method

The diagnostic reads the current HAPI `/info` metadata before selecting windows. It uses the currently advertised `startDate` and `stopDate` to select:
- **Early:** first 24 hours of advertised coverage.
- **Middle:** 24 hours centered on the midpoint of advertised coverage.
- **Late:** final 24 hours of advertised coverage.

Each window is queried independently. The report records returned/accepted/rejected rows, fill share, earliest/latest accepted sample, trailing gap, longest contiguous rejection run, accepted-sample cadence, duplicate/conflict counts, and whether named provider quality parameters are exposed. Fill rejection uses the live HAPI-declared fill value. No values are interpolated or reconstructed.

The reproducible implementation is `scripts/ace_swepam_completeness_windows.py`; unit tests cover window selection. The ACE read-only validation workflow runs this diagnostic after its live metadata probe and before the protected-path check.

## Results

Live HAPI comparison completed: 2026-12-06 22:18:43 UTC. The provider advertised coverage from `1998-02-04T00:00:31Z` through `2024-07-09T23:59:13Z`. The workflow selected all three windows from that live metadata.

| Window | Requested UTC interval | Rows seen | Accepted | Declared fill | Accepted share | Fill share |
|---|---|---:|---:|---:|---:|---:|
| Early | 1998-02-04 00:00:31 – 1998-02-05 00:00:31 | 1,350 | 1 | 1,349 | 0.07% | 99.93% |
| Middle | 2011-04-22 23:59:52 – 2011-04-23 23:59:52 | 1,351 | 0 | 1,350 | 0.00% | 99.93% |
| Late | 2024-07-08 23:59:13 – 2024-07-09 23:59:13 | 1,350 | 483 | 867 | 35.78% | 64.22% |

The middle window contained one additional row outside the requested interval; it was rejected as `outside_requested_window`. Its other 1,350 rows matched the live HAPI-declared fill value.

### Per-window details

- **Early (1998):** the only accepted sample was `1998-02-04T23:59:27Z`. The longest contiguous fill run contained 1,349 rows from `1998-02-04T00:00:31Z` through `1998-02-04T23:58:23Z` (86,272 s). The tail from the last accepted sample to requested end was 64 s. A cadence distribution cannot be estimated from one valid point.
- **Middle (2011):** no accepted sample. The longest contiguous fill run contained all 1,350 in-window rows from `2011-04-23T00:00:03Z` through `2011-04-23T23:58:59Z` (86,336 s). No tail gap or accepted cadence can be calculated because there was no valid point.
- **Late (2024):** 483 accepted samples; median accepted-sample interval 64 s, maximum interval 5,760 s, and 67 intervals exceeded 1.5× nominal cadence. The longest fill run contained 685 rows from `2024-07-09T11:48:33Z` through `2024-07-09T23:58:09Z` (43,776 s). The trailing gap after the latest accepted sample was 43,904 s.

No duplicate timestamp groups or conflicting duplicate groups were reported in any window. No named quality/flag parameter was exposed in any window.

These live measurements replace the prior single-window-only evidence as the current three-window diagnostic. They do not identify why rows are fill-coded.

## Interpretation and decision gate

Three 24-hour samples are still a sparse diagnostic, not a dataset-wide completeness estimate. Differences between periods can identify whether the tested samples have similar or contrasting validity patterns, but cannot establish the cause of fill-coded intervals. No instrument outage, telemetry problem, processing rule, or other cause may be inferred without provider evidence.

**Import remains blocked.** Do not enable persistence, interpolation, reconstruction, zero-fill, synthetic quality flags, or source substitution. Keep SWEPAM under `ace-swepam-level2`, separate from MAG and NOAA. Obtain provider clarification/documentation and complete a separate review before considering any persistent import.

## Safety

- `archive_write_enabled: false`.
- No production archive writes.
- No changes to `data/global-archive/timeseries/` or `data/global-archive/latest-status.json`.
- PR #177 remains a draft; this work does not authorize merge.
