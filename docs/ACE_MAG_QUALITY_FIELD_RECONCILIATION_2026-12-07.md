# ACE MAG quality-field reconciliation – authoritative documentation review

Review date: 2026-12-07  
Dataset: `AC_H0_MFI` / ACE MAG Level 2, 16-second averages  
Related PR: #177 (remain Draft)  
Decision: **quality semantics are documented, but HAPI field exposure and representation remain unverified; no persistent import approval.**

## Sources reviewed

1. ACE Science Center MAG Level 2 documentation: https://izw1.caltech.edu/ACE/ASC/level2/mag_l2desc.html
2. NASA SPASE resource description for ACE MAG 16-second Level 2: https://spase-metadata.org/NASA/NumericalData/ACE/MAG/L2/PT16S
3. CDAWeb HAPI service: https://cdaweb.gsfc.nasa.gov/hapi

The ACE Science Center page is the instrument team's documentation for data meanings. SPASE is a separate NASA metadata description of the CDAWeb product and its parameter keys. These sources must not be treated as identical encodings without a verified mapping.

## 1. Confirmed instrument-level quality semantics (ACE Science Center)

The MAG Level 2 documentation defines:
- `Quality` as int32: 0 = normal data; 1 = spacecraft maneuver and subsequent high-nutation period (about four hours); 2 = bad/missing data.
- Type-2 data are excised and replaced by fill data (`-999.9`).
- `fraction_good`: fraction of the timing period for which data were available.
- `N_vectors` (int32): number of 16-second vectors included in the average.
- `-999.9` is described as bad or missing data for the relevant period.

These definitions are specific to ACE MAG. Do not reuse them for SWEPAM or NOAA products.

## 2. Additional SPASE/CDAWeb metadata finding

The SPASE record identifies the 16-second dataset as `AC_H0_MFI`, DOI `10.48322/e0dc-0h53`, with 16-second cadence. Its CDAWeb parameter table maps:
- `Bmagnitude` / parameter key `Magnitude`: magnetic field magnitude, nT, valid range 0–500, fill `-1.0E31`.
- `Q_FLAG` / Data Quality Flag: 0–2 with meanings matching the documented MAG codes (0 good, 1 spacecraft maneuver/high-nutation, 2 bad/missing); fill `-2147483648`.

The SPASE record does not list `fraction_good` or `N_vectors` among its enumerated CDAWeb parameters. This is a metadata-exposure difference; it does not invalidate the ACE Science Center definitions, nor prove those fields are absent from every native MAG file format.

## 3. Reconciliation with the prior HAPI diagnostics

The existing read-only HAPI diagnostics recorded no named quality/flag parameter discovered for the selected HAPI query. That finding is about the HAPI `/info` response and the specific queried metadata, not about the instrument product in every distribution format.

There is therefore an unresolved discrepancy:
- ACE Science Center instrument documentation defines `Quality`, `fraction_good`, and `N_vectors`.
- SPASE/CDAWeb metadata lists `Q_FLAG` and provides a dataset-specific flag code table.
- The previous HAPI diagnostic did not discover a quality/flag field.

Do not silently equate `Quality` and `Q_FLAG` or assume HAPI currently exposes the SPASE-listed field. The meanings appear aligned at the documented code level, but the parameter-name and value-encoding mapping must be proven from a fresh live HAPI `/info?id=AC_H0_MFI` and matching `/data` response.

## 4. Fill-value handling

Two representations are documented:
- ACE Science Center MAG documentation: `-999.9` for bad/missing data in the described MAG Level 2 product.
- SPASE/CDAWeb parameter metadata: `-1.0E31` for `Magnitude`; `-2147483648` for `Q_FLAG`.

These values must not be substituted for one another by guesswork. For a CDAWeb HAPI request, use the exact fill value declared by that live HAPI parameter metadata and retain the metadata snapshot. If the live response conflicts with SPASE or the instrument documentation, stop interpretation and report the discrepancy.

## 5. Required next validation (read-only)

1. Fetch a fresh HAPI `/info?id=AC_H0_MFI` response and record its retrieval time and content hash.
2. Check exact parameter keys, including `Magnitude`, `Q_FLAG`, `Quality`, `fraction_good`, and `N_vectors`; do not rely only on substring matching for "quality" or "flag".
3. If `Q_FLAG` is exposed, request it alongside `Magnitude` for the exact bounded pilot window and retain raw values, units, fill declaration, and parameter descriptions.
4. Confirm timestamp-for-timestamp alignment and row count between `Magnitude` and `Q_FLAG`; report missing, malformed, and fill-valued flags separately.
5. Verify the observed codes against the instrument-specific documented code table. Do not assign a scientific pass/fail to code 1; retain its documented maneuver/high-nutation meaning.
6. Determine whether `fraction_good` and `N_vectors` are available through a separate official product representation. Do not fabricate them if absent from HAPI.
7. Keep the entire check read-only and bounded to the proposed pilot window. No archive writes, no NOAA merge, no schedule change, no production deployment.

## 6. Decision

**The quality-field documentation review is materially advanced, but the HAPI reconciliation gate remains open.** The current evidence is not sufficient to mark the MAG pilot quality gate passed. Continue read-only validation only. Keep SWEPAM blocked, PR #177 Draft, and protected production archive paths unchanged.

## References

- ACE Science Center MAG Level 2 documentation: https://izw1.caltech.edu/ACE/ASC/level2/mag_l2desc.html
- SPASE ACE MAG 16-second Level 2 record: https://spase-metadata.org/NASA/NumericalData/ACE/MAG/L2/PT16S
- CDAWeb HAPI: https://cdaweb.gsfc.nasa.gov/hapi


## 7. Live HAPI verification result (2026-12-07 09:48 UTC)

The new bounded read-only probe ran successfully in GitHub Actions run #87:
https://github.com/Tmik407/Kosmick-observato-/actions/runs/47793736548

Observed live `/info?id=AC_H0_MFI` parameter names:
`Time`, `Magnitude`, `BGSEc`, `BGSM`, `dBrms`, `SC_pos_GSE`, `SC_pos_GSM`.

**`Q_FLAG` was not exposed.** Neither `Q_FLAG` nor `Quality`, `fraction_good`, or `N_vectors` appeared in the enumerated HAPI parameter list. Therefore the probe requested only `Magnitude`; it did not attempt an unsupported `Q_FLAG` data request.

Bounded pilot result:
- Window: `2026-09-26T23:59:48Z` through `2026-09-27T23:59:48Z`.
- HAPI query maximum was set to the exact documented end boundary after an initial test with an extra second returned 5,401 rows.
- Corrected query: 5,400 raw rows; 5,400 numeric non-fill `Magnitude` rows.
- `Magnitude` units: nT; live HAPI fill: `-1.0E31`.
- Quality status: `blocked_q_flag_not_exposed_in_live_hapi_info`.

The first exploratory boundary test returned 5,401 rows because its maximum was extended by one second. The corrected exact-end query returned the expected 5,400 rows. The final workflow completed successfully, including syntax/unit tests, existing read-only diagnostics, and the protected-archive no-write check.

**Decision remains blocked:** the HAPI quality-field reconciliation is not passed. The SPASE metadata listing of `Q_FLAG` is not proof that the current HAPI endpoint exposes it. No quality code was fabricated, no persistent import occurred, and no production archive path changed.
