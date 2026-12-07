# NASA ACE Level-2 quality-field review

Review date: 2026-12-06  
Scope: documentation and read-only HAPI behavior for `AC_H0_MFI` and `AC_H0_SWE`.  
Decision: preserve provider data as-is; do not infer or synthesize quality flags; no persistent archive ingestion is authorized by this review.

## 1. ACE MAG — `AC_H0_MFI`

The ACE Science Center's MAG Level 2 documentation defines the following quality information:

- `Quality` (int32): `0` = normal data; `1` = spacecraft maneuver and subsequent high-nutation period (about four hours); `2` = bad/missing data. Type-2 data are excised and replaced with fill data (`-999.9`).
- `fraction_good`: fraction of the timing period for which data were available.
- `N_vectors` (int32): number of 16-second vectors included in the average.

The same documentation states that a value of `-999.9` indicates bad or missing data for the relevant period. This instrument documentation is the authority for interpreting these MAG fields; the numeric codes must not be generalized to other ACE instruments.

**Observed CDAWeb HAPI behavior:** the successful read-only dry-run on 2026-12-06 discovered no named parameter containing `quality` or `flag` for `AC_H0_MFI`. Its sample preview therefore contains an empty `provider_quality_fields` object and reports `not_exposed_as_named_parameter`.

**Decision:** this is an exposure gap between the instrument documentation and the currently observed HAPI metadata, not evidence that the MAG product has no quality information. Do not invent a `Quality` column or populate it from assumptions. Before using these fields, verify the live HAPI `/info` parameter list and data response, or validate a separate official CDAWeb/ACE Science Center product path with exact dataset provenance and matching timestamps.

## 2. ACE SWEPAM — `AC_H0_SWE`

The ACE Science Center's SWEPAM Level 2 documentation describes the validated ion parameters, including proton density, radial proton temperature, alpha/proton density ratio, proton speed, and velocity vectors. It documents `-9999.9` as a bad or missing data value for the product. The reviewed Level 2 documentation does not define a separate quality-flag parameter or a flag-code table for this dataset.

**Observed CDAWeb HAPI behavior:** the successful read-only dry-run on 2026-12-06 discovered no named parameter containing `quality` or `flag` for `AC_H0_SWE`. The live HAPI metadata for the selected `Np` parameter advertised fill value `-1.0E31`; the dry-run rejected rows matching that declared HAPI fill value (867 rejected rows in the bounded preview). The sample preview reports `not_exposed_as_named_parameter` for provider quality fields.

**Decision:** for HAPI CSV retrieval, use the live HAPI metadata's declared `fill` value. Do not blindly apply the instrument documentation's `-9999.9` sentinel to the HAPI stream unless an explicit, tested provider encoding mapping demonstrates that the two representations are equivalent. Do not create a SWEPAM quality flag where the reviewed documentation does not define one.

## 3. Importer requirements

1. Fetch HAPI `/info` before each retrieval and preserve its parameter names, units, descriptions, and declared fill values.
2. Fetch a documented quality parameter only when it is actually exposed by the selected dataset's live metadata and data response.
3. Preserve raw provider quality values and metadata. Do not assign pass/fail meaning unless the exact dataset-specific code table is documented.
4. Keep MAG quality semantics separate from SWEPAM. Never reuse MAG's `Quality` codes for SWEPAM or NOAA products.
5. Reject values matching the active response's declared fill value. Keep the provider's raw token and rejection reason in dry-run diagnostics; do not infer missing timestamps or interpolate rejected samples.
6. If instrument documentation and HAPI metadata disagree, record the discrepancy and stop the quality interpretation step until the provider representation is verified.
7. Keep the importer read-only. This review does not permit writes to `data/global-archive/timeseries/`, `latest-status.json`, or any other production archive path.

## 4. Official references

- ACE Science Center — MAG Level 2 Data Documentation: https://izw1.caltech.edu/ACE/ASC/level2/mag_l2desc.html
- ACE Science Center — SWEPAM Level 2 Data Documentation: https://izw1.caltech.edu/ACE/ASC/level2/swepam_l2desc.html
- NASA Open Data — ACE/SWEPAM 64-Second Level 2 dataset (DOI 10.48322/tsfn-6v47): https://data.nasa.gov/dataset/ace-solar-wind-electron-proton-alpha-monitor-swepam-64-second-level-2-data
- NASA CDAWeb HAPI service: https://cdaweb.gsfc.nasa.gov/hapi

## 5. Review conclusion

The available evidence supports a safe conclusion that MAG has documented quality fields whose exposure through the current HAPI endpoint was not observed, while SWEPAM's reviewed Level 2 documentation provides a fill-value rule but no separate quality-flag code table. The staging preview correctly leaves provider quality fields empty when none are exposed. This review is documentation-only; it does not change archive records, source identity, or ingestion status.


## 6. MAG SPASE metadata reconciliation (2026-12-07)

A separate review of the NASA SPASE record for the 16-second MAG dataset found a CDAWeb parameter key `Q_FLAG` (0–2) with meanings corresponding to the ACE Science Center's MAG `Quality` definitions. The same SPASE record identifies `Magnitude` as `Bmagnitude`, unit nT, with fill `-1.0E31`, and `Q_FLAG` with fill `-2147483648`. The SPASE parameter table does not enumerate `fraction_good` or `N_vectors`.

This does not prove that the current HAPI `/info` response exposes `Q_FLAG`; the previous HAPI diagnostics did not discover a named quality/flag parameter. The exact HAPI parameter list and data response must be checked afresh before any quality field is consumed. Do not silently map `Q_FLAG` to `Quality`, or substitute the ACE Science Center `-999.9` sentinel for CDAWeb's declared HAPI fill values.

Detailed reconciliation and the read-only verification plan: [ACE MAG quality-field reconciliation](ACE_MAG_QUALITY_FIELD_RECONCILIATION_2026-12-07.md).
