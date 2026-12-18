# FreeClimber (Modernized Desktop Edition)

> **Adapted by Zhenyu** from the original [adamspierer/FreeClimber](https://github.com/adamspierer/FreeClimber) (Spierer et al., *Journal of Experimental Biology*, 2020).
>
> Automated, high-speed climbing velocity analyzer for *Drosophila* negative geotaxis (RING) assays — now packaged as a **zero-setup Windows / macOS / Linux standalone app** with **one-click auto vial detection & `cm/s` scale calibration**, **smart zero-config batch processing (vertical Excel workbook + per-video check snapshots + stop anytime)**, 8-handle interactive ROI editing, crisp 1080p HiDPI minimalist UI, visual drag-to-trim timeline, bilingual **English / 中文** live switching, `Mean ± SD` + per-vial velocity dashboard, tracking video exports, and 5×–10× faster processing.

[English](#overview) | [中文详细使用教程](中文使用教程.md) | [Original Tutorial](TUTORIAL.md)

---

## Preview

### Auto-Detect Vials, Automatic `cm/s` Calibration & 8-Handle Interactive ROI
One-click **`✨ Auto-Detect Vials`** (or **`⚡ Auto-Detect & Run`**) automatically counts all active vials, draws individual per-vial boxes (`V1, V2, ...`, skipping empty rack slots and ignoring hands), calibrates **`Pixels / cm`** from vial width (default `2.5 cm`, supporting both single and stacked double vials) to convert climbing velocity directly into **`cm/s`**, and jumps straight to the settled experiment start frame. Every corner/edge of the red ROI can also be smoothly resized with its 8 drag handles.
![Auto-Detect Vials & ROI Trimmer](docs/images/preview_roi_trimmer.png)

### 1080p HiDPI Results Workspace (`Mean ± SD` & Per-Vial `cm/s` Velocities · Live Scrubbing · 6-Panel Diagnostics)
Displays arithmetic **`Mean ± SD`** alongside original **`Pooled`** velocity, individual `cm/s` cards for 10+ vials, live frame-by-frame timeline scrubbing, and one-click HD image / tracking video exports.
![Results View](docs/images/preview_results_10vials.png)

### Smart Auto-Batch Processing (Folder or Multi-Video · Prism-Ready Excel · Visual QC Snapshots · Stop Anytime)
Select an entire folder or pick specific videos, click **`▶ Start Batch`**, and FreeClimber automatically detects vials, calibrates `cm/s`, and creates a timestamped subfolder (`FreeClimber_Batch_YYYYMMDD_HHMMSS/`) containing:
- **`batch_results.xlsx`** — styled 2-sheet Excel workbook with a **vertical column-per-video Summary sheet** (`Vial_1..Vial_N` right at the top for 1-drag copy into GraphPad Prism / Excel, followed by `Mean`, `SD`, `Pooled`, scale, and frame range) plus a long-format `Per_Vial` detail sheet.
- **Per-video verification snapshots (`01_<video>_check.png`, ...)** — 2-panel check images (full-frame ROI & green `V1..Vn` boxes + mid-climb tracked flies & velocities) so you can visually verify every single video at a glance.
- **Stop anytime (incremental saving)** — Excel and check PNGs are written immediately after every completed video, so stopping mid-batch preserves 100% of completed results.
![Smart Batch Process](docs/images/preview_batch_process.png)

### Exported Tracking Videos (Original + Overlay / Background-Free Coordinates View)
| Original Video + Tracking Overlay (`*.tracking_overlay.mp4`) | Dots-Only Coordinates View (`*.dots_only.mp4`) |
| :---: | :---: |
| ![Tracking Overlay](docs/images/export_tracking_overlay.png) | ![Dots Only](docs/images/export_dots_only.png) |

---

## What's New in This Adapted Edition (`v0.8.5`)

- **⏱️ 3 Velocity Timing Modes + Visual Timeline Truncation (`v0.8.3`–`v0.8.5`)**:
  - Pinned prominently above the dynamic **`⚡ Auto-Detect & Run`** button (always visible without scrolling, showing the active mode right on the button):
    1. **Full clip (per-vial · default)** — original FreeClimber independent per-vial sliding window.
    2. **Half to top (T50 · same time)** — stops as soon as ≥50% of flies in the fastest vial reach 80% height and evaluates all vials over the identical `[0, T50]` window.
    3. **Fixed first N sec (same time)** — RING-style shared duration window (e.g. first 5 s).
  - In Modes 2 & 3, the 6-panel plots, blue timeline bar (with crisp red stop marker & full-clip recovery on Back to ROI), playback loop, and exported MP4 videos all cleanly truncate at the stop frame.
- **📐 Automatic Perspective Trapezoid Vial Detection (`v0.8.4`)**:
  - Automatically detects camera keystone / tilt (top wider than bottom or vice versa) and fits per-vial **perspective trapezoids** across ROI preview, check frames, tracking overlay videos, and batch QC snapshots — while keeping straight racks vertical and straightening Dots-Only coordinate columns.
- **🧹 Anti-Flicker, Shift-Tolerant Background & Fixed Auto-Threshold (`v0.8.5`)**:
  - Automatically removes 50/60 Hz fluorescent rolling-shutter horizontal banding and suppresses 1–2 px glass-wall / rack-edge wobble ghosting without affecting real flies.
  - Fixes the legacy `find_threshold` bin-index bug with outlier-safe bimodal signal thresholding, eliminating glass-wall false positives.
- **📊 Upgraded 6-Panel Results View & Per-Frame Coordinates Excel (`v0.8.2`)**:
  - Replaces Mass & Signal histograms in the 6-panel workspace with **live-scrubbable Dots-Only Coordinates** and a **Per-Vial Climbing Velocity Bar Chart** (Mass & Signal histograms remain available as an optional HD export).
  - Export **Per-Frame Coordinates Excel (`.coordinates.xlsx`)** with 3 sheets (`Filtered_Coords`, `Per_Frame_Mean`, `Slopes`) in both single-video export and Batch Process.
- **📦 Smart Zero-Config Batch Processing & Hidden-File Filtering (`v0.8.0`–`v0.8.1`)**:
  - Automatically skips macOS `._*` AppleDouble files, dotfiles, and Office temp stubs.
  - **Flexible Queue Selection**: Pick an **entire folder** (with optional subfolders & checkboxes) OR **multi-select specific videos** directly — no `.cfg` required (optional fixed `.cfg` mode still supported).
  - **Auto-Created Output Subfolder (`FreeClimber_Batch_YYYYMMDD_HHMMSS/`)**: Automatically created inside the selected video folder with:
    - **Prism-Ready Excel Workbook (`batch_results.xlsx`)**: Sheet 1 (`Summary`) uses a **vertical column-per-video layout** with **`Vial_1..Vial_N` right at the top** followed by `Mean`, `SD`, `Pooled`, scale, and frame info; Sheet 2 (`Per_Vial`) provides tidy long-format per-vial metrics.
    - **Instant Visual QC Snapshots (`01_<video>_check.png`)**: Every video saves a 2-panel verification image (top: full-frame red ROI + green `V1..Vn` boxes at experiment start; bottom: tracked check frame with colored fly circles & per-vial speeds) so you can scan all results in seconds.
    - **Stop Anytime & Incremental Saving**: Every completed video updates the Excel workbook and writes its check PNG immediately — stopping mid-batch preserves 100% of completed work cleanly.
- **✨ Auto-Detect Vials & Automatic Scale Calibration (`v0.7.0`)**:
  - **One-Click `✨ Auto-Detect Vials` & `⚡ Auto-Detect & Run`**: Automatically counts active vials, frames each vial individually (`V1, V2, ...`), calibrates **`px/cm`** from editable vial outer width (default `2.5 cm` — works for **both single vials and stacked 2× double-vials**), and outputs speeds directly in `cm/s`.
  - **Anti-Flicker, Hand-Proof & Auto Landing-Frame Jump**: Cancels 50/60 Hz rolling-shutter banding, bridges middle coupler racks on stacked double-vials, ignores hands outside the vials, and automatically jumps the preview & trim range to the exact moment the vials settle and climbing begins.
  - **Exact Per-Vial Binning**: Accurately assigns spots to each detected vial box even with empty rack slots or non-uniform gaps.
- **🎯 Modern 8-Handle Interactive ROI & Streamlined Controls (`v0.7.0`)**:
  - Drag any of the 8 corner/edge handles on the red ROI box to resize smoothly, drag inside to move without accidental jumps, and adjust **`Number of vials`** directly inside the **Region of Interest** card with live dashed divider guides.
- **📊 `Mean ± SD` + `Pooled` Velocity Dashboard (`v0.7.0`)**:
  - Displays the true arithmetic **`Mean ± SD`** across all individual vials alongside original FreeClimber's **`Pooled`** single-window regression (and includes `Mean_of_Vials` / `SD_of_Vials` in **Copy Speeds**).
- **Zero-Setup Cross-Platform Executables**: Download from **Releases** for Windows (`.exe`), macOS Apple Silicon (`.app`), or Linux — no Conda, Python, or external FFmpeg installation required, with an instant minimalist loading splash screen.
- **5×–10× Performance Optimization**:
  - OpenCV direct grayscale video decoding (~6.7× faster, ~67% less RAM).
  - Exact `uint8` `np.partition` median background subtraction + removed duplicate grayscale pass (~18× faster `step_1`).
  - Vectorized pure-NumPy 2D TrackPy center-of-mass refinement + `ThreadPoolExecutor` (~5.3× faster detection, zero `numba` bloat, numerical diff $\le 1.1 \times 10^{-16}$).
  - Pre-grouped local linear regression with result caching (~100× faster regression).
  - Background worker threads + Matplotlib blitted ROI dragging (60 FPS smooth, never freezes).
- **Crisp 1920×1080 Native HiDPI UI**: Per-Monitor DPI Awareness v2 manifest (razor-sharp on 125%/150%/200% Windows scaling) with a minimalist card layout.
- **Built-in Visual Video Trimmer**: Drag left/right blue handles directly on the timeline to trim start & end frames with live preview, playback, one-click **Set Check Frame**, and optional **Export Clip MP4**.
- **Interactive Results Inspection & Seamless View Switching**:
  - Continue scrubbing or playing the timeline directly inside Results mode to inspect detections frame-by-frame (~1.5 ms/frame).
  - Freely toggle between **ROI / Trimmer** and cached **Results** without recomputing.
  - Per-vial **Climbing Velocity Dashboard** supporting 10+ vials cleanly in view + one-click **Copy Speeds** (Excel-ready TSV).
- **Rich Visual Exports**:
  - **Export Track Videos**: Generate *Tracking Overlay MP4* and/or *Background-Free Dots-Only Coordinates MP4*.
  - **Export HD Images**: Selectively export any combination of 7 result plots at **300 DPI** or **600 DPI** (plus CSV tables).
  - **Built-in Batch Process Dialog**: Batch-analyze an entire project folder into `results.csv` directly inside the GUI.
- **Bilingual UI (English / 中文)**: Defaults to English on first launch; click `中文` / `EN` in the top-right corner for instant live translation of all controls, tooltips, dialogs, and plots.

---

## Performance Benchmark

Tested on `example/w1118_m_2_1.mp4` (145 frames, 1280×960) with `example/example.cfg`:

| Stage | Original Upstream (`v0.4.0`, Adam Spierer) | This Adapted Edition (`v0.8.5`, Zhenyu) | Speedup |
| --- | ---: | ---: | ---: |
| Video decoding (`video_to_array`) | 2.92 s | **0.44 s** | **6.7×** |
| Crop + grayscale + median background (`step_1`) | 5.59 s | **0.31 s** | **18.3×** |
| Particle detection (`step_2` / TrackPy) | 11.35 s | **2.16 s** | **5.3×** |
| Full pipeline (all PNGs & CSVs) | 24.79 s | **4.99 s** | **5.0×** |
| Interactive GUI `Test Parameters` | ~24.5 s (UI freeze) | **~2.9 s (async)** | **~8.4×** |
| Return to ROI (`Back to ROI`) | ~3.0 s (re-decode) | **0.12 s (cached)** | **~25×** |

---

## Quick Start

### Option 1: Standalone App — Windows / macOS / Linux (Recommended)
1. Go to the [**Releases**](https://github.com/atlancooper/FreeclimberAdapted/releases) page and download the package for your OS:
   - **Windows**: `FreeClimber-Windows-x64.zip` → unzip & double-click **`FreeClimber.exe`**
   - **macOS (Apple Silicon)**: `FreeClimber-macOS-arm64.zip` → unzip & open **`FreeClimber.app`**
   - **Linux (x64)**: `FreeClimber-Linux-x64.tar.gz` → extract & run **`./FreeClimber/FreeClimber`**
2. No Python, Conda, or FFmpeg installation required. A full Chinese guide (`中文使用教程.md`) is included inside each package.

> **First-launch security note (unsigned open-source binaries):**
> - **Windows ("Windows protected your PC" / SmartScreen)**: Click **More info** → **Run anyway** (only needed once), or right-click the downloaded `.zip` → **Properties** → check **Unblock** before extracting.
> - **macOS ("unidentified developer" or "is damaged and can't be opened" / Gatekeeper)**: Drag `FreeClimber.app` into **Applications**, open **Terminal**, and run `xattr -cr /Applications/FreeClimber.app` once, then double-click to launch normally. *(Apple Silicon M1–M4 build; Intel Macs can run from source via Option 2 below.)*

### Option 2: Run from Source (Python 3.10–3.12)
```bash
git clone https://github.com/atlancooper/FreeclimberAdapted.git
cd FreeclimberAdapted
pip install -r requirements.txt

# Launch GUI
python scripts/FreeClimber_gui.py

# Or run CLI batch processing directly
python scripts/FreeClimber_main.py --config_file ./example/example.cfg
```

### Option 3: Build the Windows `.exe` Yourself
```bash
pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --clean FreeClimber.spec
# Output: dist/FreeClimber/FreeClimber.exe
```

---

## Overview

`FreeClimber` is a Python-based, background-subtracting particle detector that performs local linear regression to quantify the vertical climbing velocity of points moving in a common direction:

1. **Background subtraction**: Computes a median static background image and removes it from every frame.
2. **Particle detection**: Identifies `(x, y, t)` coordinates and spot metrics (`mass`, `signal`, `ecc`) using TrackPy.
3. **Local linear regression**: Slides an *n*-frame window over each vial's mean vertical position curve to find the most linear segment (highest $R$).
4. **Vertical velocity**: Reports the slope of that most linear segment (in `cm/s` or `pixels/frame`).

For detailed step-by-step instructions, see:
- **Chinese detailed guide**: [中文使用教程.md](中文使用教程.md)
- **Original English tutorial**: [TUTORIAL.md](TUTORIAL.md)

---

## Citation & Credits

If you use FreeClimber in academic publications, please cite the original paper:

> A.N. Spierer, D. Yoon, C.T. Zhu, and D.M. Rand (2020). **FreeClimber: Automated quantification of climbing performance in *Drosophila*.** *Journal of Experimental Biology*, 223(23), jeb229377. DOI: [10.1242/jeb.229377](https://doi.org/10.1242/jeb.229377)

- **Original Authors**: [Adam Spierer](https://github.com/adamspierer) and [Lei Zhuo](https://github.com/ctzhu/)
- **Desktop Modernization, Optimization & Adaptation**: Zhenyu
- **License**: [MIT License](LICENSE.txt)
