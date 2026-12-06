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

The live three-window measurements are emitted in the GitHub Actions run log for the commit that adds this review. They are intentionally not hard-coded here: the workflow derives the three dates from current HAPI coverage metadata at execution time. A successful code/test run alone is not evidence that the remote HAPI data requests succeeded; inspect the dedicated workflow step and its JSON output before drawing a data-quality conclusion.

The earlier late-window diagnostic for 2024-07-08/09 returned 1,350 rows, of which 483 were accepted (35.78%) and 867 matched the HAPI-declared fill value (64.22%). It contained a 685-row contiguous fill run spanning 43,776 seconds, and a 43,904-second tail gap after the latest accepted sample. This prior result is one diagnostic observation and must not be substituted for the new live three-window comparison.

## Interpretation and decision gate

Three 24-hour samples are still a sparse diagnostic, not a dataset-wide completeness estimate. Differences between periods can identify whether the tested samples have similar or contrasting validity patterns, but cannot establish the cause of fill-coded intervals. No instrument outage, telemetry problem, processing rule, or other cause may be inferred without provider evidence.

**Import remains blocked.** Do not enable persistence, interpolation, reconstruction, zero-fill, synthetic quality flags, or source substitution. Keep SWEPAM under `ace-swepam-level2`, separate from MAG and NOAA. Obtain provider clarification/documentation and complete a separate review before considering any persistent import.

## Safety

- `archive_write_enabled: false`.
- No production archive writes.
- No changes to `data/global-archive/timeseries/` or `data/global-archive/latest-status.json`.
- PR #177 remains a draft; this work does not authorize merge.
