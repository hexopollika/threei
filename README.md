# 3i

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25053108.svg)](https://doi.org/10.5281/zenodo.25053108)

3i (`threei`) is a napari-based desktop application for inspecting FITS images
and processing astronomical observations. It combines image inspection, target
centre estimation, filtering, PSF diagnostics, target-aligned reconstruction,
observation overlays and portable workspaces.

The current stable version is **v1.15.0**, with bundled FITS plugin **0.3.1**.
Modes labelled experimental retain that status.

## Capabilities

| Task | Tools |
| --- | --- |
| Inspect observations | FITS import, HDU switching, observation metadata and display controls |
| Locate and process a target | Core Search, background tools, denoise, Unsharp, Larson–Sekanina and Radial Profile |
| Exclude artifacts and neighbours | Per-image manual and automatic masks |
| Examine image blur | Stellar PSF models, profile/section checks and experimental stationary PSF reconstruction |
| Combine exposures | Target MFSR with Classic, Single-band and experimental PSF-based single- and multi-band modes |
| Measure and annotate | Measurement area, compass, Sun direction, information and geometry overlays |
| Continue work elsewhere | Layer Bundles and self-contained Sessions |

## Installation

Use Python 3.12. Conda is the recommended installation route for Qt and scientific
image dependencies. From a downloaded source ZIP, unpack the complete directory
and open a terminal there. From Git, first clone the repository:

```bash
git clone https://github.com/hexopollika/threei.git
cd threei
```

Create and activate the environment, then start the application:

```bash
conda env create -f environment.yml
conda activate threei
python main.py
```

The environment installs the bundled FITS HDU plugin from `napari-fits-hdu`.
Keep that directory alongside `main.py`.

As an alternative, inside an existing Python 3.12 virtual environment:

```bash
python -m pip install -U pip
python -m pip install -r requirements.txt
python main.py
```

Live Gaia and Horizons queries require network access. Compatible saved
catalogues, ephemerides and self-contained sessions support offline work.

## Quick start

1. Open FITS files through **Open Files** or drag-and-drop. Use **FITS HDU** to
   select the science image and inspect its units, uncertainty data and metadata.
2. Select an image and use **Core Search** to find or manually confirm the target
   centre. Target-dependent operations use the centre recorded for that image.
3. Apply processing tools and inspect the source alongside the result. Create
   per-image masks for unwanted objects or artifacts when needed.
4. For multi-frame reconstruction, select compatible exposures in **MFSR** and
   choose the mode. PSF-based modes also require current assigned target kernels.
5. Export a result as a **Layer Bundle**, or save a **Session** to retain source
   FITS, settings and processing recipes across the workspace.

The [User Guide](docs/USER_GUIDE.md) describes individual controls and workflows.

## Data support and requirements

The processing workflow is defined by image data and their metadata. Viewing
and pixel-space filtering can be used without a complete astrometric solution;
sky-coordinate operations require usable WCS and the relevant observation data.

| Workflow | Required information |
| --- | --- |
| Image inspection and filtering | A supported image array; a target centre for centre-dependent operations |
| Gaia matching and sky overlays | Usable WCS and the time, observer or catalogue information needed by the operation |
| Stationary PSF reconstruction | Sufficient eligible stellar profiles, usable supplied variance and supported motion information or explicit manual assumptions |
| Single-band reconstruction | Compatible exposures with one confirmed filter identity |
| PSF-based MFSR | An available target kernel for every input, suitable units/weights and compatible geometry |
| Multi-band MFSR | At least two confirmed filter identities, per-frame PSFs and an explicit unchanged-scene assumption |

The bundled reader handles FITS image HDUs and related uncertainty/quality data
when available. HST and Gemini/GMOS
have established workflows; GMOS has specialized amplifier preparation and
calibration handling. Automatic interpretation of instrument-specific metadata
is limited to supported conventions. Missing or ambiguous motion, units and
calibration evidence are reported rather than inferred from fit quality.

Reader preparation does not establish complete scientific calibration. Inspect
the reported preparation status and provide suitable calibrated data for the
intended analysis. See [FITS preparation](docs/USER_GUIDE.md#fits-import-and-frame-information)
and [PSF reconstruction](docs/USER_GUIDE.md#psf-reconstruction).

## Main workflows

**Processing and masks.** Choose a filter for the task, inspect its effect and
retain the source for comparison. Mask visibility and participation in numerical
processing are separate. Changing enabled input masks can require recalculating
dependent PSF and MFSR results.

**PSF diagnostics.** Select the frames to calculate, inspect their stars, models
and residuals, and review common/section evidence. Settings and results belong
to each frame. To use a stationary reconstructed kernel in MFSR, explicitly
enable reconstruction and full common assignment for that frame.

**Target MFSR.** Choose a reconstruction mode and inspect convergence, support
and forward residuals. Multi-band produces independent and joint results per
filter for comparison. Automatic starting profiles depend on input counts and
mode; they do not assess an optimal setting for the observations.

**Observation overlays.** Configure measurements, directions, information and
geometry for the selected image. Required WCS, observer and ephemeris data depend
on the selected overlay.

**Portable results.** A `.3ilayer` bundle exports one image with supported
layer-owned settings. A `.3isession` archive retains the workspace and source
FITS so that processing can continue without the original file paths.

## Experimental features and limitations

Stationary PSF reconstruction and PSF-based Single-band/Multi-band MFSR remain
experimental. Numerical convergence and successful stellar checks do not by
themselves validate the PSF at the target or establish that faint structure is
physical. Assess the evidence for the actual observations and compare residuals
and alternative settings before interpreting reconstructed detail.

Multi-band coupling assumes an unchanged scene across exposures. Its spectral
weights include instrumental effects and background; they are not calibrated
colours. Denoising and stronger regularization can attenuate faint structure
and affect photometry.

The experimental MAGS tab is disabled; Classic Larson–Sekanina is available.
Source masks and supported annotation state belong to their image layers;
Sessions currently support image layers rather than arbitrary napari layer types.

## Documentation

- [User Guide](docs/USER_GUIDE.md): controls, models, diagnostics, data preparation
  and saved-format compatibility.
- [Changelog](CHANGELOG.md): changes and development history.
- [License](LICENSE): MIT license.
