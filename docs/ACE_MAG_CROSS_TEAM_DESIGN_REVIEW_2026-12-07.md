# NASA ACE MAG – cross-team design review

Review date: 2026-12-07  
Scope: design-only review for a possible bounded, historical-only MAG import.  
Branch: `feature/ace-level2-source-registry`  
Pull request: #177 (must remain Draft).

## Team participation and findings

This is a coordinated role-based review recorded by the project assistant. It is not a claim that independent autonomous agents or human reviewers executed separate jobs.

### 1. Data/source specialist – NASA CDAWeb
- Keep the source identity explicit: NASA CDAWeb, dataset `AC_H0_MFI`, parameter `Magnitude`, unit nT, nominal cadence 16 s.
- Treat the twelve 24-hour windows as a bounded diagnostic only (64,800/64,800 accepted); do not extrapolate 100% completeness to the entire advertised coverage.
- Before any persistence proposal, repeat live metadata and bounded-window checks and preserve the exact query interval and retrieval timestamp.

### 2. Instrument quality specialist
- HAPI metadata did not expose a named quality/flag parameter in the reviewed MAG query.
- This is not proof that the instrument product has no quality information.
- Obtain and review the authoritative MAG Level-2 product documentation and define treatment of `Quality`, `fraction_good`, and `N_vectors` where applicable.
- Do not invent flag meanings, synthesize quality values, or silently accept observations whose quality cannot be assessed. Record an explicit quality state such as `not_exposed_by_hapi` until semantics are verified.

### 3. Archive/data-integrity specialist
- Any future import must be isolated under a NASA-specific source namespace; never merge MAG into NOAA magnetometer series.
- Require stable source/dataset/parameter identity, UTC timestamps, units, DOI/provenance, retrieval metadata, and reproducible transformation/version details on every record or batch.
- Define deterministic idempotency keys and duplicate conflict handling before persistence.
- Preserve gaps exactly. No interpolation, timestamp shifting, gap filling, or inferred values.
- Begin with a small, explicitly bounded historical interval and a read-only/in-memory preview; expand only after review.

### 4. Global Archive CI / X-5 Guardian
- Keep the protected production paths unchanged: `data/global-archive/timeseries/` and `data/global-archive/latest-status.json`.
- Require tests for source isolation, duplicate/idempotency behavior, UTC/cadence validation, fill/non-finite rejection, provenance completeness, and write-boundary enforcement.
- Require a dry-run report that proves `archive_write_enabled: false` and confirms no protected-path changes.
- No scheduled collector, production workflow, merge, or deployment is part of this proposal.

### 5. Scientific validation / cross-source comparison
- Compare only after time alignment and unit/parameter semantics are documented.
- NOAA and NASA products remain separate source series; a comparison view may be designed later but must not overwrite, blend, or imply equivalence between the sources.
- SWEPAM remains excluded from this MAG proposal and blocked from import because of its fill-coded intervals and unresolved interpretation.

## Decision and gates

**Current decision: proceed with design only; no persistent import approval.**

Required gates before a later import proposal can be considered:
1. Verify authoritative MAG Level-2 quality-field semantics and document any unavailable fields.
2. Define the bounded import interval, record schema, provenance, and stable idempotency key.
3. Demonstrate isolated staging/read-only preview with no protected-path writes.
4. Pass targeted tests and independent review of source isolation and data integrity.
5. Obtain explicit project-owner approval before any persistent write or production change.

## Current safety status

- Existing twelve-window MAG diagnostic: 12/12 windows complete, 64,800/64,800 accepted.
- The diagnostic is not a full-coverage completeness audit.
- SWEPAM remains blocked and separate.
- PR #177 remains open and Draft.
- No merge, deployment, scheduled collector change, persistent staging, or production archive write is authorized or performed by this review.
