# 3i

3i (`threei`) is a napari-based desktop workspace for inspecting FITS images and
processing cometary and astronomical observations. It combines FITS/HDU handling,
target-center search, filtering, Target MFSR reconstruction and observation
annotations. The current workflow primarily targets Hubble Space Telescope (HST)
and Gemini/GMOS FITS data.

## Status

The current stable version is **v1.15.0**, with bundled FITS plugin **0.3.1**.
3i is intended for local research and analysis. PSF reconstruction, PSF-based
MFSR and the other modes labelled experimental retain that status.

This README describes the current application. See [CHANGELOG.md](CHANGELOG.md)
for the version-by-version history, including changes superseded by later candidates.

### PSF frame options

The **Options** column shows each frame's settings: **R** (blue) for reconstruction,
**C** (teal) for full common PSF assignment to MFSR, and **E** (purple) for extended
PSF search. Colored badges mean active; gray outlines mean off. Muted dashed
badges mean selected but inactive, for example with reconstruction off or a
non-Moffat model. Tooltips explain the state. Clicking selects the frame;
the existing controls below edit its settings. **MFSR PSF** reports actual kernel
availability separately. Badges restore from saved settings without computation.

### PSF diagnostic evidence

**PSF evidence** in the selected-frame panel and diagnostics summarizes numerical
export checks, common/section validation, unique source counts, spatial support,
motion provenance, surroundings and kernel variation from saved results.
Missing checks remain unassessed. Profile surroundings cover all diagnostic
profiles, including rejected sources. This summary does not change acceptance,
export policy or MFSR calculations. **Available (experimental)** denotes kernel
availability, not physical certification of the PSF at the target.

### PSF kernel variation

For the selected frame, **Kernel variation** in the PSF panel and diagnostics
compares the saved Common and section models across two training folds. Each
65 x 65 stationary kernel is normalized to unit sum; the reported percentage is
100 times 2 ||K0-K1|| / (||K0||+||K1||). Training-star counts and missing or
limited evidence are shown explicitly. Identical training sets are insufficient
for this comparison; distinct sets producing identical kernels give zero.

This is sensitivity to training-star selection, not a PSF confidence interval
or validation at the comet. It appears with full common MFSR assignment enabled,
uses saved results without extra fits, and does not change MFSR readiness.

### Extended PSF search

For the selected frame, enable **Extended PSF search** in
**Reconstruction (experimental)**. It is off by default. The mode adds same-cohort
starts from nested 41×41 windows, evaluates continuations on the original windows
and retains the lowest training cost before numerical validation. Refine follows
this fixed-motion selection. Distinct nested windows are required; otherwise the
diagnostic says unavailable. Search status, candidate costs and selection survive
session saving. This check does not establish a global minimum or certify the
PSF at the comet. Changing the option requires recalculating that frame.

### Denoise

NLM and TV are the primary choices. Additional modes exposes both ordered
NLM/TV combinations and experimental Starlet and Wavelet / BayesShrink.
Saved experimental choices reveal themselves on restoration.

New panels use algorithm v3; versions 1/2 remain supported. Full-source
calculation gives exact full/ROI/preview crops, with full-frame preview cost.
The native Qt form groups noise, NLM/TV and wavelet settings. Noise can be
estimated from the source, entered manually in data units, or measured in
background rectangles entered as y0,y1,x0,x1; ... (upper bounds excluded).
TV strength can be absolute or multiplied by sigma.

Starlet uses undecimated B3-spline a trous scales and soft thresholds. Set
Levels, a common threshold in scale sigma, and comma-separated Scale factors
(finest first; zero preserves that detail scale). The coarse component is
retained. Automatic noise is measured independently on each scale, inside
background regions or the full source, excluding the filter-support margins.
Regions must have sufficient interior for the requested levels. Manual sigma
uses theoretical white-noise interior gains; these do not describe arbitrary
correlated noise or reflection-boundary variance. BayesShrink uses orthogonal
db2 wavelets, selected levels and a noise multiplier; its scalar sigma assumes
white noise.

Diagnostic layers are generated on full runs: source, removed signal, and
Starlet detail scales/coarse component. They retain scientific units and spatial
transforms, survive session saving, and are removed when disabled on a full run
or when their filter is removed. NaN/Inf input remains unsupported.
The modes have synthetic and multi-4 numerical checks, but no optimal setting
or physical-detail/photometric certification. Inspect the removed signal:
strong suppression can attenuate faint jets.

### Experimental Multi-band MFSR

Select **Multi-band + PSF (experimental)** in MFSR with at least two confirmed
filters and a current assigned target PSF for every frame. Choose one shared
component, or two with at least three filters, set **Band coupling**, and explicitly
confirm an unchanged scene across exposures. The calculation produces separate
independent and joint images for every filter on one grid, with per-filter
sensitivity and forward residuals. Use saved PSF comparison within a filter to
inspect the effect of coupling. Zero coupling gives the independent controls.

MFSR **Settings** offers **Auto — starting profile** and **Manual**. Auto applies
mode-specific count-based presets; editing a profile parameter selects Manual.
Select Auto to reapply the starting profile. In Multi-band, **Coupling profile**
offers No coupling (0), Weak (0.003), Moderate (0.01), Strong (0.03) and Custom.
Selecting a coupling profile immediately changes only μ, retaining scale,
regularization, component count and Auto/Manual. Editing μ selects Custom and Manual.
Auto selection updates retain the chosen coupling. Strong coupling is experimental;
compare per-band residuals against independent controls. PSF presets start at scale 1 when a
band has fewer than four frames or visible filter hints are incomplete; otherwise
scale 2. For 2r/2g/2i the initial profile is scale 1, regularization 0.01, one
component, with Weak coupling selected initially. These are starting heuristics, not fitted optima:
shifts, noise and PSF quality are not assessed. Inspect convergence and residuals.
Solver/backend and the scene-assumption checkbox remain explicit. Sessions restore
the exact saved values; older sessions open in Manual.

**Spatial regularization (experimental)** is an explicit opt-in for both PSF modes.
Regularization is the core λ; background λ starts at 0.03, with a protected radius
of 64 and a smooth transition of 32 native pixels around the actual target centre.
Auto never enables this option. The map is shared across filters and applies to
both independent and joint results. Background λ must be at least core λ.
Stronger smoothing can broaden or suppress thin jets. Keep results, switch the
option off, rerun, and compare within the same filter and variant for a uniform
control. **Compare saved PSF reconstructions** shows the λ maps and boundaries.
Parameters and map interpretation are preserved in sessions; old recipes start
with this option off. This remains experimental: exact-PSF synthetic controls do
not establish the reliability of faint structure in real observations.

Known counts/exposures and uncertainty weights convert to instrumental rates;
background remains in the input. Spectral weights come from independent scenes
and include instrument throughput/background. They are not calibrated colours.
Recipes v7 preserve kernels, spatial parameters and offline replay; saved v5 recipes retain uniform regularization. This is an experimental model;
passing the numerical solver checks does not establish the PSF at the comet.

### Source artifact masks

Draw masks on each original FITS in the **masks** panel. **Use image masks**
in MFSR and in the selected frame's PSF settings applies enabled masks, together
with source ERR/DQ. It defaults on for new calculations; older saved calculations
restore their previous behavior. Display visibility and mask names do not affect
the calculation, and masks are not transferred between frames.

MFSR assigns zero weight to excluded samples in classic, single-band + PSF,
multi-band joint and independent controls. It retains the original SCI values;
the result can still reconstruct the excluded area from other exposures and
regularization. PSF excludes masked pixels from detection/registration and rejects
affected stellar fitting windows. Inspect the remaining accepted/heldout stars:
masking can reduce the evidence for a section or make target PSF unavailable.

Changing a source mask requires recalculating PSF where mask use is enabled,
then MFSR. Snapshots and excluded counts are saved with results; selecting an old
result cannot silently reuse a kernel with changed masks. Historical results stay
saveable. Mask-enabled MFSR recipe versions8/9/10 and PSF schema9 carry the new
contracts; older recipes remain readable with masks off when settings are absent.

### Experimental stationary PSF reconstruction

In **PSF → Current frame settings**, select **Moffat + trail**, enable
**Reconstruction (experimental)** and run **PSF diagnostics** for the checked
frames. Settings remain individual to each frame. **Fixed motion** is the default;
**Refine from stars** also fits a shared trail length and angle using training
stars only. This refinement is a model correction, not measured telescope telemetry.

The result dialog shows stationary PSF previews and heldout residual checks for
two complementary training subsets, both common and per detector section.
Reconstruction uses the sections intersecting the 97-pixel target neighbourhood,
contained accepted Moffat profiles, and supplied variance. It retains failed checks
and reports insufficient stars. Other detector sections are outside this local
model; sections with incompatible native pixel scales/orientations are unsupported.
Stars can lie far from the target within a section; passing these checks does not
by itself establish the PSF at the comet.
Fold previews remain validation diagnostics. A separate **Full common / target**
model fits all eligible stars in the selected sections. To assign its stationary
kernel, check **Use full common PSF for MFSR** in each frame's reconstruction
settings. An existing current full model is reused; run diagnostics if it is absent
or stale. Assignment requires a numerically valid full fit
and both numerically valid common validation folds. Heldout failures, training
identities, finite-aperture energies and geometric support at the comet remain
visible; coverage does not certify the target PSF. Manual nonzero target
motion blocks stationary export. Saturation, model ambiguity and generalization
to other nights/instruments remain scientific limitations.

Motion metadata are normalized at the FITS boundary. The initial automatic reader
supports the verified Gemini/GMOS seqexec `20250625-bf7bc72f` rate convention.
Other inputs can use explicitly supplied manual stellar displacement. Unknown
rate units, unknown coordinate frames or absent rates do not receive guessed values.
For known FK5 rates, a missing differential-rate equinox uses **assumed J2000**
with a persistent warning and conditional status. **Manual FK5 equinox** overrides
this assumption on recomputation. `TRKEQUIN` is not treated as proof of the rate
equinox; fit quality never selects an equinox automatically. APPT uses the exposure
midpoint without equinox substitution. SCI/PRIMARY timestamp discrepancies remain
reported in the reconstruction evidence.

PSF session schema 10 preserves the full model, kernel, anchor positions,
explicit assignment and extended-search evidence. Versions 1–6 open with
reconstruction disabled; version 7 retains its folds with no full model and
export disabled. Versions 8–9 restore with extended search off. Loading never
fits missing models or queries metadata.
Independent training models share the bounded PSF worker pool and its cancellation
and progress dialog. Reconstruction adds substantial computation after star fitting.

Checks on selected observations do not establish a universal PSF at the target.
Refinement is not uniformly better; sparse section samples and differences
between training folds remain explicit. Validate independently on the current
observations and compare reconstruction residuals before interpreting structure.

Multi-band MFSR uses instrument-independent frame preparation with explicit units,
uncertainty conversion, masks and PSF validation. FITS exposure/unit evidence and
reader preparation notes travel through the MFSR cache into each result's
source-frame metadata. Changed or unconfirmed array units remain unknown.
The experimental panel mode produces joint and independent per-filter results.

**MFSR → Frames** shows target PSF availability for each source: **Available**,
**Missing**, or **Stale**. Select a row for the source FITS/HDU, provenance or
the reason a PSF is unavailable. Status is checked against the source and
diagnostic settings; external file changes are detected during periodic refresh.
This is diagnostic information: current Classic/Single-band MFSR does not use
PSF kernels, and missing PSF does not disable these modes. PSF processing
checkboxes remain independent of MFSR inputs.

**Mode → Single-band + PSF (experimental)** reconstructs one-filter inputs using
their individual target PSFs. Every selected frame must have an available kernel;
missing/stale diagnostics or failed inputs stop the run with an explanation.
The mode provides **Solver**, **PSF iterations** and **Regularization**.
**Keep as a new comparison result** is enabled by default for PSF runs. Run the
same frames at different explicit regularization values, then open **Compare
saved PSF reconstructions**. The dialog has zoom/pan tools, matched scene displays,
B − A differences, radial profiles, unsubtracted aperture sums divided by scale²,
and weighted forward residuals per input. Comparison requires identical sources,
fixed centres, output grid, observed samples and effective weights/masks. Exact
kernels, parameters and forward evidence survive session save/load, including
relocated archived sources. Old outputs without evidence need a new calculation.
The default remains λ=.01; .003 for g/i/r and .03 for u are optional experiment
settings from the current eight-frame study, not automatic presets. Joint
registration remains future work; Multi-band is a separate experimental mode.

New panel settings select **CG + PyAMG** with a maximum of 500 iterations;
**CG** remains available. Both solve the same weighted PSF model. PyAMG is
included in the project dependencies; an unavailable installation produces an
explicit error, never a silent solver switch. Drizzle backend,
pixfrac and IBP controls do not apply. Classic and Single-band remain unchanged.

This mode assumes comparable calibrated surface brightness in the input arrays:
it does not normalize exposure, transparency, gain or background between frames.
Effective PSFs are linearly interpolated on each source's fine grid; their existing
pixel integration and tracking are not applied again. This interpolation is an
experimental approximation, not a measured subpixel PSF. Per-section WCS is used
when supplied by the FITS reader. Samples without full PSF support are excluded.
Large operator allocations stop with a request to reduce ROI or scale.

Results report the actual solver, iteration count, convergence, independently
recomputed relative normal residual and weighted data residual. Both solvers
use tolerance 1e-8; **PSF iterations** is a cap (1–10000), not a promised number
of iterations. Increasing the cap does not change regularization. Reaching the
iteration limit is reported explicitly. **Show weight** displays adjoint
sensitivity for this mode, not output inverse variance. Weakly supported regions
depend strongly on regularization; stronger sharpening is not proof of real detail.

Exact used kernels, provenance and solver parameters are retained in result
metadata and session recipes. Selecting a saved result reuses its recipe kernels
for another run; selecting source layers uses current PSF diagnostics. A changed
source or target center invalidates reuse. Saving a resumable session with such
a stale reconstruction recipe requires rerunning it first. Loading a session does not query Gaia
or fit stars. Older CG recipes keep their original solver and iteration cap;
PSF recipes explicitly record the solver and iteration cap. Unknown algorithms remain
viewable without recomputation. Preparation and solving run through the existing
progress/cancellation workflow; an individual native multigrid setup call finishes
before its pending cancellation is handled. Multi-band reconstruction is available
through the separate experimental mode described above.

PSF profile fitting reuses unchanged profile calculations during optimization
and window diagnostics. All starts, subpixel integration and quality checks are
retained. This optimization does not change profile acceptance or export policy.

**PSF → Window** offers **Fixed 65** (default) and **Auto** for Moffat.
Auto chooses the largest admissible 41/49/57/65-pixel window before fitting,
respecting frame/section edges, other candidates, ERR/DQ and target exclusion.
A failed fit never triggers a smaller-window retry. Gaussian (legacy) keeps its
previous windows; the Window control is disabled for that model.

Results show independent **Profile check**, **Stability** and **Surroundings**.
Stability compares the fitted shape with a 41-pixel window, accounting for shared
pixels. An unreliable comparison is **Not assessed**, not a shape rejection.
Surroundings checks a 97-pixel context for outliers and structured residuals;
**Incomplete** means some context pixels are unavailable, including outside the
source section. These informational warnings do not change accepted-profile
counts and do not establish a target PSF. Thresholds are conditional on the fitted
model and noise estimates, not calibrated probabilities of contamination.

**View result → Preview model → Surroundings 97** displays the source context and
predictive residuals, with cyan fitting and yellow verification outlines.
Unavailable pixels are magenta; they do not enter the checks. No 97-pixel refit
is performed. Sessions preserve window choices and assessments; older schemas
without window choices retain fixed windows and saved results without recomputation.

**PSF → Model** defaults to **Moffat + trail** for new frames. It fits a circular
Moffat core convolved with a uniform linear trail, integrated over detector pixels.
**Gaussian (legacy)** is an explicit alternative retaining the earlier Gaussian
diagnostics and experimental target-kernel path. A failed Moffat fit is reported
with its reason (including the parameter that reached a bound); there is no
automatic switch to Gaussian.

Individual Moffat profile fits describe stars and do not infer target motion.
To assign a stationary Moffat target kernel to MFSR, use the separate experimental
reconstruction and full common assignment described above. In Gaussian legacy
mode, a target kernel requires explicit stellar/target
motion, a saturation threshold and consistent star fits. **Frame PSF parameters** provides independent Unknown /
Manual choices for tracking and saturation. Enter stellar and target ΔX/ΔY over
the full exposure, in source SCI pixels (+X right, +Y down); manual zeros explicitly
confirm no motion. Vectors up to 32 pixels are supported; the original Gaussian
fitting window grows with the supplied displacement. Entered stellar motion is
independent of the descriptive trail fit and is never filled automatically.
The saturation threshold must use the loaded SCI signal domain after reader
transformations, not an unconverted raw detector limit. Each reference frame
keeps its own values while the workspace is open; a different source path/HDU
starts unknown. Changing parameters invalidates the previous result.
In Gaussian legacy mode, with sufficient consistent profiles and both assumptions supplied, the results
show an experimental normalized target PSF, its dimensions and provenance.
These parameters and available kernels are saved in sessions and can be used by the experimental Single-band + PSF mode.
**View result** opens on the primary model. **Preview model** also offers
Gaussian + trail, comparison Gaussian and the original Gaussian fit. Preview
selection changes only the inspected model and residual image; table checks,
counts and source markers continue to describe the primary model selected in
the PSF panel. Moffat is calculated in Moffat mode; selecting its preview on an
older or Gaussian-only result explicitly reports that it was not calculated.

Comparisons use the same selected source pixels, planar background and uncertainty
weights. Moffat reports core FWHM, gamma, beta with a conditional error, fitted
flux fraction inside the window, trail length (up to32px), image-coordinate angle,
integrated flux/error, chi-square and BIC difference against Gaussian + trail.
The BIC penalty includes Moffat's extra parameter. Gamma is not Gaussian sigma.

Numerical convergence is separate from the descriptive shape check. Acceptance
requires integrated flux/error ≥20, chi-square/dof ≤2, maximum absolute
standardized residual ≤8 and at least99% of the Moffat model flux in the window.
The Gaussian trail comparison retains its four-sigma support check. These are descriptive checks,
not proof of a physical PSF. Supplied variance is used without rescaling; when
absent, border noise is estimated and explicitly labelled. Calibration errors,
correlations and unresolved blends can invalidate the model assumptions.
Section crossings, masked pixels, known saturation and overlapping candidate
stamps are excluded. Larger stamps can exclude more candidates than the original
Gaussian fit. Stars counts, source markers and section summaries follow the
primary diagnostic model. In Moffat mode, section widths describe the circular
core FWHM before the trail, angles describe the trail, and Gaussian RMS/covariance
statistics are blank.

Model fitting runs with **PSF diagnostics**, under the same progress/cancel
dialog. Moffat profiles within a frame run on up to four workers, selected
according to CPU availability and candidate count. Frames remain sequential;
progress counts completed profiles while results retain source order.
Cancellation reaches the fitting iterations in every worker. BLAS threads are
limited during fitting to avoid nested parallelism (`threadpoolctl` is included
in both installation manifests); original limits are restored after workers stop.
Concurrent diagnostic batches wait for one another, including across windows.
Parallel stellar fitting preserves its scientific models and acceptance thresholds.
Full diagnostics on two tested Gemini u frames took about40 seconds per frame
on the development machine; timing depends on hardware and the profiles. These
times exclude the additional experimental stationary reconstruction.
PSF session version7 retains the per-frame model, comparisons and previews.
Versions1–4 remain readable as historical Gaussian results/settings; they are
not silently reinterpreted as Moffat. Choose Moffat and rerun diagnostics to
calculate it. Loading a session never starts fitting or queries Gaia.

The legacy target-kernel model is Gaussian, not an empirical PSF;
the separate **PSF** dock, next to **MFSR**, offers **PSF diagnostics** for its
checked **Frames**, independently of MFSR selection. The frame table separates processing from inspection: checkboxes choose inputs
for the next run; clicking any row displays its settings, result and markers,
including unchecked frames. **Select all** and **Clear** change only the checkboxes.
There is no separate Current frame dropdown. Arrow keys move between rows.
Initially all eligible FITS inputs are checked; after an explicit selection edit,
newly added inputs remain unchecked. The current source is preserved when possible,
otherwise an eligible active source or the first source is selected.

The table shows Frame, Filter, Status, accepted/fitted profiles (Stars), and target
PSF availability (Yes/No). Filter names use existing metadata/header summaries;
missing values appear as —, without reading files merely to browse the table.
Full names and details are available in tooltips. The selected frame's summary
appears below the table. **Diagnostics done** means profile fitting finished,
not that a target kernel is available. A separate **Target PSF** block lists
availability and its reasons, followed by the experimental model limitations.

**View result → Sections** shows reader-section boundaries, the target center,
profile orientations, per-section widths/residuals/scatter and up to five nearest
accepted profiles per section with their distances. These are descriptive
comparisons, not a local or spatially varying PSF estimate. Geometry groups used
for Gaia registration are distinct from reader sections. The source overlay
also shows section boundaries with **Show stars**.
Profiles whose extraction stamp crosses a section boundary, an overlap or an
uncovered area cannot contribute to newly estimated kernels; their fitted
previews remain inspectable. The current MFSR target ROI is displayed only for
its reference frame; reopen the result after changing the ROI. No ROI projection
onto other inputs is inferred. Sessions preserve diagnostic geometry (PSF
extension v3); v1/v2 remain readable and need a diagnostic rerun for section maps.

Candidate mode, Auto/Manual exclusion, manual radius, tracking and saturation
belong to each frame separately. Switching the current frame restores its settings,
result and source markers without recalculation. **View result** reopens its table.
**PSF diagnostics** processes the checked frames sequentially through one shared
progress/cancel dialog; its title identifies the frame and position in the queue.
Each frame gets its own result or error in the list. A failed frame does not stop
the others. Cancellation retains completed results and marks unfinished frames.
Clear/unchecking preserves stored results; source replacement or changed settings
invalidates the affected diagnostics. Sessions preserve these settings and completed results, including unchecked frames. There is no fixed number of frames or filters.

Auto/Manual exclusion, Show exclusion and frame parameters are on this dock.
Measurements and kernel previews remain in a separate results window.
Set a Core Search target center for each frame to be processed. **Target exclusion → Auto** is the default:
the connected central region is enclosed by an ellipse with a safety margin.
Inspect the cyan outline and translucent fill on the reference image.
**Show exclusion** on the PSF panel is enabled by default and toggles this source
overlay without changing exclusion or rerunning diagnostics. The result overview
keeps its outline as a record of the calculation. The area is an estimated
boundary, not a measured physical edge of the coma. Auto estimates a local,
clipped background plane around the center and rejects unstable or contaminated
backgrounds; it does not use a single level from the mosaic edges. If detection is ambiguous,
the command explains why and asks for **Manual radius**, without silently using
a fixed circle. Manual radius keeps the previous circular exclusion in source
pixels. In **Candidates → Image peaks**, the command reads source
SCI/ERR/DQ and finds up to 64 candidate peaks and opens a table of profile checks, coordinates, residuals, SNR and Gaussian
FWHM along both axes. The angle is measured from +X toward +Y in the input array
(modulo 180 degrees), not on the sky; nearly circular profiles have no angle.
Select a row to compare its source pixels, fitted model and signed residual.
Source/model share a linear intensity scale; residuals use a symmetric scale
(blue negative, red positive). Failed fits retain source previews where available.
It uses
the common progress/cancel dialog. Display filters are not used. Enabled image masks
are applied when Use image masks is checked for that source frame.
**Candidates → Gaia catalogue** is the default. **PSF diagnostics** obtains the
catalogue for each checked Gaia frame, using this window's query cache before
contacting the server, then matches stars and measures their profiles in the
same progress/cancel operation. A catalogue error affects only that frame;
processing continues with the others, without falling back to Image peaks.
Opening the panel or switching frames never initiates a network request.

The **Gaia DR3** block reports acquisition results, cache use (server not checked),
errors, source count and retrieval time; the progress dialog reports the active
acquisition/fitting stage. **Additional settings → Request Gaia again** explicitly
bypasses the cache for the inspected frame and invalidates its previous diagnostics.
A failed forced request retains the previous catalogue with an explicit error.
The shared query cache holds up to 16 complete fields per window; sources retain
their individual catalogue snapshots when switching frames.

The field is computed from each source section's WCS, including trim, binning,
orientation and placement in a mosaic. Missing section geometry prevents the
query instead of substituting the mosaic's reference WCS. The status separately
identifies header coordinates as unverified until diagnostics checks them.
In Gaia mode, positions are propagated to the observation epoch;
sources without known proper motion are excluded. SCI timestamps take precedence,
with half the exposure added when available; discrepancies with PRIMARY are
reported. Parallax and perspective motion are not modelled.

Gaia mode first builds an object catalogue independently of Gaussian PSF fitting.
A filtered detection copy, local background/noise estimates and connected footprints
group repeated maxima along a stellar trail. Significant neighbours, multiple
cores, unstable centers, section edges and masked neighbourhoods are excluded.
Ambiguous blends are withheld; this is not a complete deblending implementation.
SCI/VAR/DQ remain unchanged, and profile fitting still uses source uncertainties.

Matching estimates translations for groups of equivalent section WCS, bounded
to ±128 source pixels per axis. Objects are split before registration: one subset
supplies anchors, the other checks the resulting shift without refitting it.
At least four anchors and three held-out matches are required, with RMS at most
one pixel and adequate spatial extent. Ambiguous matches and unverified groups
are excluded; there is no fallback to image peaks. The search retains up to 2000
objects across sections, uses up to 128 training centers per WCS group, and fits
up to 512 unique catalogue matches. Rejection and budget counts appear in diagnostics.

Only after successful registration are matched objects checked for PSF shape.
Consequently, Gaia can identify objects even when no Gaussian profiles are accepted
and Target PSF remains unavailable. The result table adds Gaia source ID, object
centroid match residual and geometry group. A good position does not certify a
usable PSF shape. Saved older diagnostics remain historical results; rerun
PSF diagnostics to use the new method. Matching does not remove the tracking, saturation or profile
consistency requirements for target PSF. Refreshing Gaia invalidates old diagnostics.
Source pixels, FITS headers and historical MFSR/Observation WCS paths are unchanged.
**Show stars** (enabled by default) marks candidates from the last successful
diagnostics on the selected source image: green circles for accepted profiles,
orange crosses for rejected profiles, and a yellow square for the selected
table row. These are fitted candidates, not every source in the downloaded
catalogue; Image peaks mode does not identify catalogue stars. Markers keep a
fixed screen size while following the image transform. Visibility changes do
not rerun diagnostics or move the camera. Closing the results clears selection
but retains the candidate markers; switching sources restores their saved markers,
while changed diagnostic inputs clear the affected result. This works per source regardless of frame count, filter grouping
or telescope.

**Save Session** includes PSF frame selection, current frame, individual settings,
visibility switches, Gaia catalogues, registration reports, exclusion geometry,
profile previews and an available target kernel with its provenance. **Open Session**
restores these without network requests or fitting. Markers reappear for the current
frame; **View result** opens the restored table. Arrays are separate checksum-verified
NumPy payloads, linked to the archived original FITS and HDU rather than its old path.
Failed or cancelled loading restores the previous workspace's PSF state too.
Sessions retain the inspected frame independently of checkboxes.
Version-1 PSF sessions remain readable; sessions without PSF data use initial settings. Saving waits for running
diagnostics; an in-progress calculation is not a resumable checkpoint.
PSF import, empirical/spatial target kernels and independent tracking verification remain pending.
DRAGONS and WSL are not required dependencies of this path.

## What it does

- Opens FITS images and switches between their HDUs, with frame information.
- Finds and marks target centers with Core Search, including manual adjustment.
- Provides background, denoise, Unsharp, Larson-Sekanina and Radial Profile tools.
- Reconstructs target-aligned images with Target MFSR.
- Creates manual and automatic object/trail exclusion masks.
- Adds measurement, compass, Sun-direction, information and geometry overlays.
- Saves one image result as a Layer Bundle, or a processing workspace as a Session.

## Important changes since v1.0.0

- **Resume processing:** self-contained sessions retain source FITS and editable
  processing settings; opening replaces the current workspace in the same window.
- **Portable results:** Layer Bundles preserve image data, display, spatial
  reference and layer-owned settings. Imported results are fitted into view.
- **Responsive operations:** long processing, archive I/O, FITS import and HDU
  switching share progress indication and cancellation.
- **Observation:** linked front/side geometry views, independent Geometry info,
  per-block backgrounds and a universal Block Move mode are available. Saved
  enabled overlays appear automatically on load; changing fonts no longer requires
  Disable/Enable to restore labels.
- **Processing and display:** Radial Profile, exclusion masks, improved Unsharp
  controls and layer-wide contrast controls are available.
- **FITS inspection:** the HDU panel shows observation and image information,
  with additional fields under Details.
- **MAGS is temporarily disabled:** its tab is greyed out. Classic LS remains
  available; see the limitations below.

## Getting started

3i is currently run as a local application from a Python environment with napari and the project dependencies installed.

### Conda recommended

```bash
git clone https://github.com/hexopollika/threei.git
cd threei
conda env create -f environment.yml
conda activate threei
python main.py
```

The conda environment installs the bundled FITS HDU napari plugin from `napari-fits-hdu`. This path is recommended for napari, Qt, and scientific-image dependencies.

Both installation lists include `astroquery` for Horizons ephemerides. Live
Horizons and Gaia queries require network access; saved compatible ephemerides
and self-contained sessions can be reused offline.

### Pip alternative

Use this path only inside an existing Python 3.12 virtual environment. The conda path is recommended for most users.

```bash
git clone https://github.com/hexopollika/threei.git
cd threei
python -m pip install -U pip
python -m pip install -r requirements.txt
python main.py
```

Open a FITS file in napari, choose the relevant image layer, mark or confirm the target center with Core Search, then apply processing tools and observation overlays as needed.

## FITS import and frame information

Open FITS files through **Open Files**, drag-and-drop or `viewer.open`. Standard
imports use one progress dialog per batch. Reading and GMOS mosaic assembly run
in the background. Cancelling keeps files already imported; an error in one file
is reported while the remaining files continue loading. Explicitly selecting a
different reader or requesting a stack retains napari's normal opening behavior.

The **FITS HDU** panel follows the selected FITS-backed layer. Its selector changes
HDU with progress indication; cancellation preserves the previous image and
metadata. HDU lists are cached, and inspecting an already loaded GMOS mosaic does
not assemble it again.

Raw GMOS amplifier images now receive serial overscan subtraction and conversion
to electrons using dated amplifier gain/read-noise tables from DRAGONS. Unknown
configurations fail explicitly. Amplifier medians are no longer forced to match:
real background differences remain visible. The assembled image retains detector
pixels without geometric interpolation. Inputs carrying external processing
markers are preserved without applying this preparation again; unconfirmed steps
remain unknown.

**Calibrate GMOS…** in FITS HDU accepts a processed native-amplifier master bias
and a normalized flat, then saves a **new FITS** with SCI, VAR, DQ and calibration
provenance. Open that file to use it for PSF/MFSR. The original image is unchanged;
existing output files are never overwritten. Leave both fields blank to export
overscan/gain preparation only. A flat requires a bias. Masters must match the
instrument, detector, readout, binning and amplifier footprint; flats must also
match the filters. Building masters from raw calibration exposures is not included.
The shared progress dialog supports cancellation before final file publication.

The panel reports `partial` when bias/flat corrections are missing. Variance is an
estimate from signal, read noise, overscan and available master uncertainties;
missing master variance is recorded explicitly. Shared row errors from overscan
are not represented as covariance. Saturation DQ identifies the ADC limit; the
complete-limit claim is restricted to the supported binning branch (including
these 2×2 GMOS frames). Fringe/QE correction, cosmic-ray cleaning and geometrical
resampling are not performed. This is not a replacement for a complete DRAGONS
reduction.

Older sessions keep their saved images. Before recomputing PSF/MFSR for a GMOS
layer made by the old reader, reopen its source FITS as a new layer. This prevents
mixing an old displayed image with newly prepared source pixels. Newly exported
calibrated FITS files remain usable after session restore without the master files
and without applying the corrections twice.

The main information table shows:

| Field | Meaning |
| --- | --- |
| Object | Observed target from the FITS header |
| Telescope / Instrument | Telescope and instrument identifiers |
| Date / Time | Observation time and declared time scale; an absent time scale is identified explicitly |
| Exposure | Exposure duration in seconds |
| Filter | Filter or filter combination |
| Size (HDU) | Source-HDU dimensions, with width first for a 2D image |
| Scale (HDU) | WCS projection-plane pixel scale in arcsec/pixel, when available |
| Binning | Detector binning recorded in the header |

Expand **Details** for HDU identity, detector, stored data type and scaling, signal
units, WCS, related SCI/ERR/VAR/DQ HDUs, full path and the current layer's name,
size and dtype. Text values can be selected and copied. Long values wrap, and the
panel scrolls vertically when space is limited.

Selected-HDU values take priority, with missing observation fields supplied by
Primary Header where possible. Missing values appear as `—`. Frame information
reads headers in the background without loading image pixels. It updates when
selection, HDU or the selected layer's data changes.

**Source-HDU information and processed-layer properties are different.** For an
MFSR or filtered result, exposure, HDU dimensions and HDU scale describe its linked
source FITS, not a new exposure or the reconstructed grid. Details lists the current
layer's dimensions and dtype separately. A Layer Bundle does not embed the source
FITS file; source inspection requires that file to remain accessible. Sessions
embed their source FITS.

The bundled plugin also works in ordinary napari. Background progress integration
described here is provided by the threei host.

## Processing, centers, masks and display

Use **Core Search** to find or mark the target center. Manual center movement
updates dependent processing and mask controls when committed. Center display
state belongs to each image layer.

**Radial Profile** supports residual, profile-division and relative-residual
outputs, with exact-median and fast-mean backends and radius controls. New calculations
use a continuous PCHIP model at the effective squared radii of measured rings;
version 1 session recipes retain their original stepped model. Full-frame,
preview and ROI processing use consistent profile/window semantics. Enabled
exclusion masks omit their pixels from profile estimation while preserving the
source signal in those regions of the output.

**Image Masks** supports manual and automatic object/trail masks, rotated ellipses,
editable names and canvas editing. Automatic detection has a configurable
robust-sigma threshold and becomes available after the target center is committed.
When editing masks from a processing result, the tool uses the immediate base
image used by Radial Profile.

**Show masks** hides or shows mask outlines and labels across the workspace.
Hiding them does not disable their participation in processing; use the individual
mask's enabled state to control exclusion.

**Unsharp** has single-scale and multiscale controls with preview support.
Layer-wide contrast controls are available through the dock and popup workflows.
Processing-result updates preserve user display controls.

**Target MFSR** provides target-aligned reconstruction. **Mode**, below Backend,
selects **Classic** (the existing algorithm, also used by old sessions) or
**Single-band** (the same reconstruction restricted to one identified filter).
The filter identity includes telescope/instrument and filter-wheel configuration;
matching short names across instruments are not treated as equivalent. An unknown
filter requires an explicit **Unknown band** identity, such as
`Gemini-South/GMOS-S:g_G0325`. This assignment applies only to unknown filters and
never overrides a known filter. Mixed known bands are rejected in Single-band.
**Multi-band** provides experimental joint reconstruction with an explicit stationary-scene assumption.

Switching modes does not run a calculation or remove results. Each mode retains
its numerical/output/weight/backend controls, including the unknown-band assignment;
input selection and reference remain shared. Sessions save both mode settings,
while result metadata and recipes retain the mode used for that calculation.
Single-band does not normalize exposure, match PSFs or perform photometric calibration.

Sessions retain its inputs,
reference and settings so a saved result can be selected and recomputed when needed.

### MAGS availability

The experimental **MAGS** tab inside Larson-Sekanina is currently disabled
(greyed out). **Classic LS remains available.**

The retained experimental implementation defaults to Highlight: it preserves the
LS image and marks suspected ghost contributions, overlaps and uncertain regions.
Its optional Suppress mode attenuates suspected ghost-only regions; Show highlights
controls overlay visibility without changing the LS image. These are heuristic
classifications based on background assumptions, not calibrated probabilities
or recovery of obscured structures. They are described here for existing saves
and evaluation, not as controls currently available in the panel.

## Saving results and resuming work

Choose the format according to what you want to retain:

| Format | Use | Contents and opening behavior |
| --- | --- | --- |
| `.3ilayer` — Layer Bundle | Export one selected image result | Image data, display, spatial reference, metadata and supported layer-owned state; adds a layer to the current workspace |
| `.3isession` — Session | Resume processing across a workspace | Images, original FITS, settings and processing recipes; replaces the contents of the current window |

### Layer Bundles

Use **File → Save Layer Bundle...** for the selected image and
**File → Open Layer Bundle...** to import it. Bundles retain display settings,
including gamma, interpolation and RGB interpretation, plus supported Core Search,
Observation and mask state. Masks retain geometry, angle, names and enabled state.
The loaded result is fitted into view, including translated MFSR results that
would otherwise fall outside the previous camera view.

A bundle is a single-layer result, not the complete processing workspace or a
copy of its source FITS. Use a session to retain source files and editable recipes.
Older supported bundles remain readable, with defaults for omitted fields.
Unavailable controller implementations produce a warning.

### PSF MFSR preparation reuse

PSF operators cache kernel FFTs for repeated iterations. Single-band + PSF and
Multi-band retain one prepared input set per window, within a 256 MiB budget.
Changing regularization or band coupling reuses preparation when source pixels,
weights, PSF, WCS, centers and band/exposure metadata are unchanged. The optimizer
still solves each requested reconstruction with the same objective and tolerance;
results and AMG hierarchies are not retained by this cache.

### Sessions

Use **File → Save Session...** to save a self-contained workspace. Saving waits
for current calculations and queued results to finish. Sessions include image
layers, complete original FITS, display settings, Core Search, Observation, masks,
filter/display chains, MFSR inputs/reference/settings, selection and camera.
Original FITS must be accessible when saving; after saving, they can be moved
without preventing the session from continuing processing.

New sessions use archive schema 2: MFSR forward diagnostics are stored as shared
binary arrays, reducing JSON size and load/save work without changing precision.
Schema 1 sessions remain readable. New schema 2 files require the updated reader;
single-layer bundles retain their previous format. Saved diagnostics remain
available for offline comparison without recomputing MFSR.

**File → Open Session...** loads into the **current window**, retaining its dock
layout. For a nonempty workspace, choose **Save and open**, **Open without saving**
or **Cancel**. A cancelled or failed requested save stops opening. The archive is
validated and current work is allowed to settle before replacing the workspace.

Saved processing results are restored without automatically rerunning filters or
MFSR. Edit filter parameters, or select an MFSR result and run it, to continue.
**Enabled Observation blocks are rebuilt automatically**, including graphics
preparation inside the loading dialog. Disabled overlays remain disabled; no
Disable/Enable toggle is needed. This also applies when opening a Layer Bundle.

Sessions currently support image layers only; other napari layer types are rejected
on save. Supported mask and annotation state is stored with its owning image.
If an algorithm version is unavailable, saved images and recipes are retained,
but recomputation for that unavailable version is disabled.

### Safe saving and cancellation

Session and Layer Bundle save/open commands show a centred progress dialog with
stages, processed data volume and elapsed time. The workspace being saved or
loaded is protected from editing; other workspace windows remain usable.

Cancelling a save preserves an existing file at the chosen path and removes
partial temporary output. Cancellation is briefly disabled during the final file
replacement. Cancelling or failing a bundle load removes its partial layer while
preserving existing layers, selection and camera.

Cancelling or failing session replacement restores the previous layers, settings,
processing recipes, selection, camera and enabled Observation visuals. Recovery
finishes before the dialog closes. Repeated successful loads release the previous
session's temporary FITS only after the replacement succeeds.

## Observation overlays

Enable **Observation** for the selected image to show measurements, compass and
direction annotations, image information and processing/author labels. Appearance
and placement belong to the layer and travel with bundles and sessions.

The measurement area has independent width and height. Blocks have their own
visibility, position and applicable text/colour controls. The shared font and
**Overlay → Text Scale** apply across blocks; local text scales adjust individual
blocks relative to that shared scale. Switching between VT323 and Michroma updates
labels directly, without requiring Disable/Enable.

### Block backgrounds

Each block has **Background On/Off**: a borderless black rectangle at 50% opacity.
It fits the block's contents and moves with them. For Measure Area, it fills the
measurement rectangle itself.

Backgrounds default **On** for Geometry and Geometry side, and **Off** for the
other blocks. Toggling a background preserves content positions and geometry
alignment. Settings persist in bundles and sessions; older saves use compatible
defaults for missing background fields.

### Geometry, Geometry side and Geometry info

**Geometry → Visible** shows a schematic ellipsoidal coma aligned with the orbital
tangent, a heliocentric orbital arc spanning ±12 hours and a ray toward the Sun.
The view is from the observing telescope, with north up and east left, independently
of the image rotation. Far-side segments are dashed.

**Geometry side** is an orthogonal side projection of the same scene. Corresponding
points share a horizontal coordinate, and the direction toward the telescope points
down in the side view. Both diagrams use the same telescope-relative meaning for
solid and dashed lines. This replaces the earlier Geometry ecliptic view.

The pair is stacked vertically, with a shared drawing scale and equally wide
background bounds. **Position** and **Scale** in Geometry control the pair;
Block Move on either diagram moves both. Each view retains its own visibility,
**Text Scale** and **Weight**. Scale changes the drawing independently of text;
Weight changes line thickness. Coma, orbit, Sun direction and labels have colour
controls, with saturated defaults for readability.

**Geometry info** is a separate block for orientation, phase and orbit/depth
explanations. Its visibility, placement, text scale and colour are independent of
the diagrams. Geometry blocks are optional and initially hidden.

The ellipsoid is a visual convention, **not a measurement of coma shape, nucleus
attitude or tail direction**. Shape and orbital distances are not to scale.
Geometry uses telescope-view directions and heliocentric vectors at the
light-time-corrected epoch. Required ephemerides are requested in the background
when a geometry block is enabled; the two views share their orbital data.

Unavailable geometry and observer approximations are reported in Geometry info.
An unknown ground location is identified as a geocentric approximation; a failed
spacecraft ephemeris does not silently substitute Earth's viewpoint. Enable
Geometry info to see these explanations.

Saved computed geometry can be reused offline when target, observation time and
observer match. Sessions also carry the original FITS. Older archives remain
loadable: former combined diagram/information settings are split, and former
independent side position/scale are replaced by Geometry's shared pair settings.

### Moving blocks

Use **Overlay → Block Move** to position visible blocks on the image. Hover
highlights the target; drag and release to commit its position. The original block
stays visible as a positioning reference while the preview moves. The mode remains
on for further moves; click Block Move again to finish.

Pick visible lines or text. Geometry backgrounds can also be grabbed in their
free interior; pick Measure Area by its border. Empty gaps between ordinary block
contents do not select them. Where targets overlap, the smaller block takes
priority, with a stable order for equal sizes.

Observation prepares display and movement-preview graphics while its operation
is in progress. Block Move becomes available after preparation, and prepared
previews are reused between drags. Preparation can therefore take time when first
enabling an overlay or changing its appearance, rather than at the start of a drag.

## Progress during long operations

Long MFSR, filter/display, Observation, automatic-mask and Core Search operations
use the same centred progress interface as archive I/O and FITS import. Computation
dialogs appear after about 0.5 seconds and persist across chained jobs. They show
the stage, elapsed time and frames, iterations or regions when a total is known;
otherwise progress is indeterminate.

Explicit MFSR and Auto masks commands use a modal dialog. Automatic filter/display
and Observation updates, and interactive Core Search, remain nonmodal. A cancelled
computation does not replace the current result. Cancellation waits for a safe
stopping point, so a native calculation already in progress may need to finish
first. Errors remain visible until Close.

## License

MIT License. See [LICENSE](LICENSE).
