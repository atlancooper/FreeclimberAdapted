## FreeClimber v0.8.0 (Windows / macOS / Linux Standalone Desktop Edition)

*Adapted by Zhenyu from [adamspierer/FreeClimber](https://github.com/adamspierer/FreeClimber).*

### Download & Run (Zero Setup)
1. Download the archive for your OS from the **Assets** below:
   - **Windows (x64)**: `FreeClimber-Windows-x64.zip` → unzip & double-click **`FreeClimber.exe`**
   - **macOS (Apple Silicon M1–M4)**: `FreeClimber-macOS-arm64.zip` → unzip, drag **`FreeClimber.app`** to *Applications*
   - **Linux (x64)**: `FreeClimber-Linux-x64.tar.gz` → extract & run **`./FreeClimber/FreeClimber`**
2. No Python, Conda, or FFmpeg setup required!

> **First-launch note (unsigned open-source app):**
> - **Windows**: If SmartScreen shows *"Windows protected your PC"* (「Windows 已保护你的电脑」), click **More info** (更多信息) → **Run anyway** (仍要运行). Alternatively, right-click the `.zip` → **Properties** → check **Unblock** before extracting.
> - **macOS**: If Gatekeeper says *"cannot be verified"* or *"is damaged and can't be opened"* (normal for unsigned apps), drag `FreeClimber.app` into **Applications**, open **Terminal**, and run once:
>   ```bash
>   xattr -cr /Applications/FreeClimber.app
>   ```
>   Then double-click `FreeClimber.app` normally.

---

### What's New in `v0.8.0`
- **📦 Smart Zero-Config Batch Processing**:
  - **Select Entire Folder OR Specific Videos**: Click **Select Folder...** (auto-scans all valid videos with checkboxes) or **Select Videos...** (multi-select specific files). Defaults to full **✨ Auto-Detect Vials & Width Calibration (`2.5 cm`)** with zero `.cfg` needed (fixed `.cfg` mode still available).
  - **Auto-Created Output Subfolder (`FreeClimber_Batch_YYYYMMDD_HHMMSS/`)** inside your video folder containing:
    - **`batch_results.xlsx`** (styled 2-sheet Excel workbook):
      - **Sheet 1 (`Summary`)**: **Vertical column-per-video layout** with **`Vial_1..Vial_N` placed right at the top** (ready to copy straight into GraphPad Prism / Excel), followed by **`Mean (cm/s)`**, `SD`, `Pooled`, `Scale`, and frame metadata.
      - **Sheet 2 (`Per_Vial`)**: Tidy long-format table with every individual vial's speed, `R`, regression frame window, and ROI coordinates.
    - **Per-Video Visual QC Snapshots (`01_<video>_check.png`, ...)**: 2-panel verification images (Top: settled experiment-start frame with Red ROI + Green `V1..Vn` boxes; Bottom: mid-climb tracked frame with colored fly circles & per-vial speeds) so you can visually verify every video in seconds.
  - **⏹ Stop Anytime (Incremental Atomic Saving)**: Every completed video writes its check PNG and updates `batch_results.xlsx` immediately — clicking **Stop** mid-batch safely preserves 100% of completed videos.

---

### Included from `v0.7.0`
- **✨ Auto-Detect Vials & Width-Only Scale Calibration (`2.5 cm`)**:
  - Automatically counts all active vials, draws individual per-vial green boxes (`V1, V2, ...`), calibrates **`px/cm`** purely from vial outer width (default `2.5 cm`, supporting **both single vials and stacked 2× double-vials**), and checks `cm/s` automatically.
  - **One-Click `⚡ Auto-Detect & Run`**: Go directly from raw video → detected vials → calibrated `cm/s` speeds with zero `.cfg` setup.
  - **Anti-Flicker & Hand-Proof Vision Engine**: Removes 50/60 Hz rolling-shutter flicker bands, bridges middle coupler racks on stacked double-vials, ignores hands holding/withdrawing outside the vials, and automatically jumps the video preview (and trim handles) to the **exact landing frame** where climbing starts.
  - **Exact Per-Vial Binning**: Assigns detected spots to each auto-detected vial box (handling uneven spacing & empty rack slots cleanly).
- **🎯 Modern 8-Handle Interactive ROI Box**:
  - Drag any of the 8 corner/edge handles to resize smoothly, drag inside the ROI to pan without jumping, and enjoy live dashed equal-vial divider guides when editing manually.
  - Moved **`Number of vials`** directly into the **Region of Interest (ROI)** card for instant side-by-side adjustment.
- **📊 True Arithmetic `Mean ± SD` + `Pooled` Velocity Display**:
  - Results header now highlights the arithmetic **`Mean ± SD`** across all individual vials alongside original FreeClimber's **`Pooled`** single-window fit (and appends `Mean_of_Vials` / `SD_of_Vials` when clicking **Copy Speeds**).

---

### Core Highlights (Included from `v0.6.x`)
- **Instant Loading Splash Screen**: Minimalist floating splash window appears immediately on double-click while scientific engines load in the background.
- **Crisp 1920×1080 Native HiDPI UI**: Windows Per-Monitor DPI Awareness v2 manifest eliminates blurriness on 125%/150%/200% displays.
- **5×–10× Faster Processing**: Direct OpenCV decoding, exact `uint8` `np.partition` background median, vectorized pure-NumPy TrackPy refinement + multithreading, cached local linear regression, and smooth 60 FPS blitted ROI dragging.
- **Visual Drag-to-Trim Video Timeline**: Drag blue start/end handles directly on the timeline with live preview, playback, Check Frame pinning, and optional **Export Clip MP4**.
- **Interactive Results & 10+ Vial Speed Dashboard**:
  - Scrub or play the timeline directly in Results view to inspect detections on every frame (~1.5 ms/frame).
  - Switch freely between ROI/Trimmer and cached Results without recomputing.
  - Compact per-vial velocity strip displays 10 vials cleanly in one row (wrapping + scrolling for 11–20+ vials) with one-click **Copy Speeds** for Excel.
- **Tracking Video & HD Photo Exports**:
  - Export **Original + Tracking Overlay MP4** and/or **Background-Free Dots-Only Coordinates MP4**.
  - Selectively export any of 7 diagnostic figures at **300 DPI** or **600 DPI** (+ CSV tables).
  - Built-in **Batch Process** dialog for analyzing entire project folders into `results.csv`.
- **Bilingual Interface (English / 中文)**: Defaults to English on first launch; switch live via the top-right `中文 / EN` pill. Includes `中文使用教程.md`.

---

### Citation
> A.N. Spierer, D. Yoon, C.T. Zhu, and D.M. Rand (2020). FreeClimber: Automated quantification of climbing performance in *Drosophila*. *Journal of Experimental Biology*. DOI: 10.1242/jeb.229377
