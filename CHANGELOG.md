# Changelog

All notable user-facing changes to 3i are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Internal refactors are included only when they materially affect behavior,
compatibility, lifecycle, or maintainability of a released workflow.

## [Unreleased]

## [1.15.0] - 2026-11-16

Stable release of the accumulated candidate work, with bundled FITS plugin 0.3.1.
Changes since v1.0.0 include self-contained sessions and Layer Bundles, source
masks, expanded filtering, improved observation overlays and GMOS preparation,
and experimental PSF estimation, Single-band + PSF and Multi-band MFSR.
The candidate entries below retain the detailed development history.
Modes labelled experimental remain experimental in this stable application release.

### Added

- PSF evidence in the selected-frame panel and diagnostics dialog summarizes
  numerical export eligibility, common and section heldout checks, unique source
  counts, spatial support, motion provenance, profile surroundings and kernel
  variation. Missing checks remain unassessed. Evidence is derived from saved
  results, including offline sessions, without new fitting or schema changes.

### Changed

- The PSF frame table labels an available kernel as "Available (experimental)"
  instead of "Ready". Export policy, acceptance thresholds, fitting and MFSR
  calculations are unchanged.

### Fixed

- Installation dependency lists include `astroquery`, used by the existing
  Horizons ephemeris provider, so a new environment supports that workflow.
- The bundled FITS plugin's wheel includes its MIT license text alongside the
  existing DRAGONS data license.
- PSF star/exclusion overlays release detached GPU resources through napari's
  scene cleanup boundary, preventing a reproduced Windows OpenGL crash during
  subsequent image rendering. Cleanup also completes when Qt has already deleted
  child widgets or section graphics; repeated cleanup remains safe.

## [1.14.0-rc] - 2026-10-15

Local release candidate; not published. Bundled FITS plugin remains 0.3.1-rc.

### Added

- PSF frame table Options badges show reconstruction (R), full common MFSR
  assignment (C) and extended search (E) for every frame. Colored, outlined and
  muted dashed states distinguish active, off and selected-but-inactive settings,
  with explanatory tooltips and accessible text. Indicators preserve row selection
  and use saved frame settings; actual kernel readiness remains in MFSR PSF.
- Kernel variation in the selected-frame PSF panel and diagnostics dialog compares
  saved common and section stationary kernels across two training folds. It reports
  symmetric L2 differences of unit-sum 65 x 65 kernels, training counts and explicit
  unavailable/limited-evidence reasons. This describes training-split sensitivity,
  without assigning a confidence interval or certifying the PSF at the comet.
  Restored results require no fitting or session migration; MFSR admission is unchanged.

## [1.13.0-rc] - 2026-10-14

Local release candidate; not published. Bundled FITS plugin remains 0.3.1-rc.

### Added

- Optional Extended PSF search, off by default and selected per frame. Same-cohort
  nested-window initializers and continuations compete on original-window training
  cost; existing numerical and heldout checks remain. Refine starts from the selected
  fixed-motion fit. Unavailable and incomplete searches are reported explicitly.
- PSF session schema10 preserves fixed-stage search evidence and selection.
  Older sessions restore with extended search off, without recomputation.


## [1.12.0-rc] - 2026-10-13

Local release candidate; not published. Bundled FITS plugin remains 0.3.1-rc.

### Added

- Enabled source image masks can be applied to PSF diagnostics and every MFSR
  mode through Use image masks (on for new calculations). PSF excludes affected
  stellar windows; MFSR combines mask exclusions with ERR/DQ as zero weights.
  Geometry is frozen per source and persisted; edits invalidate PSF/preparation
  and prevent stale kernel/recipe reuse. Source SCI and cached weights are unchanged.
  Mask-enabled MFSR recipes use versions 8/9/10, and PSF session schema 9 preserves
  the mask policy/snapshot/count. Older sessions retain their previous behavior.

- Experimental Starlet and Wavelet / BayesShrink in Additional modes. Starlet
  uses B3-spline a trous scales, per-scale noise and soft thresholds with local
  strength factors, retaining the coarse component. BayesShrink uses db2 and
  selectable levels/noise multiplier. Source/manual/background noise choices
  and full-run diagnostic source/removed/scales layers are persisted.
  The native Qt panel groups controls; v1/v2 filters remain readable alongside
  new v3 recipes. Scientific units and exact full/ROI/preview crops are preserved.
  Correlated-noise and weak-jet checks remain experimental; no optimum is chosen.
- Denoise keeps NLM and TV as primary choices and exposes both experimental
  combinations through Additional modes. Saved combinations reveal themselves
  on restoration without changing the selected algorithm.
- Denoise TV strength can be expressed in absolute data units or relative to
  source noise sigma. Noise can be estimated from the source or entered manually.
  Inactive parameters are disabled and combination order is explicit.
- New denoise algorithm v2 estimates sigma once from the original source and
  uses it throughout both stages. Full, ROI and preview run the selected method
  on the full source; window outputs are exact crops. Saved v1 sessions retain
  absolute TV weight and legacy noise estimation, with both versions persisted.

### Fixed

- Denoise diagnostic images have independent processing ownership, so controller
  settings survive session roundtrip. Their owner adopts restored and renamed
  diagnostic layers for update/removal without touching unrelated images.
- Combined denoise previews no longer silently substitute TV for the selected
  NLM/TV sequence. Noise sigma, its scope and effective TV weight are recorded
  in result metadata. Automatic sigma remains a heuristic for correlated noise.

## [1.11.1-rc] - 2026-10-13

Local release candidate; not published. Bundled FITS plugin remains 0.3.1-rc.

### Fixed

- Denoise preserves scientific units for integer images instead of normalizing
  them to the image-display range. NLM/TV and LS reject NaN/Inf input explicitly;
  LS no longer invents zero-valued samples in missing regions.
- Background median fallback respects the estimation mask and preserves missing
  pixel locations. Background and Radial Profile reject empty valid samples,
  rather than returning a misleading zero model.
- Unsharp uses floating-point samples for integer input. Noise-sigma thresholds
  use the full source consistently for full, ROI and preview results, independently
  of cached blurs. Window previews with this threshold require full-source work.

## [1.11.0-rc] - 2026-10-10

Local release candidate; not published. Bundled FITS plugin remains `0.3.1-rc`.

### Fixed

- FITS batches prepare one next file while the GUI adds the current image.
  A single worker and one-file queue preserve order and bound additional payloads;
  cancellation drains the pending reader and keeps already added layers.

- FITS opening shares HDU selection and payload preparation in one file scope.
  Scaled storage is detected before calibration, and processing contexts build
  section WCS geometry only for SCI. Auxiliary role headers, calibrated samples,
  uncertainty, DQ bits and public loading APIs are preserved.

- PSF MFSR reuses immutable kernel FFTs during iterations and replaces expensive
  structured offset sorting in exact AMG diagonal preparation. Multi-band reuses
  operators and per-band data within the bounded window cache, including across
  regularization/link changes; redundant aggregate preparation is removed.
  Numerical objectives, solver tolerances and saved algorithm versions are unchanged.

- Radial Profile now renders a continuous PCHIP model using the effective squared
  radius of finite, unmasked ring samples, reducing artificial central petals
  caused by constant-per-ring rendering. New filter recipes use algorithm v2;
  saved v1 recipes retain the original stepped calculation and version.

### Added

- Session schema 2 stores MFSR forward diagnostics as deduplicated, checksum-verified
  binary arrays instead of large JSON lists. Runtime metadata and session snapshots
  retain immutable arrays; schema 1 sessions remain readable and offline comparison
  remains available. Single-layer bundles retain their existing JSON format.

- Explicit experimental spatial regularization in both PSF MFSR modes: core and
  background λ with a target-centred smooth transition in native pixels. The
  shared weighted gradient penalty and corresponding AMG matrices apply to
  independent and joint bands; Auto does not enable the option. Saved comparison
  displays maps and boundaries. Recipes v6/v7 preserve exact parameters, with
  existing v3/v4/v5 recipes retaining uniform behavior. The feature remains
  experimental, with matched-PSF numerical and synthetic controls.

- MFSR Auto/Manual starting profiles for each reconstruction mode. PSF profiles
  use per-filter counts and conservative grids when filter hints are incomplete;
  six inputs in three pairs start at scale 1. Manual edits retain user values;
  selecting Auto reapplies the starting profile. A Multi-band coupling selector
  replaces the apply button: control/weak/moderate/strong levels at 0/.003/.01/.03
  apply immediately to μ only. Custom values remain exact, and Auto frame updates
  preserve the selected coupling. Profile identity persists in recipes and mode
  banks; old settings infer a label without changing μ. Profiles do not change solver/backend
  or the explicit scene assumption and do not estimate optimal regularization.
  Panel, mode banks and recipes retain the strategy; old settings default to
  Manual and restoration preserves exact saved parameters, including saved Auto.

- Experimental Multi-band + PSF on one target-aligned grid: separate filter images,
  independent controls, one/two fixed shared spectral components and explicit soft
  coupling. Counts and uncertainty weights convert to known instrumental rates;
  input background is retained and scene stationarity is an explicit assumption.
  Measured sensitivity and forward evidence remain separate for each filter.
  Recipes v5 preserve all input kernels and parameters; archive relocation and
  offline replay retain each output's own source subset. No calibrated colours
  or physical interpretation of components are inferred.

- PSF workers: Auto uses system logical CPU count minus one (minimum one);
  manual selection covers every integer up to that limit. Frames remain
  sequential with one BLAS thread. The queue captures the execution setting;
  changing it retains PSF diagnostics. It is not persisted in sessions.
- Explicit experimental full common stationary PSF transfer to Single-band + PSF
  MFSR. All eligible stars in the selected sections train a separate full model;
  heldout folds remain diagnostics. Per-frame assignment shows source/motion
  provenance, heldout checks, finite-aperture energies and spatial support at the
  comet. Numerical failures and nonzero manual target motion block export.
- Retained fixed-centre MFSR comparison results at different explicit λ values,
  with zoom/pan, scene differences, radial profiles, unsubtracted aperture sums
  and per-frame forward residuals. Comparisons require matching sources, grids,
  centres and exact observed samples/weights/masks. Exact kernels, settings and
  forward evidence persist through offline sessions and source relocation.
- PSF session schema8 preserves the full model and assignment choice; schema1–7
  migration keeps old diagnostics without fitting missing models or enabling export.

### Changed

- PSF batches share complete Gaia queries for consecutive overlapping fields and
  prepare up to two catalogue groups while sequential fitting proceeds. Each frame
  retains its original cone selection, epoch processing and source guards. Fully
  cached original fields avoid a new query; identical concurrent requests share a
  download. Oversized unions split, shared failures fall back to individual fields,
  and cancellation/session replacement track both fitting and acquisition workers.
  Science arrays are not prefetched; numerical worker and BLAS budgets are preserved.

- PSF reconstruction reuses exact Student-t trail CDF differences between image
  and derivative evaluation within a bounded evaluator-owned cache. Fit starts,
  tolerances, numerical formulas and scientific/session contracts are preserved.

- PSF settings show the selected FITS filename/HDU and apply only to that frame.
  Processing checks have a separate Run column; the shared calculation block
  shows the checked-frame count and worker setting. Catalogue/result controls
  belong to the selected frame; display controls remain separate. The compact
  table uses the same target-kernel readiness as MFSR, including common models.
  Missing reconstruction/assignment now reports the filename and required action.
- Assigning an existing full common PSF to MFSR retains current diagnostics.
  Changing scientific settings or source bindings still invalidates them.
- Repeated PSF MFSR runs reuse exact geometry/operators, effective samples/weights,
  right-hand side, sensitivity and data diagonal in a bounded window-owned cache.
  AMG is rebuilt for each λ; session replacement/shutdown release the cache and
  cancelled or superseded workers cannot repopulate a cleared preparation.

### Fixed

- Multi-band checks the explicit unchanged-scene assumption before building
  requests or launching an operation; the run status shows actual parameters.

- PSF diagnostics display the same selected kernel as MFSR. Full common
  reconstruction availability no longer conflicts with individual Moffat-profile
  messages or an empty legacy kernel preview. Failed common/fold fits show their
  actual export refusal. Manual tracking and reconstruction motion provenance
  are displayed separately.

The objective, PSF solver tolerance and default λ=.01 remain unchanged. Joint
registration and Multi-band are separate future work. The eight-frame cached
acceptance reproduces eight full PSFs and eight MFSR scenes byte-for-byte; this
checks implementation reproducibility and does not certify PSF at the comet.

## [1.10.1-rc] - 2026-10-02

Local release candidate; not published. Bundled FITS plugin remains `0.3.1-rc`.

### Fixed

- Stationary PSF mixture fitting now searches both signs of the component offset
  in Fixed and Refine stages. Component labels are canonicalized after fitting,
  preserving saved shape conventions without an artificial search boundary at
  zero horizontal separation. Convergence, rank, physical bounds and heldout
  residual thresholds remain enforced; candidates are chosen from training data.

- Accelerated stationary PSF fitting with a bounded image cache and analytic
  shape, trail and centroid derivatives. Only the Moffat beta derivative retains
  central differences of the exact renderer. Training uses a sparse Jacobian;
  heldout fitting changes nuisance parameters only. Model, windows, all starts,
  solver tolerances, physical validity and residual thresholds are preserved.

## [1.10.0-rc] - 2026-10-01

Local release candidate; not published. Bundled FITS plugin remains `0.3.1-rc`.

### Added

- Experimental stationary PSF reconstruction in the PSF panel: positive asymmetric
  elliptical Moffat mixture with fixed nominal motion or training-star motion
  refinement. Common and per-section two-fold previews retain heldout failures and
  report insufficient anchors. Results are not assigned as MFSR target kernels.
- Explicit differential-rate metadata provenance. Verified Gemini writer semantics
  supply normalized rates; unknown FK5 rate equinox may use assumed J2000 with a
  persistent conditional warning, or a manual Julian equinox. Unknown units/frames
  remain unavailable, and fit quality never confirms an equinox.
- Per-frame reconstruction controls, a separate result tab, bounded parallel model
  training, progress and cooperative cancellation. PSF session schema7 saves settings,
  used metadata, stationary previews and heldout residual evidence; v1–6 load with
  reconstruction disabled and without fitting or network requests.

## [1.9.0-rc] - 2026-09-29

Local release candidate; not published. Bundled FITS plugin remains `0.3.1-rc`.

### Added

- Single-band + PSF solver selection: CG + PyAMG is the new-panel default;
  ordinary CG remains available. Exact weighted diagonal includes cross terms
  from fractional interpolation, with bounded temporary storage and geometry checks.
- Deterministic symmetric AMG preconditioning, preparation progress and cooperative
  cancellation; missing PyAMG is explicit and never causes a silent fallback.
- Solver identity and independently recomputed normal residual in results.
  Both solvers retain tolerance 1e-8; the new-panel iteration cap is 500,
  configurable from 1 to 10000, with explicit nonconvergence reporting.
- New MFSR recipe algorithm version 4 explicitly preserves either solver and the
  expanded iteration cap. Existing version-3 CG recipes retain their solver and
  settings when read; Classic/Single-band remain version 2.
  Session ZIP schema and PSF diagnostic schema v6 are unchanged.

### Changed

- Stellar PSF fitting reuses prepared subpixel coordinates and unchanged unit
  profiles during numerical differentiation. Model, starts, window checks and
  quality thresholds are preserved; fixed real-profile comparisons were exact.

### Validation scope

- Dense independent numerical controls, cancellation/dependency checks, native
  WCS reconstruction and real Qt save/load/offline recomputation for CG and PyAMG.
  PSF estimation accuracy and joint multi-band reconstruction remain separate work.

## [1.8.0-rc] - 2026-09-28

Local release candidate; not published. Bundled FITS plugin remains `0.3.1-rc`.

### Added

- Per-frame Moffat Window: Fixed 65 (default) or Auto, choosing the largest
  admissible 41/49/57/65-pixel support before fitting, without quality-driven retries.
- Separate informational stability and surroundings assessments, including
  explicit unavailable/incomplete states. Accepted counts and target PSF eligibility
  remain governed by the existing model checks.
- A 97-pixel source/residual context preview with fitting/verification outlines.
- PSF session v6 saves window settings and assessments. Versions 1–5 retain saved
  model results and fixed windows without fitting or network requests on load.

### Changed

- Moffat section summaries use each candidate's actual fitting window.
- Numerical fitting, window planning and assessment have separate owners;
  bounded workers and cooperative cancellation cover the additional checks.

## [1.7.0-rc] - 2026-09-28

Local release candidate; not published. Bundled FITS plugin remains `0.3.1-rc`.

### Added

- Moffat + linear trail is the default PSF diagnostic model for new frames.
  Per-frame Model selection retains Gaussian (legacy) as an explicit alternative.
- Moffat core FWHM, gamma/beta, conditional beta error, finite-window flux
  fraction and BIC comparison with Gaussian + trail. Numerical failures identify
  convergence, parameter bounds or unidentifiable parameters without fallback.
- PSF session v5 persists the model and Moffat results. Sessions v1–v4 retain
  their historical Gaussian settings/results, without fitting or Gaia requests.

### Changed

- Frame counts, source markers, result tables and section summaries follow the
  primary model. View result opens on that model; the preview selector only
  changes the inspected comparison and residual image.
- Moffat descriptive acceptance requires adequate flux significance, residuals
  and at least99% model flux inside the fitting window. It does not create a
  target PSF, including when legacy Gaussian fitting succeeds. Legacy target
  kernels retain their separate explicit-tracking/saturation/consistency checks.
- Moffat fitting uses up to four profile workers per frame, with completion-based
  progress, stable result order and cancellation inside every optimizer.
  BLAS is limited to one thread in each worker to avoid nested parallelism;
  limits are restored after workers stop. Concurrent diagnostic batches serialize.
  Added threadpoolctl to Conda/pip installation manifests. Models, quality checks
  and session format are unchanged.

## [1.6.0-rc] - 2026-09-28

Local release candidate; not published. Bundled FITS plugin remains `0.3.1-rc`.

### Added

- Supplemental stellar-trail diagnostics: pixel-integrated circular Gaussian
  plus a uniform line, compared with an elliptical Gaussian on the same source
  pixels and planar background. Numerical convergence, residual quality and
  target-PSF eligibility are explicitly separated.
- View result model selector, trail length/angle/core width, conditional total
  flux significance, residual statistics and comparison previews. No automatic
  stellar-to-target PSF conversion or change to original Gaussian acceptance.
- PSF session v4 saves comparison results and previews; v1–v3 remain readable
  without fitting or network access during restore.

### Changed

- Manual full-exposure displacement vectors now support up to 32 px; the
  original Gaussian fitting window expands with the supplied motion. Trail
  comparisons use guarded 65 × 65 stamps and the existing cancellation workflow.

## [1.5.0-rc] - 2026-09-28

Local release candidate; not published. Bundled FITS plugin remains `0.3.1-rc`.

### Added

- Independent object detection and centroid registration in Gaia PSF diagnostics:
  section-local background, connected footprints grouping trail maxima, and
  conservative rejection of ambiguous blends or masked/unstable centers.
- Registration is verified on held-out object centers before PSF fitting. Gaia
  associations can now remain available when Gaussian profile checks fail.

### Changed

- Gaia registration no longer requires previously accepted Gaussian PSF profiles.
  Source VAR/DQ and target-PSF safeguards remain active; Image peaks is unchanged.
- Match residuals for new diagnostics describe object-centroid registration.
  Existing saved diagnostics are preserved; rerun to apply the new method.


## [1.4.1-rc] - 2026-09-28

Local release candidate; not published. Bundled FITS plugin: `0.3.1-rc`.

### Fixed

- Keep GMOS DQ mosaics as integer bit masks, including high bits and masked gaps.
  This fixes PSF/scientific preparation rejecting newly calibrated GMOS frames
  because mosaic assembly had converted DQ to floating point.


## [1.4.0-rc] - 2026-09-28

Local release candidate; not published. Bundled FITS plugin: `0.3.0-rc`.

### Added

- Native-pixel GMOS overscan/gain preparation using dated DRAGONS amplifier
  constants, estimated variance, saturation/bad-pixel flags and explicit provenance.
- FITS HDU **Calibrate GMOS…** exports a new calibrated FITS using compatible
  processed master bias and normalized flat, with progress/cancellation.
- Explicit partial-calibration status and protection against repeating corrections
  when reopening exported products or restoring sessions.

### Changed

- Removed automatic amplifier median equalization and raw-header GAIN scaling.
  Section background differences are retained for scientific analysis.
- PSF/MFSR require reopening legacy GMOS sources before recomputation; saved
  images are preserved. Bias/flat are optional inputs, not inferred corrections.


## [1.3.0-rc] - 2026-09-25

Local release candidate; not yet published. Bundled FITS plugin: `0.2.0-rc.3`.

### Added

- Section-aware PSF diagnostics: source boundaries, target/reference-ROI map,
  per-profile stamp membership/distance, per-section shape/residual statistics
  and nearest-profile comparisons. Boundary/overlap/uncovered stamps are excluded
  from new kernels. PSF session extension v3 retains geometry with v1/v2 read support.

- PSF distinguishes completed diagnostics (Diagnostics done) from target-kernel
  availability. A separate Target PSF block groups missing assumptions and
  profile-quality reasons, with model limitations shown last.

- Experimental Single-band + PSF reconstruction with per-frame effective kernels,
  section-aware WCS, weighted least squares and gradient regularization.
  Adds PSF iteration/regularization controls, convergence/residual reporting and
  strict all-input validation. Kernels are linearly interpolated without another
  pixel-response convolution; photometric normalization is not inferred.
  Exact used kernels/provenance are saved with result metadata and version-3
  MFSR recipes for offline session recomputation. Classic/Single-band unchanged.

- MFSR Frames display per-source target PSF availability (Available/Missing/Stale)
  with FITS/HDU, provenance and failure reasons. Availability follows source and
  diagnostic validity, including external file changes and session restoration.
  This is informational; Classic/Single-band do not yet consume PSF kernels.

- PSF frame table separates processing checkboxes from the row being inspected.
  Unchecked frames remain viewable; Clear preserves the current result/markers.
  Frame/filter/status/profile counts/target-PSF availability and inline details
  replace the separate Current frame dropdown. Mouse and arrow-key navigation
  reuse stored results, without recomputation or catalogue queries.
  PSF session v2 saves this independent selection and reads previous v1 data.
- PSF state in sessions: checked/current frames, individual assumptions and
  exclusion settings, visibility, Gaia catalogue, registration, completed profiles
  and available kernel/provenance. Opening restores results and source markers
  without network access or refitting; View result reopens the table.
  Numeric diagnostics use checksum-verified NumPy payloads; original FITS/HDU
  binding survives extraction and relocation. Failed/cancelled replacement
  restores previous PSF state. Older sessions load with PSF defaults.
  Source changes after capture reject saving; temporary FITS remain until PSF
  readers finish. No kernel is automatically assigned to MFSR.
- **Gaia DR3** block on the PSF panel: automatic cache-aware acquisition on PSF diagnostics,
  Gaia as the default candidate mode and an advanced Request Gaia again action,
  background query and cancellation, source-specific status, retrieval timestamp
  and a 16-field cache for the open window. Cache use does not claim server
  connectivity; failed refreshes retain previous data with an error.
  Source geometry now preserves each mosaic section's WCS through the FITS
  boundary, avoiding a single reference WCS for the catalogue footprint.
  Acquisition and matching share one progress operation; per-frame errors do
  not stop the batch and never silently switch to Image peaks.
- PSF **Candidates → Gaia catalogue**: proper-motion propagation to the FITS
  epoch, bounded translations for equivalent section WCS, unique matches and
  independent profile validation. Unverified groups are excluded without a peak
  fallback. Results include Gaia IDs, residuals and geometry groups. Source file
  changes and catalogue refresh invalidate diagnostics. Tracking/saturation and
  target-PSF quality guards remain in force; FITS headers and MFSR are unchanged.
  Included in the preparing 1.3.0-rc / FITS 0.2.0-rc.3 work.

- PSF **Show stars** marks accepted/rejected fitted candidates on the source
  image in both candidate modes; selecting a result row highlights its position.
  Visibility toggles do not recompute diagnostics. Markers follow source transforms,
  remain legible while zooming and clear when results become obsolete. Closing
  the results clears selection while retaining candidate markers. No fixed frame
  count or filter arrangement is assumed.

- Independent PSF **Frames** checkboxes, **Select all / Clear**, **Current frame**
  and **View result**. Diagnostics runs checked frames sequentially under a shared
  progress/cancel dialog; errors are per frame, and cancellation retains completed
  results. Each source keeps its settings, catalogue, result and failure reason
  while the workspace is open. Source replacement invalidates stale results.
  The initial MFSR reference callback has been removed; frame/filter counts
  remain arbitrary. Included in the preparing 1.3.0-rc work.

- Standalone **PSF** dock beside **MFSR**, with its own input-FITS source selector.
  Existing exclusion, per-frame assumptions, diagnostics and source
  overlay moved out of MFSR; the result window is retained. PSF owns its workers,
  signals and cleanup and can run without an MFSR panel. Included in 1.3.0-rc.

- PSF diagnostics now accepts per-reference-frame manual full-exposure stellar
  and target displacements and a source-SCI saturation threshold. Both default
  to Unknown; zero motion requires an explicit Manual selection. Valid estimates
  display a normalized experimental target kernel with dimensions, assumptions
  and provenance. Reference switching restores separate settings;
  parameter changes invalidate results. Session persistence is included above;
  MFSR assignment remains pending. Included in the preparing 1.3.0-rc release.

- Experimental instrument-independent PSF estimation API (2026-09-26), included
  in this preparing release. Supplied star candidates are fitted with a
  pixel-integrated elliptical Gaussian and explicitly specified linear motion;
  diagnostics reject masked, saturated, truncated, low-signal or inconsistent
  profiles. Unknown tracking/saturation never silently creates a target PSF.
  No DRAGONS/WSL dependency. solver integration remains pending;
  existing MFSR calculations are unchanged.
- MFSR **PSF diagnostics**: explicit reference-source command with configurable
  target exclusion, bounded automatic peak selection, per-candidate diagnostics
  and common progress/cancellation. Plateau and isolated-pixel rejection prevents
  obvious detector defects from exhausting the candidate budget. Stale results
  are discarded when the reference, source data/metadata or exclusion changes.
  Source SCI/ERR/DQ are used; manual masks are not. This diagnostic tool does not
  assign a target PSF or change reconstruction settings.
- PSF diagnostics now shows Gaussian FWHM along both axes and image-coordinate
  orientation; near-circular fits leave orientation undefined. Selecting a
  candidate displays source/model/residual stamps with shared source/model
  contrast and an explicit signed residual scale. Preview arrays are read-only
  worker results retained in sessions; rejected candidates keep available source pixels.
  This continues the PSF work within the preparing 1.3.0-rc release.

- PSF target exclusion now defaults to **Auto**, using shared mask geometry and
  background statistics to enclose the region containing the Core Search center
  with a margin. **Manual radius** retains circular exclusion. A cyan overview
  shows the applied area. **Show exclusion** is now on the PSF panel and toggles
  the outline/translucent fill on the reference image without changing exclusion
  or rerunning diagnostics. It is enabled by default; stale overlays are removed
  on source/center/settings changes. No extra viewer layer or persistent mask.
  Auto uses a clipped local background plane with contamination checks instead
  of mosaic-edge statistics; size/stability failures report the actual cause.
  Ambiguous/blended/truncated targets stop with a reason
  instead of silently falling back. This exclusion remains local to diagnostics,
  does not add persistent masks and is included in the preparing 1.3.0-rc release.

### Changed

- Renumbered the current candidate from `1.2.0-rc.30` to `1.3.0-rc` to reflect
  the new MFSR modes as a compatible feature addition. Main version numbers now
  follow the change type during prerelease development too; `-rc` marks prerelease
  status, with `.1`, `.2`, etc. reserved for repeat candidates of the same release.
  Earlier changelog entries retain their original identifiers. Application behavior
  and archive schemas are unchanged by this renumbering.

## [1.2.0-rc.30] - 2026-09-25

Local release candidate; not yet published. Bundled FITS plugin: `0.2.0-rc.3`.

### Added

- MFSR Mode selector below Backend: Classic retains existing behavior; Single-band
  uses the same solver with strict filter identity checks; Multi-band is disabled.
  Unknown filters require explicit assignment, which cannot override known filters.
  FITS band identities retain telescope/instrument and wheel configuration.
- Independent control settings per available mode, saved in sessions. Switching
  modes does not calculate or remove layers. Inputs/reference remain shared.
  Results record the selected mode and manual unknown-band identity. New recipes
  use algorithm version 2; version 1 recipes remain supported and default to Classic.
  This does not enable joint multi-band reconstruction or automatic calibration.

## [1.2.0-rc.29] - 2026-09-25

Local release candidate; not yet published. Bundled FITS plugin: `0.2.0-rc.3`.

### Added

- FITS-to-MFSR scientific metadata path: exposure and unit provenance, original
  BUNIT and reader preparation notes are retained in the cache, SRFrame and result
  source-frame records. The FITS context declares native versus assembled SCI.
  GMOS mosaics and older readers keep unconfirmed output units unknown, even if
  a source header declares units. Invalid SCI exposure does not silently fall
  back to Primary. This does not enable rate conversion or joint multi-band
  reconstruction; current numerical results and archive schemas are unchanged.

## [1.2.0-rc.28] - 2026-09-25

Local release candidate; not yet published. Bundled FITS plugin: `0.2.0-rc.2`.

### Added

- Scientific frame preparation API for the planned multi-band workflow: explicit
  signal units, exposure provenance, calibration states, target PSF and masks.
  Optional count-rate conversion transforms signal and uncertainty consistently
  and records its origin; already-rate inputs are not divided again. Unknown
  noise/PSF stay unknown. Invalid samples are masked and output arrays are copied
  read-only. This foundation is not yet connected to the UI or MFSR solver;
  existing FITS loading, reconstruction and archive formats are unchanged.

## [1.2.0-rc.27] - 2026-09-25

Local release candidate; not yet published. Bundled FITS plugin: `0.2.0-rc.2`.

### Added

- FITS HDU frame information: object, telescope, instrument, observation time,
  exposure, filter, source-HDU size/pixel scale and binning. The collapsible
  Details section includes data storage type/scaling, units, WCS, related HDUs,
  path and the separate current-layer name, size and dtype. Selected-HDU values
  take priority over Primary; absent values show a dash. Inspection runs in the
  existing background operation flow without reading image pixels; stale results
  are discarded when switching layers, HDUs or replacing the layer data.

## [1.2.0-rc.26] - 2026-09-25

Local release candidate; not yet published.

### Fixed

- Enabled Observation blocks now appear automatically when opening sessions and
  layer bundles, including older saves. Loading rebuilds every enabled layer
  after restoring its settings and view, with preparation inside the load dialog.
  Disabled layers remain disabled; selection, fonts and the MFSR panel are preserved.
- Cancelling session loading restores the previous Observation visuals as well as
  the original layers. Reapplying an active layer's saved settings no longer
  overwrites them with stale panel values. Archive formats are unchanged.

## [1.2.0-rc.25] - 2026-09-25

Local release candidate; not yet published.

### Added

- Each Observation block now has a Background On/Off control: a borderless black
  rectangle at 50% opacity, fitted around its contents. Geometry and Geometry
  side default to On; all other blocks default to Off. Measure Area fills its
  measurement rectangle. Settings persist in layer bundles and sessions, with
  compatible defaults for older saves.
- Background switches preserve content positions and the two geometry views'
  projection alignment. Block Move includes each background in its prepared
  preview and committed placement.


## [1.2.0-rc.24] - 2026-09-24

Local release candidate; not yet published.

### Fixed

- Observation labels no longer disappear when switching between VT323 and
  Michroma. Font changes invalidate stale glyph coordinates on existing text
  visuals and prepare both the displayed overlay and Block Move preview;
  Disable/Enable is no longer required. Unchanged styles, colour edits and
  position changes retain their glyph buffers.

## [1.2.0-rc.23] - 2026-09-24

Local release candidate; not yet published.

### Changed

- Geometry side replaces the ecliptic view with an orthogonal side projection
  of the unchanged telescope view. Corresponding points share a horizontal
  coordinate; the direction toward the telescope points down in the side view.
- The two diagrams are stacked vertically at one drawing scale, with equally
  wide backgrounds and aligned edges. Position and Scale in Geometry control
  the pair; Block Move on either diagram moves both. Each retains its own
  visibility, text size and line weight; Geometry info remains separate.
- Existing bundles and sessions remain loadable. Side visibility/text/weight
  are retained; former independent side placement and scale are superseded by
  Geometry's shared settings. Legacy ephemerides without an ICRF basis now also
  support the side view without a network query.

## [1.2.0-rc.22] - 2026-09-24

Local release candidate; not yet published.

### Changed

- Geometry and Geometry ecliptic use a black rectangular background at 50%
  opacity instead of outlines around individual lines. The background includes
  labels and padding, moves with the diagram, and can be grabbed anywhere in
  its free interior using Block Move. Smaller overlapping blocks keep priority.

### Fixed

- Both views mark the same telescope-relative far side with dashes. Changing
  the projection no longer reverses the meaning of solid and dashed segments.
- Geometry block bounds account for Vispy's actual vertical text anchoring,
  keeping labels within the background. Filled visuals preserve their faces,
  transparency and draw order during reuse, movement and archive restoration.

## [1.2.0-rc.21] - 2026-09-24

Local release candidate; not yet published.

### Fixed

- Geometry ecliptic rotates the whole scene so its projected direction toward
  the telescope points down, making its relationship to the telescope view
  explicit. The coma, trajectory and Sun direction preserve their shared 3D
  geometry and depth. Nearly normal sightlines retain fixed axes with an
  explicit label. Existing settings and saved ephemerides remain compatible.

## [1.2.0-rc.20] - 2026-09-24

Local release candidate; not yet published.

### Added

- Observation includes an optional Geometry ecliptic block: a J2000 ecliptic
  projection viewed from north, with schematic coma, orbital arc, Sun direction
  and a white direction ray toward the telescope. Both views share ephemerides
  and semantic colours, with independent visibility, position, drawing/text
  scales, Weight and Block Move.
- Bundles and sessions retain the projection basis and new block settings for
  offline restoration. Older archives still load; without the retained basis,
  the ecliptic block explicitly reports unavailable orientation.

## [1.2.0-rc.19] - 2026-09-24

Local release candidate; not yet published.

### Fixed

- Geometry has saturated cyan, pink-purple and yellow defaults, slightly thicker
  lines and a dark outline for contrast against bright or textured images.
  Saved user colours remain unchanged; Weight controls both strokes.
- Longer far-side dashes keep depth cues legible with the outline. Main rendering
  and Block Move preview use the same strokes and explicit drawing order.
- Graphics preparation groups short steps and avoids incidental whole-canvas
  redraws during offscreen work. Cancellation remains available between visuals.

## [1.2.0-rc.18] - 2026-09-24

Local release candidate; not yet published.

### Fixed

- Geometry and Geometry info build and update independently. Changing appearance,
  visibility or position, including Block Move fallback, replaces only that block.
  Both continue to share cached ephemerides; existing information wording is retained.
- Rapid changes to multiple Observation blocks retain all pending update scopes.
  A full settings rebuild with missing ephemerides uses the existing background worker.
- Existing layer bundles and sessions retain their component identities and settings.

## [1.2.0-rc.17] - 2026-09-23

Local release candidate; not yet published.

### Fixed

- Observation prepares changed overlay and preview graphics resources in small GUI
  steps under the existing operation dialog, before allowing Block Move. Hidden
  preview nodes are drawn offscreen so their first draw is no longer deferred to drag.
- Preview retains its translation and full scene between drags; grabbing a block
  selects prepared nodes instead of rebuilding their transforms. Original blocks
  remain visible during movement.
- Preparation supports cancellation, superseding, source removal and viewer cleanup;
  persisted session and layer formats remain unchanged.

## [1.2.0-rc.16] - 2026-09-23

Local release candidate; not yet published.

### Fixed

- Block Move explicitly requests a canvas repaint after updating preview position.
  Uniform-only movement previously could remain invisible until another repaint.
  Regression coverage checks the repaint request with a hidden Qt window, without
  forcing a screenshot or requiring the operating system to deliver a paint event.

## [1.2.0-rc.15] - 2026-09-23

Local release candidate; not yet published.

### Fixed

- Geometry and Geometry info placement accounts for measured text, including the
  Sun label, instead of fixed information-block dimensions and row spacing.
- Block Move picks near visible lines and text; empty gaps inside a block no longer
  capture the pointer. The original remains visible during dragging.
- Observation updates preserve unchanged Line/Text nodes and buffers across
  partial scene merges. Hidden preview capacity is reserved only when it grows.
- Font sizes and line widths retain fractional values for smoother controls.

## [1.2.0-rc.14] - 2026-09-23

Local release candidate; not yet published.

### Added

- Independent Geometry info block for orientation, phase and orbit explanations,
  with visibility, position, text scale and colour saved in bundles and sessions.
- A single Overlay **Block Move** mode replaces individual Move buttons. Select a
  visible block directly on the canvas, with transient hover highlighting and
  deterministic overlap selection; Measure Area is picked only along its border.

### Changed

- Geometry contains only the diagram and Sun label. Old saved settings split into
  diagram and information blocks while retaining the previous text style and visibility.
- Block Move remains enabled between drags; the original stays visible until release.
  Existing coalescing, partial commits and source lifecycle handling are retained.

## [1.2.0-rc.13] - 2026-09-23

Local release candidate; not yet published.

### Fixed

- Observation Move keeps the original block visible as a positioning reference
  while its preview moves. Release commits the new position and removes the
  preview. Technical interruption removes only the preview; no Escape action added.
- Removed the unused component-hiding state while retaining coalescing, active-node
  translation and partial coordinate commits.

## [1.2.0-rc.12] - 2026-09-23

Local release candidate; not yet published. MAGS remains disabled in the panel.

### Changed

- All Observation Move blocks coalesce mouse updates every 16 ms, retain the latest
  position and commit the exact normalized endpoint on release.
- Only active preview nodes receive movement. The original block is hidden during
  dragging; other blocks stay visible and keep their line/text buffers on commit.

### Fixed

- Cancellation and failed/stale previews restore the moved position, including the
  fallback path. Switching/removing the source restores that layer's original pan
  and zoom flags. Pending callbacks are discarded on release/cancel/cleanup.

## [1.2.0-rc.11] - 2026-09-22

Local release candidate; not yet published. MAGS remains disabled in the panel.

### Added

- Geometry Weight controls coma, orbit and Sun line thickness independently of
  drawing/font scale; layer bundles and sessions preserve it, with 100% for old saves.

### Changed

- Geometry omits its two introductory labels and duplicate UTC date, reclaiming
  their layout space while retaining phase/orientation, orbit legend and Sun label.
- Observation Move translates prepared Vispy previews without rebuilding line/text
  buffers on each mouse movement; release still commits final component coordinates.

## [1.2.0-rc.10] - 2026-09-22

Local release candidate; not yet published. FITS plugin candidate: `0.2.0-rc.1`.
MAGS remains disabled in the panel.

### Added

- Standard FITS opening through the napari menu, drag-and-drop and `Viewer.open`
  uses one centred progress dialog per batch, with reading off the GUI thread.
  Cancellation keeps completed imports; a failed file is reported while remaining
  files continue loading.
- FITS HDU switching uses the shared operation dialog and preserves the original
  image/metadata on cancellation. Removed or changed sources reject stale results.
- The FITS plugin exposes optional host/progress contracts, remains independent
  of threei, and reports reading/GMOS stages inside an existing MFSR operation.

### Changed

- HDU lists load in the background and are cached by file path, timestamp and size.
  Ordinary lists read headers; loaded GMOS mosaics prime their list without another
  assembly. Cached lists never retain image arrays.
- Session saving waits for background work in both interactive and programmatic
  use; session replacement drains FITS readers before releasing temporary sources.
- FITS panels are bound to the importing viewer when multiple windows exist.

## [1.2.0-rc.9] - 2026-09-22

Local release candidate; not yet published. MAGS remains disabled in the panel.

### Added

- Shared progress indication for MFSR, filter/display chains, Observation ephemeris,
  automatic masks and core search. Computation dialogs appear after 0.5 seconds,
  show stages and elapsed time, and use frame/iteration/region counts when available.
- Explicit MFSR and Auto masks commands use a modal dialog; automatic updates and
  interactive core search stay nonmodal. Chained jobs retain one progress window.
- Cooperative cancellation discards cancelled results and waits for a safe stopping
  point in native calls. Errors remain visible until Close.

### Changed

- Auto masks and core search run off the GUI thread; results are applied only while
  their source layer, input array and original center remain valid. Session save/open
  waits for these computations and queued UI results.
- Numba kernels for MFSR and radial profiles release the Python GIL so Qt can process
  events during native calculations. Numerical algorithms and archive formats are unchanged.

FITS-plugin integration is deferred for separate discussion.

## [1.2.0-rc.8] - 2026-09-20

Local release candidate; not yet published. MAGS remains disabled in the panel.

### Changed

- Open Session now clears and restores the current workspace in the same window,
  preserving its main panels and dock layout. A nonempty workspace offers Save and
  open, Open without saving, or Cancel; an unsuccessful save stops opening.
- Archive validation precedes replacement. Current calculations and queued results
  finish under the responsive progress dialog before old layers are removed.
- Loading errors and cancellation restore the original layer objects, controller
  settings, editable recipes, selection and camera. Previous extracted FITS remain
  available until successful replacement; repeated loads release superseded assets.
  The session file format is unchanged.

### Fixed

- Session replacement removes obsolete filter/display docks and resets MFSR
  recipes instead of leaving hidden panels or stale state in the current window.
- Dock styling refresh is deferred until Qt finishes rebuilding its layout,
  preventing unsafe child traversal during session rollback and layout restoration.

## [1.2.0-rc.7] - 2026-09-20

Local release candidate; not yet published. MAGS remains disabled in the panel.

### Fixed

- Geometry labels now use the same initial font size as the other Observation
  blocks: the shared text scale is applied once, independently of the drawing scale.
- Updating measurement-area dimensions preserves all Geometry settings.

### Added

- Independent Geometry Text Scale and colour controls for coma, orbital arc,
  Sun ray and labels. Layer Bundles and sessions preserve them; older saves retain
  their drawing scale and default to Text Scale 100%.

### Changed

- The orbital arc is about 58% longer relative to the schematic coma; the sampled
  time interval remains ±12 hours. Header/footer spacing follows text size and
  stays outside the independently scaled drawing.

## [1.2.0-rc.6] - 2026-09-20

Local release candidate; not yet published. MAGS remains disabled in the panel.

### Added

- Optional Observation Geometry block: a schematic ellipsoidal coma, a sampled
  heliocentric orbital arc and a Sun ray, projected from the observing telescope.
  North/east orientation, depth dashes, phase angle and observation time make the
  viewpoint explicit. Visibility, position, scale and Move are independent controls.
- On-demand background Horizons vectors use the emission epoch and ICRF sightline.
  Missing data and geocentric approximations are explicit; spacecraft observer
  failures do not display geometry for a substituted geocenter.
- Portable, validated ephemeris snapshots and Geometry block settings are retained
  in layer bundles and sessions, with identity checks before offline reuse.

### Fixed

- Local-first Observation measurement construction no longer queries ephemerides
  synchronously when FITS distance fields are absent. Physical sizes update after
  the background query; late results do not redraw disabled or inactive overlays.

## [1.2.0-rc.5] - 2026-09-20

Local release candidate; not yet published. MAGS remains disabled in the panel.

### Added

- Layer Bundle Save/Open now use the same centred progress dialog as sessions,
  with background archive I/O, processed-byte progress, elapsed time and cancellation.
- Cancelling a save preserves the previous `.3ilayer`; cancelling or failing a load
  removes partially restored layers and overlays and restores selection and camera.
  Results of unrelated background jobs delivered during GUI checkpoints are retained.

### Changed

- Operation dialog/control and bounded archive writing now have shared owners in
  `ui/common`. Session behavior is retained and both archive formats remain compatible.
- Layer Bundle image and settings payloads are streamed with cancellation checkpoints.
  Qt restoration remains on the UI thread; atomic replacement briefly disables cancellation.

## [1.2.0-rc.4] - 2026-09-20

Local release candidate; not yet published. MAGS remains disabled in the panel.

### Added

- Session Save/Open now show a compact window-modal dialog centred on the parent,
  with operation stages, byte-based progress, elapsed time and cancellation.
  Errors remain visible until acknowledged; successful operations close the dialog.
- Archive compression, extraction and hashing run in a background worker. Source
  editing is blocked during the operation; other workspaces remain available.
  GUI restoration yields between layers and recipe stages.
- Cancellation removes partial output and preserves the previous session file.
  Cancelling restoration closes only the new workspace. The title-bar close button
  requests cancellation; cancellation is disabled during atomic file replacement.

### Changed

- Image and FITS archive payloads are streamed in bounded blocks; saving from the
  modal UI no longer copies all image arrays in the UI thread. Existing session
  schema 1 files remain compatible.

## [1.2.0-rc.3] - 2026-09-20

Local release candidate; not yet published. MAGS remains disabled in the panel.

### Added

- File / Save Session and Open Session use self-contained `.3isession` archives:
  image layers, display state, Core Search, Observation, masks, filter/display
  dependencies, MFSR inputs/reference/settings, selection and camera.
- Original FITS files are embedded whole, retaining SCI/ERR/DQ/WCS. Sessions can
  continue processing after the original files have moved. Opening creates a new
  workspace without automatically recalculating saved results.
- Atomic writes, payload checksums and graph validation protect saved sessions.
  Failed loading leaves the current workspace untouched. Unavailable algorithm
  versions retain their images and recipes with recomputation disabled.

### Notes

- Sessions require completed calculations and available source FITS at save time.
  This first schema supports image layers; other napari layer types are rejected.
  Layer Bundle remains a separate single-layer format.

## [1.2.0-rc.2] - 2026-09-20

Local release candidate; not yet published. MAGS remains disabled in the panel.

### Fixed

- Layer Bundle saves now write and flush a temporary sibling file before atomic
  replacement; failed writes leave existing bundles intact and remove temporary files.
- Bundle loading rejects missing declared controller files, malformed controller
  objects, duplicate archive entries and mismatched image shape/dtype. Unavailable
  controller implementations emit a warning instead of silently dropping state.
- Failed layer/controller restoration removes partial layers and restores the
  previous active layer and camera. Core Search and Image Masks discard state for
  removed layers, including failed imports.
- Bundles preserve gamma, 2D/3D interpolation and RGB interpretation, plus Image
  Masks geometry, angle, name, origin, IDs and enabled state. Existing v1 bundles
  remain readable; omitted fields use the previous defaults.

## [1.2.0-rc.1] - 2026-09-20

Local release candidate; not yet published. The MAGS implementation below is
retained for evaluation, with its panel tab temporarily disabled.

### Changed

- The MAGS tab is temporarily disabled (greyed out); Classic LS remains available.

- MAGS adds a Show highlights checkbox to hide the classification overlay without
  changing the LS image or diagnostic settings; Highlight remains enabled by default.

- MAGS now defaults to Highlight: an overlay marks suspected ghost contributions,
  overlaps, and uncertain regions while preserving the ordinary LS image.
  Optional Suppress attenuates only suspected ghost-only pixels and protects
  classified overlaps and uncertain regions, including at smoothing boundaries.
- Experimental MAGS diagnostics use forward candidate rotations and sensitivity
  to six radial background hypotheses. Full-source analysis is reused for display
  changes and cropped for previews/ROI; these are heuristic classifications, not
  calibrated probabilities or a recovery of obscured structures.
- MAGS highlights follow image transforms and visibility and persist in Layer
  Bundles. New requests carry generation v3; unversioned/v2 requests retain the
  previous algorithm instead of silently acquiring the new interpretation.

### Fixed

- Opening a Layer Bundle now fits the scene after restoring its layer and
  controller state, preventing translated MFSR results from appearing as a blank
  canvas outside the previous camera view.

## [1.1.0] - 2026-08-24

### Added

- Radial Profile processing with residual, profile-division, and relative-residual
  outputs; exact-median and fast-mean backends; radius controls; and consistent
  full-frame, preview, and ROI behavior.
- A viewer-scoped Image Masks dock with manual and automatic object/trail masks,
  rotated ellipse geometry, editable names, canvas editing, and a configurable
  robust-sigma detection threshold; a session-level `Show masks` control hides
  canvas outlines and labels without changing processing participation.
- Radial Profile exclusion masks that omit enabled masked pixels from profile
  estimation while preserving their source signal in the output image.
- Layer Bundle save/open support for a portable image layer with its display,
  spatial-reference, metadata, and registered controller state.
- Layer-wide contrast controls with dock and popup workflows for active image
  layers and derived processing results.
- Per-layer Observation Overlay colors and independent rectangular measurement
  area dimensions.

### Changed

- Unsharp processing now has clearer single-scale and multiscale controls with
  reusable preview/runtime behavior and result-domain display handling.
- Derived-image tools use explicit preview, result-domain, provenance, and
  spatial-reference contracts while preserving user display controls on updates.
- Core Search supports live manual center movement and propagates committed
  center changes to dependent processing and mask controls.
- Observation Overlay rendering and lifecycle are consolidated around reusable
  internal Vispy visuals without creating user-facing overlay layers.
- Mask editing selected on processing results is redirected to the immediate
  base image layer used by Radial Profile.

### Fixed

- Auto-mask controls now become available immediately after a target center is
  committed for the selected base layer.
- Mask registry, Layer Bundle, and related viewer components clean up safely
  during Qt window destruction and repeated lifecycle teardown.
- Radial Profile cache and window semantics keep preview and ROI calculations
  consistent with the corresponding full-frame result.

## [1.0.0] - 2026-06-21

### Added

- Initial public release of the 3i local FITS analysis workspace.
- FITS image loading through the bundled `napari-fits-hdu` plugin.
- Target center search and per-layer center display state.
- Background, denoise, Unsharp, Larson-Sekanina, and experimental MAGS
  processing workflows.
- Target MFSR target-aligned reconstruction.
- Observation Overlay measurement, compass, direction, image-context, and
  processing annotations.
- In-application version label and About dialog.

[Unreleased]: https://github.com/hexopollika/threei/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/hexopollika/threei/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/hexopollika/threei/releases/tag/v1.0.0
