## FreeClimber v0.6.1 (Windows x64 Standalone Desktop Edition)

*Adapted by Zhenyu from [adamspierer/FreeClimber](https://github.com/adamspierer/FreeClimber).*

### Download & Run (Zero Setup)
1. Download **`FreeClimber-v0.6.1-Windows-x64.zip`** from the Assets below.
2. Unzip the folder anywhere on Windows 10 / 11 (64-bit).
3. Double-click **`FreeClimber.exe`** — no Python, Conda, or FFmpeg setup required!

---

### Highlights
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
