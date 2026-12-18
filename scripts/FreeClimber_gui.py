#!/usr/bin/env python
# -*- coding: utf-8 -*-

## File name : FreeClimber_gui.py
## Created by: Adam N. Spierer (modernized & localized v0.6.0)
## Purpose   : Crisp HiDPI 1080p minimalist bilingual GUI wrapper for FreeClimber

version = '0.8.5'
doi = 'https://doi.org/10.1242/jeb.229377'

import os
import sys
import time
import argparse
import threading
import multiprocessing
from datetime import datetime

## Enable Windows Per-Monitor DPI Awareness v2 BEFORE importing wx (fixes blurry UI on HiDPI screens!)
if os.name == 'nt':
    try:
        import ctypes
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

## Prevent NoneType stdout/stderr crashes in PyInstaller --windowed (.exe) mode
if sys.stdout is None:
    sys.stdout = open(os.devnull, 'w', encoding='utf-8')
if sys.stderr is None:
    sys.stderr = open(os.devnull, 'w', encoding='utf-8')

## Persist Matplotlib font cache so frozen apps start fast on Windows / macOS / Linux
if getattr(sys, 'frozen', False):
    try:
        if sys.platform == 'win32':
            _base_cache = os.environ.get('LOCALAPPDATA', os.path.expanduser('~'))
        elif sys.platform == 'darwin':
            _base_cache = os.path.join(os.path.expanduser('~'), 'Library', 'Caches')
        else:
            _base_cache = os.environ.get('XDG_CACHE_HOME', os.path.join(os.path.expanduser('~'), '.cache'))
        _mpl_cache = os.path.join(_base_cache, 'FreeClimber', 'mplconfig')
        os.makedirs(_mpl_cache, exist_ok=True)
        os.environ['MPLCONFIGDIR'] = _mpl_cache
    except Exception:
        pass

import wx

## Ensure local scripts directory is importable (works both from source and PyInstaller)
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from i18n import tr, load_saved_language, save_language
from ui_widgets import Theme, FlatButton, CardPanel, SpeedSummaryBar, VideoTrimTimeline, SplashFrame

## Heavy scientific / plotting modules are loaded lazily while the SplashFrame is shown!
matplotlib = None
FigureCanvas = None
Figure = None
Rectangle = None
Polygon = None
Line2D = None
detector = None
parse_config_line = None
export_trimmed_video = None
unpack_vial_box = None
FreeClimber_main = None
_HEAVY_LOADED = False


def _load_heavy_modules(progress_cb=None):
    """Import heavy plotting & computer-vision dependencies (safe to run behind SplashFrame)."""
    global matplotlib, FigureCanvas, Figure, Rectangle, Polygon, Line2D
    global detector, parse_config_line, export_trimmed_video, unpack_vial_box, FreeClimber_main, _HEAVY_LOADED
    if _HEAVY_LOADED:
        return

    if progress_cb:
        progress_cb(0.32, 'splash_mpl')
    import matplotlib as _mpl
    _mpl.use('WXAgg')
    _mpl.rcParams['font.sans-serif'] = [
        'Microsoft YaHei', 'PingFang SC', 'Hiragino Sans GB',
        'Noto Sans CJK SC', 'WenQuanYi Micro Hei', 'SimHei',
        'Segoe UI', 'DejaVu Sans',
    ]
    _mpl.rcParams['axes.unicode_minus'] = False
    _mpl.rcParams['figure.facecolor'] = '#FFFFFF'
    from matplotlib.backends.backend_wxagg import FigureCanvasWxAgg as _FigureCanvas
    from matplotlib.figure import Figure as _Figure
    from matplotlib.patches import Rectangle as _Rectangle, Polygon as _Polygon
    from matplotlib.lines import Line2D as _Line2D
    matplotlib = _mpl
    FigureCanvas = _FigureCanvas
    Figure = _Figure
    Rectangle = _Rectangle
    Polygon = _Polygon
    Line2D = _Line2D

    if progress_cb:
        progress_cb(0.70, 'splash_det')
    from detector import (
        detector as _detector,
        parse_config_line as _parse_config_line,
        export_trimmed_video as _export_trimmed_video,
        unpack_vial_box as _unpack_vial_box,
    )
    import FreeClimber_main as _FreeClimber_main
    detector = _detector
    parse_config_line = _parse_config_line
    export_trimmed_video = _export_trimmed_video
    unpack_vial_box = _unpack_vial_box
    FreeClimber_main = _FreeClimber_main

    _HEAVY_LOADED = True
    if progress_cb:
        progress_cb(0.95, 'splash_ui')


class VideoDropTarget(wx.FileDropTarget):
    """Allow dragging and dropping a video or .cfg file onto the FreeClimber window."""
    def __init__(self, frame):
        super().__init__()
        self.frame = frame

    def OnDropFiles(self, x, y, filenames):
        if not filenames:
            return False
        path = filenames[0]
        if not os.path.isfile(path):
            return False
        if path.lower().endswith('.cfg'):
            wx.CallAfter(self.frame.apply_config_file, path)
        else:
            wx.CallAfter(self.frame.open_video_path, path)
        return True


class ExportTrackingVideosDialog(wx.Dialog):
    """Dialog allowing user to export Tracking-Overlay MP4 and/or Background-Free Dots-Only MP4."""

    def __init__(self, parent, det, default_dir='', lang='zh'):
        self.det = det
        self.lang = lang
        super().__init__(
            parent,
            title=tr('vid_dlg_title', lang),
            size=parent.FromDIP(wx.Size(600, 340)),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.SetBackgroundColour(Theme.BG)
        self._busy = False

        panel = wx.Panel(self)
        panel.SetBackgroundColour(Theme.BG)
        vbox = wx.BoxSizer(wx.VERTICAL)
        d = self.FromDIP

        card = CardPanel(panel, pad=12)
        lbl_desc = wx.StaticText(card, label=tr('vid_dlg_desc', lang))
        lbl_desc.SetFont(Theme.font(9, bold=True))
        lbl_desc.SetForegroundColour(Theme.TEXT)
        card.body.Add(lbl_desc, 0, wx.BOTTOM, d(10))

        self.chk_overlay = wx.CheckBox(card, label=tr('vid_chk_overlay', lang))
        self.chk_overlay.SetFont(Theme.font(9))
        self.chk_overlay.SetBackgroundColour(Theme.SURFACE)
        self.chk_overlay.SetValue(True)
        card.body.Add(self.chk_overlay, 0, wx.BOTTOM, d(8))

        self.chk_dots = wx.CheckBox(card, label=tr('vid_chk_dots', lang))
        self.chk_dots.SetFont(Theme.font(9))
        self.chk_dots.SetBackgroundColour(Theme.SURFACE)
        self.chk_dots.SetValue(True)
        card.body.Add(self.chk_dots, 0, wx.BOTTOM, d(12))

        # Trail length + output directory
        tr_row = wx.BoxSizer(wx.HORIZONTAL)
        lbl_tr = wx.StaticText(card, label=tr('vid_lbl_trail', lang))
        lbl_tr.SetFont(Theme.font(9))
        lbl_tr.SetForegroundColour(Theme.TEXT_SECONDARY)
        self.spin_trail = wx.SpinCtrl(card, value='6', min=0, max=30, size=wx.Size(d(72), d(26)))
        self.spin_trail.SetFont(Theme.font(9))
        tr_row.Add(lbl_tr, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(8))
        tr_row.Add(self.spin_trail, 0, wx.ALIGN_CENTER_VERTICAL)
        card.body.Add(tr_row, 0, wx.BOTTOM, d(10))

        dir_row = wx.BoxSizer(wx.HORIZONTAL)
        lbl_dir = wx.StaticText(card, label=tr('vid_lbl_outdir', lang))
        lbl_dir.SetFont(Theme.font(9))
        lbl_dir.SetForegroundColour(Theme.TEXT_SECONDARY)
        self.txt_dir = wx.TextCtrl(card, value=default_dir or '')
        self.txt_dir.SetFont(Theme.font(9))
        btn_dir = FlatButton(card, label=tr('btn_dir', lang), variant='secondary', size=wx.Size(68, 28))
        btn_dir.Bind(wx.EVT_BUTTON, self._on_browse_dir)
        dir_row.Add(lbl_dir, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(8))
        dir_row.Add(self.txt_dir, 1, wx.EXPAND | wx.RIGHT, d(6))
        dir_row.Add(btn_dir, 0, wx.ALIGN_CENTER_VERTICAL)
        card.body.Add(dir_row, 0, wx.EXPAND | wx.BOTTOM, d(12))

        self.gauge = wx.Gauge(card, range=100, size=(-1, d(14)))
        self.lbl_status = wx.StaticText(card, label='')
        self.lbl_status.SetFont(Theme.font(8.5))
        self.lbl_status.SetForegroundColour(Theme.TEXT_MUTED)
        card.body.Add(self.gauge, 0, wx.EXPAND | wx.BOTTOM, d(4))
        card.body.Add(self.lbl_status, 0, wx.EXPAND)

        vbox.Add(card, 1, wx.EXPAND | wx.ALL, d(12))

        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_export = FlatButton(panel, label=tr('vid_btn_export', lang), variant='primary', size=wx.Size(130, 32))
        self.btn_close = FlatButton(panel, label=tr('batch_close', lang), variant='ghost', size=wx.Size(80, 32))
        self.btn_export.Bind(wx.EVT_BUTTON, self._on_export)
        self.btn_close.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_CLOSE) if not self._busy else None)
        btn_row.AddStretchSpacer(1)
        btn_row.Add(self.btn_export, 0, wx.RIGHT, d(8))
        btn_row.Add(self.btn_close, 0)
        vbox.Add(btn_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, d(12))

        panel.SetSizer(vbox)
        self.CentreOnParent()

    def _on_browse_dir(self, event):
        with wx.DirDialog(self, tr('dlg_select_dir', self.lang), self.txt_dir.GetValue().strip()) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                self.txt_dir.SetValue(dlg.GetPath())

    def _on_export(self, event):
        if self._busy:
            return
        do_overlay = self.chk_overlay.GetValue()
        do_dots = self.chk_dots.GetValue()
        if not (do_overlay or do_dots):
            wx.MessageBox(tr('vid_err_none', self.lang), tr('vid_dlg_title', self.lang), wx.OK | wx.ICON_WARNING, self)
            return

        out_dir = self.txt_dir.GetValue().strip()
        if not out_dir:
            return
        os.makedirs(out_dir, exist_ok=True)
        trail = int(self.spin_trail.GetValue())

        self._busy = True
        self.btn_export.Enable(False)
        self.btn_close.Enable(False)
        self.gauge.SetValue(0)

        def _prog(cur, tot, key):
            def _u():
                if self:
                    self.gauge.SetRange(max(1, tot))
                    self.gauge.SetValue(min(cur, tot))
                    self.lbl_status.SetLabel(tr(key, self.lang, cur=cur, tot=tot))
            wx.CallAfter(_u)

        def _worker():
            outputs = []
            try:
                if do_overlay:
                    p1 = os.path.join(out_dir, self.det.name + '.tracking_overlay.mp4')
                    self.det.export_tracking_overlay_video(
                        p1, trail_len=trail,
                        progress_cb=lambda c, t: _prog(c, t, 'vid_prog_overlay'),
                    )
                    outputs.append(p1)
                if do_dots:
                    p2 = os.path.join(out_dir, self.det.name + '.dots_only.mp4')
                    self.det.export_dots_only_video(
                        p2, trail_len=trail, lang=self.lang,
                        progress_cb=lambda c, t: _prog(c, t, 'vid_prog_dots'),
                    )
                    outputs.append(p2)
                wx.CallAfter(self._on_done, outputs, None)
            except Exception as exc:
                wx.CallAfter(self._on_done, outputs, exc)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_done(self, outputs, err):
        self._busy = False
        self.btn_export.Enable(True)
        self.btn_close.Enable(True)
        if err is not None:
            wx.MessageBox(str(err), tr('vid_dlg_title', self.lang), wx.OK | wx.ICON_ERROR, self)
            return
        self.lbl_status.SetLabel(tr('vid_done_title', self.lang))
        wx.MessageBox(
            tr('vid_done_body', self.lang, files='\n'.join(outputs)),
            tr('vid_done_title', self.lang),
            wx.OK | wx.ICON_INFORMATION,
            self,
        )


class ExportImagesDialog(wx.Dialog):
    """Dialog letting user pick exactly which HD (300/600 DPI) result photos & CSVs to export."""

    IMAGE_KEYS = [
        'summary_6panel',
        'velocity_curve',
        'check_frame',
        'diagnostic',
        'roi',
        'processed',
        'mass_signal',
        'spot_check',
    ]

    def __init__(self, parent, det, current_frame, default_dir='', lang='zh'):
        self.det = det
        self.current_frame = current_frame
        self.lang = lang
        super().__init__(
            parent,
            title=tr('img_dlg_title', lang),
            size=parent.FromDIP(wx.Size(650, 560)),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.SetBackgroundColour(Theme.BG)
        self._busy = False

        panel = wx.Panel(self)
        panel.SetBackgroundColour(Theme.BG)
        vbox = wx.BoxSizer(wx.VERTICAL)
        d = self.FromDIP

        card = CardPanel(panel, pad=12)

        top_row = wx.BoxSizer(wx.HORIZONTAL)
        lbl_desc = wx.StaticText(card, label=tr('img_dlg_desc', lang))
        lbl_desc.SetFont(Theme.font(9, bold=True))
        lbl_desc.SetForegroundColour(Theme.TEXT)
        btn_all = FlatButton(card, label=tr('img_btn_all', lang), variant='ghost', size=wx.Size(58, 24))
        btn_none = FlatButton(card, label=tr('img_btn_none', lang), variant='ghost', size=wx.Size(62, 24))
        btn_all.Bind(wx.EVT_BUTTON, lambda e: self._set_all(True))
        btn_none.Bind(wx.EVT_BUTTON, lambda e: self._set_all(False))
        top_row.Add(lbl_desc, 1, wx.ALIGN_CENTER_VERTICAL)
        top_row.Add(btn_all, 0, wx.RIGHT, d(4))
        top_row.Add(btn_none, 0)
        card.body.Add(top_row, 0, wx.EXPAND | wx.BOTTOM, d(8))

        self.chk_map = {}
        for key in self.IMAGE_KEYS:
            lbl = tr('img_k_' + key, lang, f=current_frame)
            cb = wx.CheckBox(card, label=lbl)
            cb.SetFont(Theme.font(9))
            cb.SetBackgroundColour(Theme.SURFACE)
            cb.SetValue(key in ('summary_6panel', 'velocity_curve', 'check_frame', 'diagnostic'))
            card.body.Add(cb, 0, wx.BOTTOM, d(6))
            self.chk_map[key] = cb

        div = wx.Panel(card, size=(-1, 1))
        div.SetBackgroundColour(Theme.BORDER)
        card.body.Add(div, 0, wx.EXPAND | wx.TOP | wx.BOTTOM, d(6))

        self.chk_coords_xlsx = wx.CheckBox(card, label=tr('img_chk_coords_xlsx', lang).replace('&', '&&'))
        self.chk_coords_xlsx.SetFont(Theme.font(9, bold=True))
        self.chk_coords_xlsx.SetBackgroundColour(Theme.SURFACE)
        self.chk_coords_xlsx.SetValue(True)
        card.body.Add(self.chk_coords_xlsx, 0, wx.BOTTOM, d(6))

        self.chk_csvs = wx.CheckBox(card, label=tr('img_chk_csvs', lang).replace('&', '&&'))
        self.chk_csvs.SetFont(Theme.font(9))
        self.chk_csvs.SetBackgroundColour(Theme.SURFACE)
        self.chk_csvs.SetValue(False)
        card.body.Add(self.chk_csvs, 0, wx.BOTTOM, d(10))

        # DPI selector
        dpi_row = wx.BoxSizer(wx.HORIZONTAL)
        lbl_dpi = wx.StaticText(card, label=tr('img_lbl_dpi', lang))
        lbl_dpi.SetFont(Theme.font(9))
        lbl_dpi.SetForegroundColour(Theme.TEXT_SECONDARY)
        self.choice_dpi = wx.Choice(card, choices=[tr('img_dpi_300', lang), tr('img_dpi_600', lang)])
        self.choice_dpi.SetFont(Theme.font(9))
        self.choice_dpi.SetSelection(0)
        dpi_row.Add(lbl_dpi, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(8))
        dpi_row.Add(self.choice_dpi, 1, wx.EXPAND)
        card.body.Add(dpi_row, 0, wx.EXPAND | wx.BOTTOM, d(8))

        # Output dir
        dir_row = wx.BoxSizer(wx.HORIZONTAL)
        lbl_dir = wx.StaticText(card, label=tr('img_lbl_outdir', lang))
        lbl_dir.SetFont(Theme.font(9))
        lbl_dir.SetForegroundColour(Theme.TEXT_SECONDARY)
        self.txt_dir = wx.TextCtrl(card, value=default_dir or '')
        self.txt_dir.SetFont(Theme.font(9))
        btn_dir = FlatButton(card, label=tr('btn_dir', lang), variant='secondary', size=wx.Size(68, 28))
        btn_dir.Bind(wx.EVT_BUTTON, self._on_browse_dir)
        dir_row.Add(lbl_dir, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(8))
        dir_row.Add(self.txt_dir, 1, wx.EXPAND | wx.RIGHT, d(6))
        dir_row.Add(btn_dir, 0, wx.ALIGN_CENTER_VERTICAL)
        card.body.Add(dir_row, 0, wx.EXPAND | wx.BOTTOM, d(10))

        self.gauge = wx.Gauge(card, range=100, size=(-1, d(14)))
        self.lbl_status = wx.StaticText(card, label='')
        self.lbl_status.SetFont(Theme.font(8.5))
        self.lbl_status.SetForegroundColour(Theme.TEXT_MUTED)
        card.body.Add(self.gauge, 0, wx.EXPAND | wx.BOTTOM, d(4))
        card.body.Add(self.lbl_status, 0, wx.EXPAND)

        vbox.Add(card, 1, wx.EXPAND | wx.ALL, d(12))

        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_export = FlatButton(panel, label=tr('img_btn_export', lang), variant='primary', size=wx.Size(130, 32))
        self.btn_close = FlatButton(panel, label=tr('batch_close', lang), variant='ghost', size=wx.Size(80, 32))
        self.btn_export.Bind(wx.EVT_BUTTON, self._on_export)
        self.btn_close.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_CLOSE) if not self._busy else None)
        btn_row.AddStretchSpacer(1)
        btn_row.Add(self.btn_export, 0, wx.RIGHT, d(8))
        btn_row.Add(self.btn_close, 0)
        vbox.Add(btn_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, d(12))

        panel.SetSizer(vbox)
        self.CentreOnParent()

    def _set_all(self, checked):
        for cb in self.chk_map.values():
            cb.SetValue(checked)

    def _on_browse_dir(self, event):
        with wx.DirDialog(self, tr('dlg_select_dir', self.lang), self.txt_dir.GetValue().strip()) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                self.txt_dir.SetValue(dlg.GetPath())

    def _on_export(self, event):
        if self._busy:
            return
        selected = [k for k, cb in self.chk_map.items() if cb.GetValue()]
        save_coords_xlsx = self.chk_coords_xlsx.GetValue()
        save_csvs = self.chk_csvs.GetValue()
        if not selected and not save_csvs and not save_coords_xlsx:
            wx.MessageBox(tr('img_err_none', self.lang), tr('img_dlg_title', self.lang), wx.OK | wx.ICON_WARNING, self)
            return
        out_dir = self.txt_dir.GetValue().strip()
        if not out_dir:
            return
        dpi = 600 if self.choice_dpi.GetSelection() == 1 else 300

        self._busy = True
        self.btn_export.Enable(False)
        self.btn_close.Enable(False)
        self.gauge.SetValue(0)

        def _prog(cur, tot, key):
            def _u():
                if self:
                    self.gauge.SetRange(max(1, tot))
                    self.gauge.SetValue(min(cur, tot))
                    self.lbl_status.SetLabel(tr('img_prog', self.lang, cur=cur, tot=tot, key=key))
            wx.CallAfter(_u)

        def _worker():
            try:
                saved = self.det.export_hd_images(
                    out_dir=out_dir,
                    selected_keys=selected,
                    dpi=dpi,
                    check_frame=self.current_frame,
                    lang=self.lang,
                    save_csvs=save_csvs,
                    save_coords_xlsx=save_coords_xlsx,
                    progress_cb=_prog,
                )
                wx.CallAfter(self._on_done, out_dir, saved, None)
            except Exception as exc:
                wx.CallAfter(self._on_done, out_dir, [], exc)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_done(self, out_dir, saved, err):
        self._busy = False
        self.btn_export.Enable(True)
        self.btn_close.Enable(True)
        if err is not None:
            wx.MessageBox(str(err), tr('img_dlg_title', self.lang), wx.OK | wx.ICON_ERROR, self)
            return
        self.lbl_status.SetLabel(tr('img_done_title', self.lang))
        wx.MessageBox(
            tr('img_done_body', self.lang, n=len(saved), out_dir=out_dir),
            tr('img_done_title', self.lang),
            wx.OK | wx.ICON_INFORMATION,
            self,
        )


class BatchProcessDialog(wx.Dialog):
    """Smart sequential batch processor:
      - Pick an entire folder OR multi-select specific videos.
      - Auto-detect vials + width-only cm/s calibration (or optional fixed .cfg).
      - Automatically creates a new subfolder inside the target folder with:
          * Styled 2-sheet Excel workbook (`batch_results.xlsx`) updated after every video
          * Per-video vial-check PNG (`01_<name>_check.png`) for instant visual QC
      - Stop anytime ("做到哪是哪"): preserves all completed videos & Excel rows immediately!
    """
    def __init__(self, parent, default_dir='', default_cfg='', vial_width_cm=2.5,
                 spot_params=None, default_timing_mode='per_vial', default_fixed_sec=5.0, lang='en'):
        self.lang = lang
        self._default_dir = default_dir or ''
        self._spot_params = dict(spot_params or {})
        self._video_paths = []
        self._base_folder = ''
        self._out_dir = ''
        self._worker = None
        self._stop_event = threading.Event()

        super().__init__(
            parent,
            title=tr('batch_title', lang),
            size=parent.FromDIP(wx.Size(830, 725)),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.SetMinSize(parent.FromDIP(wx.Size(680, 560)))
        self.SetBackgroundColour(Theme.BG)
        d = self.FromDIP

        panel = wx.Panel(self)
        panel.SetBackgroundColour(Theme.BG)
        vbox = wx.BoxSizer(wx.VERTICAL)

        # ---- Card 1: Video Queue (Folder or Multi-Select Videos) ----
        file_card = CardPanel(panel, title=tr('batch_sec_files', lang), pad=10)

        pick_row = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_pick_folder = FlatButton(file_card, label=tr('batch_btn_folder', lang), variant='primary', size=wx.Size(124, 28))
        self.btn_pick_files = FlatButton(file_card, label=tr('batch_btn_files', lang), variant='accent_soft', size=wx.Size(126, 28))
        self.chk_sub = wx.CheckBox(file_card, label=tr('batch_chk_sub', lang))
        self.chk_sub.SetFont(Theme.font(8.3))
        self.chk_sub.SetBackgroundColour(Theme.SURFACE)
        self.chk_sub.SetValue(False)

        self.btn_sel_all = FlatButton(file_card, label=tr('batch_btn_all', lang), variant='ghost', size=wx.Size(48, 24))
        self.btn_sel_none = FlatButton(file_card, label=tr('batch_btn_none', lang), variant='ghost', size=wx.Size(52, 24))
        self.btn_clear = FlatButton(file_card, label=tr('batch_btn_clear', lang), variant='ghost', size=wx.Size(52, 24))
        self.lbl_count = wx.StaticText(file_card, label=tr('batch_count', lang, sel=0, tot=0))
        self.lbl_count.SetFont(Theme.font(8.5, bold=True))
        self.lbl_count.SetForegroundColour(Theme.ACCENT)
        self.lbl_count.SetBackgroundColour(Theme.SURFACE)

        self.btn_pick_folder.Bind(wx.EVT_BUTTON, self._on_pick_folder)
        self.btn_pick_files.Bind(wx.EVT_BUTTON, self._on_pick_files)
        self.btn_sel_all.Bind(wx.EVT_BUTTON, self._on_sel_all)
        self.btn_sel_none.Bind(wx.EVT_BUTTON, self._on_sel_none)
        self.btn_clear.Bind(wx.EVT_BUTTON, self._on_clear_list)

        pick_row.Add(self.btn_pick_folder, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(8))
        pick_row.Add(self.btn_pick_files, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(10))
        pick_row.Add(self.chk_sub, 0, wx.ALIGN_CENTER_VERTICAL)
        pick_row.AddStretchSpacer(1)
        pick_row.Add(self.lbl_count, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(8))
        pick_row.Add(self.btn_sel_all, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(3))
        pick_row.Add(self.btn_sel_none, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(3))
        pick_row.Add(self.btn_clear, 0, wx.ALIGN_CENTER_VERTICAL)
        file_card.body.Add(pick_row, 0, wx.EXPAND | wx.BOTTOM, d(8))

        self.chk_list = wx.CheckListBox(file_card, size=wx.Size(-1, d(148)))
        self.chk_list.SetFont(Theme.font(8.8))
        self.chk_list.Bind(wx.EVT_CHECKLISTBOX, self._on_check_changed)
        file_card.body.Add(self.chk_list, 1, wx.EXPAND | wx.BOTTOM, d(6))

        self.lbl_out_hint = wx.StaticText(file_card, label=tr('batch_out_hint', lang))
        self.lbl_out_hint.SetFont(Theme.font(8.0))
        self.lbl_out_hint.SetForegroundColour(Theme.TEXT_MUTED)
        self.lbl_out_hint.SetBackgroundColour(Theme.SURFACE)
        file_card.body.Add(self.lbl_out_hint, 0, wx.EXPAND)
        vbox.Add(file_card, 0, wx.EXPAND | wx.ALL, d(10))

        # ---- Card 2: Mode (Auto-Detect vs Fixed .cfg) ----
        mode_card = CardPanel(panel, title=tr('batch_sec_mode', lang), pad=10)

        auto_row = wx.BoxSizer(wx.HORIZONTAL)
        self.rb_auto = wx.RadioButton(mode_card, label=tr('batch_mode_auto', lang).replace('&', '&&'), style=wx.RB_GROUP)
        self.rb_auto.SetFont(Theme.font(8.8, bold=True))
        self.rb_auto.SetBackgroundColour(Theme.SURFACE)
        self.rb_auto.SetValue(True)
        lbl_vw = wx.StaticText(mode_card, label=tr('batch_vial_w_lbl', lang))
        lbl_vw.SetFont(Theme.font(8.5))
        lbl_vw.SetForegroundColour(Theme.TEXT_SECONDARY)
        lbl_vw.SetBackgroundColour(Theme.SURFACE)
        self.txt_vial_w = wx.TextCtrl(mode_card, value=str(vial_width_cm), size=d(wx.Size(58, 24)))
        self.txt_vial_w.SetFont(Theme.font(8.8))
        auto_row.Add(self.rb_auto, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(8))
        auto_row.Add(lbl_vw, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(4))
        auto_row.Add(self.txt_vial_w, 0, wx.ALIGN_CENTER_VERTICAL)
        mode_card.body.Add(auto_row, 0, wx.EXPAND | wx.BOTTOM, d(6))

        cfg_row = wx.BoxSizer(wx.HORIZONTAL)
        self.rb_cfg = wx.RadioButton(mode_card, label=tr('batch_mode_cfg', lang))
        self.rb_cfg.SetFont(Theme.font(8.6))
        self.rb_cfg.SetBackgroundColour(Theme.SURFACE)
        self.txt_cfg = wx.TextCtrl(mode_card, value=default_cfg or '')
        self.txt_cfg.SetFont(Theme.font(8.6))
        self.btn_cfg = FlatButton(mode_card, label=tr('batch_browse', lang), variant='secondary', size=wx.Size(76, 26))
        self.btn_cfg.Bind(wx.EVT_BUTTON, self._on_browse_cfg)
        self.rb_auto.Bind(wx.EVT_RADIOBUTTON, self._on_mode_toggle)
        self.rb_cfg.Bind(wx.EVT_RADIOBUTTON, self._on_mode_toggle)
        cfg_row.Add(self.rb_cfg, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(6))
        cfg_row.Add(self.txt_cfg, 1, wx.EXPAND | wx.RIGHT, d(6))
        cfg_row.Add(self.btn_cfg, 0, wx.ALIGN_CENTER_VERTICAL)
        mode_card.body.Add(cfg_row, 0, wx.EXPAND | wx.BOTTOM, d(8))

        # Timing mode & per-video coordinate Excel export options
        opt_div = wx.Panel(mode_card, size=(-1, 1))
        opt_div.SetBackgroundColour(Theme.BORDER)
        mode_card.body.Add(opt_div, 0, wx.EXPAND | wx.BOTTOM, d(7))

        tm_row = wx.BoxSizer(wx.HORIZONTAL)
        lbl_tm = wx.StaticText(mode_card, label=tr('batch_timing_lbl', lang))
        lbl_tm.SetFont(Theme.font(8.6, bold=True))
        lbl_tm.SetForegroundColour(Theme.TEXT_SECONDARY)
        lbl_tm.SetBackgroundColour(Theme.SURFACE)
        self.choice_timing = wx.Choice(
            mode_card,
            choices=[tr('timing_per_vial', lang), tr('timing_half_to_top', lang), tr('timing_fixed_sec', lang)],
        )
        self.choice_timing.SetFont(Theme.font(8.6))
        _tm_init = 1 if default_timing_mode == 'half_to_top' else (2 if default_timing_mode == 'fixed_sec' else 0)
        self.choice_timing.SetSelection(_tm_init)
        self.choice_timing.Bind(wx.EVT_CHOICE, self._on_timing_toggle)

        self.lbl_fsec = wx.StaticText(mode_card, label=tr('batch_fixed_sec_lbl', lang))
        self.lbl_fsec.SetFont(Theme.font(8.5))
        self.lbl_fsec.SetForegroundColour(Theme.TEXT_SECONDARY)
        self.lbl_fsec.SetBackgroundColour(Theme.SURFACE)
        self.txt_fixed_sec = wx.TextCtrl(mode_card, value=str(default_fixed_sec), size=d(wx.Size(54, 24)))
        self.txt_fixed_sec.SetFont(Theme.font(8.6))

        tm_row.Add(lbl_tm, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(8))
        tm_row.Add(self.choice_timing, 1, wx.EXPAND | wx.RIGHT, d(8))
        tm_row.Add(self.lbl_fsec, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(4))
        tm_row.Add(self.txt_fixed_sec, 0, wx.ALIGN_CENTER_VERTICAL)
        mode_card.body.Add(tm_row, 0, wx.EXPAND | wx.BOTTOM, d(6))

        self.chk_export_coords = wx.CheckBox(mode_card, label=tr('batch_chk_coords', lang).replace('&', '&&'))
        self.chk_export_coords.SetFont(Theme.font(8.5))
        self.chk_export_coords.SetBackgroundColour(Theme.SURFACE)
        self.chk_export_coords.SetValue(False)
        mode_card.body.Add(self.chk_export_coords, 0, wx.EXPAND)

        self._sync_mode_controls()
        vbox.Add(mode_card, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, d(10))

        # ---- Card 3: Live Progress & Log ----
        log_card = CardPanel(panel, title=tr('batch_sec_prog', lang), pad=10)
        self.lbl_status = wx.StaticText(log_card, label=tr('batch_status_idle', lang))
        self.lbl_status.SetFont(Theme.font(8.5, bold=True))
        self.lbl_status.SetForegroundColour(Theme.TEXT)
        self.lbl_status.SetBackgroundColour(Theme.SURFACE)
        log_card.body.Add(self.lbl_status, 0, wx.EXPAND | wx.BOTTOM, d(6))

        self.gauge = wx.Gauge(log_card, range=100, size=wx.Size(-1, d(14)))
        log_card.body.Add(self.gauge, 0, wx.EXPAND | wx.BOTTOM, d(8))

        self.txt_log = wx.TextCtrl(log_card, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.HSCROLL)
        self.txt_log.SetFont(Theme.font(8.4))
        self.txt_log.SetBackgroundColour(Theme.SURFACE_ALT)
        log_card.body.Add(self.txt_log, 1, wx.EXPAND)
        vbox.Add(log_card, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, d(10))

        # ---- Bottom Action Bar ----
        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_open_out = FlatButton(panel, label=tr('batch_open_out', lang), variant='accent_soft', size=wx.Size(142, 32))
        self.btn_open_out.Enable(False)
        self.btn_start = FlatButton(panel, label=tr('batch_start', lang), variant='primary', size=wx.Size(142, 32))
        self.btn_stop = FlatButton(panel, label=tr('batch_stop', lang), variant='secondary', size=wx.Size(102, 32))
        self.btn_stop.Enable(False)
        self.btn_close = FlatButton(panel, label=tr('batch_close', lang), variant='ghost', size=wx.Size(76, 32))

        self.btn_open_out.Bind(wx.EVT_BUTTON, self._on_open_output_dir)
        self.btn_start.Bind(wx.EVT_BUTTON, self._on_start)
        self.btn_stop.Bind(wx.EVT_BUTTON, self._on_stop)
        self.btn_close.Bind(wx.EVT_BUTTON, self._on_close)

        btn_row.Add(self.btn_open_out, 0, wx.RIGHT, d(8))
        btn_row.AddStretchSpacer(1)
        btn_row.Add(self.btn_start, 0, wx.RIGHT, d(8))
        btn_row.Add(self.btn_stop, 0, wx.RIGHT, d(8))
        btn_row.Add(self.btn_close, 0)
        vbox.Add(btn_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, d(12))

        panel.SetSizer(vbox)
        self.Bind(wx.EVT_CLOSE, self._on_close)
        self.CentreOnParent()

    def _sync_mode_controls(self):
        is_auto = self.rb_auto.GetValue()
        self.txt_vial_w.Enable(is_auto)
        self.txt_cfg.Enable(not is_auto)
        self.btn_cfg.Enable(not is_auto)
        is_fixed = (self.choice_timing.GetSelection() == 2)
        self.txt_fixed_sec.Enable(is_fixed)

    def _on_mode_toggle(self, event):
        self._sync_mode_controls()

    def _on_timing_toggle(self, event):
        self._sync_mode_controls()

    def _refresh_queue_ui(self):
        self.chk_list.Clear()
        for p in self._video_paths:
            if self._base_folder:
                try:
                    disp = os.path.relpath(p, self._base_folder)
                except Exception:
                    disp = os.path.basename(p)
            else:
                disp = os.path.basename(p)
            idx = self.chk_list.Append(disp)
            self.chk_list.Check(idx, True)
        self._update_count_label()
        if self._base_folder:
            self.lbl_out_hint.SetLabelText(tr('batch_out_dir_set', self.lang, folder=self._base_folder))
        else:
            self.lbl_out_hint.SetLabelText(tr('batch_out_hint', self.lang))

    def _update_count_label(self):
        tot = len(self._video_paths)
        sel = len(self.chk_list.GetCheckedItems())
        self.lbl_count.SetLabelText(tr('batch_count', self.lang, sel=sel, tot=tot))

    def _on_check_changed(self, event):
        self._update_count_label()

    def _on_pick_folder(self, event):
        with wx.DirDialog(
            self,
            tr('batch_dlg_pick_folder', self.lang),
            defaultPath=self._base_folder or self._default_dir or '',
            style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST,
        ) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            folder = dlg.GetPath()
        vids = FreeClimber_main.discover_videos_in_folder(folder, recursive=self.chk_sub.GetValue())
        if not vids:
            wx.MessageBox(tr('batch_no_found', self.lang), tr('batch_title', self.lang), wx.OK | wx.ICON_INFORMATION, self)
            return
        self._base_folder = folder
        self._video_paths = vids
        self._refresh_queue_ui()

    def _on_pick_files(self, event):
        with wx.FileDialog(
            self,
            tr('batch_dlg_pick_files', self.lang),
            defaultDir=self._base_folder or self._default_dir or '',
            wildcard="Video files (*.mp4;*.mov;*.avi;*.h264;*.mkv;*.m4v)|*.mp4;*.mov;*.avi;*.h264;*.mkv;*.m4v|All files (*.*)|*.*",
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE,
        ) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            paths = dlg.GetPaths()
        if not paths:
            return
        paths = [p for p in paths if FreeClimber_main.is_valid_source_video(p)]
        if not paths:
            wx.MessageBox(tr('batch_no_found', self.lang), tr('batch_title', self.lang), wx.OK | wx.ICON_INFORMATION, self)
            return
        try:
            self._base_folder = os.path.commonpath([os.path.dirname(os.path.abspath(p)) for p in paths])
        except Exception:
            self._base_folder = os.path.dirname(os.path.abspath(paths[0]))
        self._video_paths = sorted(paths)
        self._refresh_queue_ui()

    def _on_sel_all(self, event):
        for i in range(self.chk_list.GetCount()):
            self.chk_list.Check(i, True)
        self._update_count_label()

    def _on_sel_none(self, event):
        for i in range(self.chk_list.GetCount()):
            self.chk_list.Check(i, False)
        self._update_count_label()

    def _on_clear_list(self, event):
        self._video_paths = []
        self._base_folder = ''
        self._refresh_queue_ui()

    def _on_browse_cfg(self, event):
        with wx.FileDialog(
            self, tr('dlg_open_cfg', self.lang), self._base_folder or self._default_dir or "", "",
            "Config files (*.cfg)|*.cfg|All files (*.*)|*.*",
            wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        ) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                self.txt_cfg.SetValue(dlg.GetPath())

    def _set_running_ui(self, running):
        for ctrl in (self.btn_pick_folder, self.btn_pick_files, self.chk_sub,
                     self.btn_sel_all, self.btn_sel_none, self.btn_clear,
                     self.chk_list, self.rb_auto, self.rb_cfg,
                     self.choice_timing, self.chk_export_coords, self.btn_start):
            ctrl.Enable(not running)
        if not running:
            self._sync_mode_controls()
        else:
            self.txt_vial_w.Enable(False)
            self.txt_cfg.Enable(False)
            self.btn_cfg.Enable(False)
            self.txt_fixed_sec.Enable(False)
        self.btn_stop.Enable(running)

    def _append_log(self, text):
        self.txt_log.AppendText(text + '\n')

    def _on_progress(self, current, total, msg, out_dir=None):
        def _update():
            if not self:
                return
            if out_dir and os.path.isdir(out_dir):
                self._out_dir = out_dir
                self.btn_open_out.Enable(True)
            if total > 0:
                self.gauge.SetRange(total)
                self.gauge.SetValue(min(current, total))
            self.lbl_status.SetLabelText(msg)
            self._append_log(msg)
        wx.CallAfter(_update)

    def _on_start(self, event):
        checked_indices = list(self.chk_list.GetCheckedItems())
        selected_videos = [self._video_paths[i] for i in checked_indices if 0 <= i < len(self._video_paths)]
        if not selected_videos:
            wx.MessageBox(tr('batch_no_videos', self.lang), tr('batch_title', self.lang), wx.OK | wx.ICON_WARNING, self)
            return

        cfg_path = None
        vial_w = 2.5
        if self.rb_cfg.GetValue():
            cfg_path = self.txt_cfg.GetValue().strip()
            if not cfg_path or not os.path.isfile(cfg_path):
                wx.MessageBox(tr('batch_missing_cfg', self.lang), tr('batch_title', self.lang), wx.OK | wx.ICON_WARNING, self)
                return
        else:
            try:
                vial_w = float(self.txt_vial_w.GetValue())
                if vial_w <= 0:
                    vial_w = 2.5
            except Exception:
                vial_w = 2.5

        self.txt_log.Clear()
        self.gauge.SetValue(0)
        self._out_dir = ''
        self.btn_open_out.Enable(False)
        self._stop_event.clear()
        self._set_running_ui(True)

        base_folder = self._base_folder
        spot_params = dict(self._spot_params)
        tm_idx = self.choice_timing.GetSelection()
        timing_mode = 'half_to_top' if tm_idx == 1 else ('fixed_sec' if tm_idx == 2 else 'per_vial')
        try:
            fixed_sec = max(0.5, float(self.txt_fixed_sec.GetValue()))
        except Exception:
            fixed_sec = 5.0
        export_coords = bool(self.chk_export_coords.GetValue())
        lang = self.lang

        def _run():
            res = None
            err = None
            try:
                res = FreeClimber_main.run_auto_batch(
                    video_files=selected_videos,
                    base_folder=base_folder,
                    vial_width_cm=vial_w,
                    config_file=cfg_path,
                    spot_params=spot_params,
                    timing_mode=timing_mode,
                    fixed_duration_sec=fixed_sec,
                    export_coords=export_coords,
                    lang=lang,
                    progress_cb=self._on_progress,
                    stop_event=self._stop_event,
                )
            except Exception as exc:
                err = exc
            finally:
                def _done():
                    if not self:
                        return
                    self._set_running_ui(False)
                    if err is not None:
                        self._append_log("ERROR: %s" % err)
                        wx.MessageBox(str(err), tr('batch_title', lang), wx.OK | wx.ICON_ERROR, self)
                    elif res is not None:
                        if res.get('out_dir') and os.path.isdir(res['out_dir']):
                            self._out_dir = res['out_dir']
                            self.btn_open_out.Enable(True)
                        if res.get('cancelled'):
                            wx.MessageBox(
                                tr('batch_stopped_body', lang, ok=res['completed'], fail=res['failed'], out_dir=res['out_dir']),
                                tr('batch_stopped_title', lang),
                                wx.OK | wx.ICON_INFORMATION,
                                self,
                            )
                        else:
                            wx.MessageBox(
                                tr('batch_done_body', lang, ok=res['completed'], fail=res['failed'], out_dir=res['out_dir']),
                                tr('batch_done_title', lang),
                                wx.OK | wx.ICON_INFORMATION,
                                self,
                            )
                wx.CallAfter(_done)

        self._worker = threading.Thread(target=_run, daemon=True)
        self._worker.start()

    def _on_stop(self, event):
        self._stop_event.set()
        msg = tr('batch_stopping', self.lang)
        self.lbl_status.SetLabelText(msg)
        self._append_log(msg)
        self.btn_stop.Enable(False)

    def _on_open_output_dir(self, event):
        if not self._out_dir or not os.path.isdir(self._out_dir):
            return
        try:
            if sys.platform == 'win32':
                os.startfile(self._out_dir)
            elif sys.platform == 'darwin':
                import subprocess
                subprocess.Popen(['open', self._out_dir])
            else:
                import subprocess
                subprocess.Popen(['xdg-open', self._out_dir])
        except Exception:
            pass

    def _on_close(self, event):
        if self._worker and self._worker.is_alive():
            self._stop_event.set()
        self.EndModal(wx.ID_CLOSE)


class App(wx.App):
    '''Show minimalist SplashFrame immediately, load heavy modules in background, then open main_gui.'''
    def OnInit(self):
        lang = load_saved_language(default='en')
        self.splash = SplashFrame(
            version_str=version,
            subtitle_text=tr('splash_sub', lang),
            init_status=tr('splash_init', lang),
        )
        self.splash.Show(True)
        self.splash.Update()

        def _prog(frac, msg_key):
            if self.splash:
                wx.CallAfter(self.splash.set_progress, frac, tr(msg_key, lang))

        def _loader():
            try:
                _load_heavy_modules(progress_cb=_prog)
                wx.CallAfter(self._launch_main, None)
            except Exception as exc:
                wx.CallAfter(self._launch_main, exc)

        threading.Thread(target=_loader, daemon=True).start()
        return True

    def _launch_main(self, error):
        if error is not None:
            if self.splash:
                self.splash.finish_and_close()
                self.splash = None
            wx.MessageBox(
                "Failed to initialize FreeClimber:\n\n%s" % error,
                "Startup Error",
                wx.OK | wx.ICON_ERROR,
            )
            self.ExitMainLoop()
            return

        if self.splash:
            self.splash.set_progress(1.0, tr('splash_ui', load_saved_language(default='en')))
            wx.YieldIfNeeded()

        frame = create(None, file_name)
        self.SetTopWindow(frame)
        frame.Show(True)
        frame.Raise()

        if self.splash:
            self.splash.finish_and_close()
            self.splash = None


class main_gui(wx.Frame):
    '''Crisp 1920x1080 HiDPI minimalist bilingual FreeClimber GUI with live results scrubbing & exports.'''

    def __init__(self, parent, file_path):
        _load_heavy_modules()
        self.args = args
        self.lang = load_saved_language(default='en')

        self.detector = None
        self.loaded_video_file = None
        self.video_file = file_path if (file_path and os.path.isfile(file_path)) else None
        self.file_suffix = ''
        self.folder = ''
        self.name = ''
        self.name_noext = ''
        self.last_saved_cfg = ''
        self._busy = False
        self._view_mode = 'welcome'  # 'welcome' | 'roi' | 'results'
        self._has_results = False
        self._results_artists = None

        ## Visual trim & scrub state
        self.crop_0 = 0
        self.crop_n = 0
        self.current_frame = 0
        self._playing = False

        ## ROI interaction & blitting state
        self.pressed = False
        self._roi_mode = False
        self._roi_bg = None
        self._preview_im = None
        self.rect = None
        self._roi_handles_artist = None
        self._drag_mode = None
        self._drag_started = False
        self._drag_press_disp = None
        self._drag_press_data = None
        self._drag_orig_rect = None
        self._drag_orig_vials = None
        self._auto_vial_artists = []
        self.auto_vial_boxes_abs = None
        self.vial_boxes_rel = None
        self.axes = []
        self.x0, self.y0, self.x1, self.y1 = 0, 0, 0, 0

        ## Crisp 1920x1080 target window size (clamped gracefully to monitor usable area)
        try:
            area = wx.Display(0).GetClientArea()
            win_w = min(1920, area.width)
            win_h = min(1080, area.height)
        except Exception:
            win_w, win_h = 1920, 1080

        super().__init__(
            parent,
            title=tr('app_title', self.lang, version=version),
            size=wx.Size(win_w, win_h),
            style=wx.DEFAULT_FRAME_STYLE,
        )
        self.SetMinSize(self.FromDIP(wx.Size(1020, 660)))
        self.SetBackgroundColour(Theme.BG)

        self._build_ui()

        ## Connect Matplotlib & cursor events ONCE
        self.canvas.Bind(wx.EVT_ENTER_WINDOW, self.ChangeCursor)
        self.canvas.mpl_connect('button_press_event', self.draw_rectangle)
        self.canvas.mpl_connect('button_release_event', self.on_release)
        self.canvas.mpl_connect('motion_notify_event', self.on_motion)
        self.canvas.mpl_connect('draw_event', self._on_canvas_draw)

        ## Playback timer
        self._play_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._on_play_tick, self._play_timer)
        self.Bind(wx.EVT_CLOSE, self._on_frame_close)

        ## Drag-and-drop support
        self.SetDropTarget(VideoDropTarget(self))

        ## Parameter registry
        self.numeric_controls = [
            ('x', self.input_x),
            ('y', self.input_y),
            ('w', self.input_w),
            ('h', self.input_h),
            ('check_frame', self.input_check_frame),
            ('blank_0', self.input_blank_0),
            ('blank_n', self.input_blank_n),
            ('threshold', self.input_threshold),
            ('diameter', self.input_diameter),
            ('minmass', self.input_minmass),
            ('maxsize', self.input_maxsize),
            ('ecc_low', self.input_ecc_low),
            ('ecc_high', self.input_ecc_high),
            ('vials', self.input_vials),
            ('window', self.input_window),
            ('pixel_to_cm', self.input_pixel_to_cm),
            ('frame_rate', self.input_frame_rate),
            ('vial_id_vars', self.input_vial_id_vars),
            ('outlier_TB', self.input_outlier_TB),
            ('outlier_LR', self.input_outlier_LR),
        ]
        self.string_controls = [
            ('naming_convention', self.input_naming_convention),
            ('path_project', self.input_path_project),
        ]
        self.bool_controls = [
            ('convert_to_cm_sec', self.input_convert_to_cm_sec),
            ('trim_outliers', self.input_checkBox_trim_outliers),
        ]

        self.apply_language()
        self._set_busy(False)
        self.Centre()

        if self.video_file:
            self.load_video(force_decode=True)
        else:
            self._show_welcome_canvas()
            self.status_bar.SetStatusText(tr('status_ready', self.lang), 0)

    def _t(self, key, **kwargs):
        return tr(key, self.lang, **kwargs)

    # ------------------------------------------------------------------
    # Modern HiDPI UI Construction
    # ------------------------------------------------------------------
    def _make_input(self, parent, value='', width=68):
        ctrl = wx.TextCtrl(parent, value=value, size=self.FromDIP(wx.Size(width, 25)), style=wx.TE_PROCESS_ENTER)
        ctrl.SetFont(Theme.font(9))
        return ctrl

    def _make_label(self, parent, text=''):
        lbl = wx.StaticText(parent, label=text)
        lbl.SetFont(Theme.font(8.5))
        lbl.SetForegroundColour(Theme.TEXT_SECONDARY)
        lbl.SetBackgroundColour(Theme.SURFACE)
        return lbl

    def _add_field_row(self, card, lbl_ctrl, right_widget, tip_key=None):
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(lbl_ctrl, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, self.FromDIP(8))
        row.Add(right_widget, 0, wx.ALIGN_CENTER_VERTICAL)
        card.body.Add(row, 0, wx.EXPAND | wx.BOTTOM, self.FromDIP(6))
        if tip_key:
            self._tooltip_bindings.append((lbl_ctrl, tip_key))
            if isinstance(right_widget, wx.Window):
                self._tooltip_bindings.append((right_widget, tip_key))

    def _build_ui(self):
        self._tooltip_bindings = []
        d = self.FromDIP
        root = wx.BoxSizer(wx.VERTICAL)

        # ---- Top Header Bar ----
        header = wx.Panel(self)
        header.SetBackgroundColour(Theme.SURFACE)
        header_sizer = wx.BoxSizer(wx.HORIZONTAL)

        brand_col = wx.BoxSizer(wx.VERTICAL)
        brand_row = wx.BoxSizer(wx.HORIZONTAL)
        lbl_brand = wx.StaticText(header, label='FreeClimber')
        lbl_brand.SetFont(Theme.font(13, bold=True))
        lbl_brand.SetForegroundColour(Theme.TEXT)
        lbl_ver = wx.StaticText(header, label='  v%s' % version)
        lbl_ver.SetFont(Theme.font(8.5, bold=True))
        lbl_ver.SetForegroundColour(Theme.ACCENT)
        lbl_credit = wx.StaticText(header, label='  ·  adapted by Zhenyu')
        lbl_credit.SetFont(Theme.font(8.5))
        lbl_credit.SetForegroundColour(Theme.TEXT_MUTED)
        brand_row.Add(lbl_brand, 0, wx.ALIGN_BOTTOM)
        brand_row.Add(lbl_ver, 0, wx.ALIGN_BOTTOM | wx.BOTTOM, d(2))
        brand_row.Add(lbl_credit, 0, wx.ALIGN_BOTTOM | wx.BOTTOM, d(2))

        self.lbl_subtitle = wx.StaticText(header, label='')
        self.lbl_subtitle.SetFont(Theme.font(8.5))
        self.lbl_subtitle.SetForegroundColour(Theme.TEXT_MUTED)

        brand_col.Add(brand_row, 0)
        brand_col.Add(self.lbl_subtitle, 0, wx.TOP, d(1))
        header_sizer.Add(brand_col, 1, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, d(16))

        self.button_browse_video = FlatButton(header, variant='primary', size=wx.Size(96, 32))
        self.button_load_config = FlatButton(header, variant='secondary', size=wx.Size(92, 32))
        self.button_store_parameters = FlatButton(header, variant='secondary', size=wx.Size(92, 32))
        self.button_batch_process = FlatButton(header, variant='secondary', size=wx.Size(96, 32))
        self.button_lang = FlatButton(header, variant='pill', size=wx.Size(64, 30))

        self.button_browse_video.Bind(wx.EVT_BUTTON, self.OnButton_Browse)
        self.button_load_config.Bind(wx.EVT_BUTTON, self.OnButton_LoadConfig)
        self.button_store_parameters.Bind(wx.EVT_BUTTON, self.OnButton_strParButton)
        self.button_batch_process.Bind(wx.EVT_BUTTON, self.OnButton_BatchProcess)
        self.button_lang.Bind(wx.EVT_BUTTON, self.OnButton_ToggleLang)

        for btn in (self.button_browse_video, self.button_load_config,
                    self.button_store_parameters, self.button_batch_process):
            header_sizer.Add(btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(8))
        header_sizer.Add(self.button_lang, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT | wx.RIGHT, d(8))

        header.SetSizer(header_sizer)
        header.SetMinSize(wx.Size(-1, d(58)))
        root.Add(header, 0, wx.EXPAND)

        hdr_div = wx.Panel(self, size=(-1, 1))
        hdr_div.SetBackgroundColour(Theme.BORDER)
        root.Add(hdr_div, 0, wx.EXPAND)

        # ---- Main Workspace: Left Sidebar + Right Stage ----
        workspace = wx.BoxSizer(wx.HORIZONTAL)

        left_col = wx.Panel(self)
        left_col.SetBackgroundColour(Theme.BG)
        sb_w = d(356)
        left_col.SetMinSize(wx.Size(sb_w, -1))
        left_col.SetMaxSize(wx.Size(sb_w, -1))
        left_sizer = wx.BoxSizer(wx.VERTICAL)

        self.sidebar = wx.ScrolledWindow(left_col, style=wx.VSCROLL)
        self.sidebar.SetBackgroundColour(Theme.BG)
        self.sidebar.SetScrollRate(0, d(18))
        sb_sizer = wx.BoxSizer(wx.VERTICAL)

        # Card 1: Calibration & FPS
        self.card_cal = CardPanel(self.sidebar, title='', pad=10)
        self.lbl_px_cm = self._make_label(self.card_cal)
        self.input_pixel_to_cm = self._make_input(self.card_cal, '1', 84)
        self._add_field_row(self.card_cal, self.lbl_px_cm, self.input_pixel_to_cm, 'tip_px_cm')

        self.lbl_vial_size = self._make_label(self.card_cal)
        self.input_vial_w_cm = self._make_input(self.card_cal, '2.5', 84)
        self._add_field_row(self.card_cal, self.lbl_vial_size, self.input_vial_w_cm, 'tip_vial_size')

        self.lbl_fps = self._make_label(self.card_cal)
        self.input_frame_rate = self._make_input(self.card_cal, '25', 84)
        self.input_frame_rate.Bind(wx.EVT_TEXT, self._on_fps_edited)
        self._add_field_row(self.card_cal, self.lbl_fps, self.input_frame_rate, 'tip_fps')

        self.input_convert_to_cm_sec = wx.CheckBox(self.card_cal, label='')
        self.input_convert_to_cm_sec.SetFont(Theme.font(8.5))
        self.input_convert_to_cm_sec.SetBackgroundColour(Theme.SURFACE)
        self.card_cal.body.Add(self.input_convert_to_cm_sec, 0, wx.TOP, d(2))
        self._tooltip_bindings.append((self.input_convert_to_cm_sec, 'tip_cm_sec'))
        sb_sizer.Add(self.card_cal, 0, wx.EXPAND | wx.BOTTOM, d(10))

        # Card 2: ROI
        self.card_roi = CardPanel(self.sidebar, title='', pad=10)
        self.lbl_roi_hint = wx.StaticText(self.card_roi, label='')
        self.lbl_roi_hint.SetFont(Theme.font(8))
        self.lbl_roi_hint.SetForegroundColour(Theme.TEXT_MUTED)
        self.lbl_roi_hint.SetBackgroundColour(Theme.SURFACE)
        self.card_roi.body.Add(self.lbl_roi_hint, 0, wx.BOTTOM, d(6))

        self.button_auto_vials = FlatButton(self.card_roi, variant='accent_soft', size=wx.Size(-1, 30))
        self.button_auto_vials.Bind(wx.EVT_BUTTON, self.OnButton_AutoDetectVials)
        self.card_roi.body.Add(self.button_auto_vials, 0, wx.EXPAND | wx.BOTTOM, d(8))
        self._tooltip_bindings.append((self.button_auto_vials, 'tip_auto_vials'))

        self.lbl_vials = self._make_label(self.card_roi)
        self.input_vials = self._make_input(self.card_roi, '1', 84)
        self.input_vials.Bind(wx.EVT_TEXT, self._on_vials_manual_edit)
        self._add_field_row(self.card_roi, self.lbl_vials, self.input_vials, 'tip_vials')

        roi_grid = wx.FlexGridSizer(2, 4, d(6), d(6))
        roi_grid.AddGrowableCol(1, 1)
        roi_grid.AddGrowableCol(3, 1)
        self.lbl_x = self._make_label(self.card_roi)
        self.input_x = self._make_input(self.card_roi, '0', 60)
        self.lbl_y = self._make_label(self.card_roi)
        self.input_y = self._make_input(self.card_roi, '0', 60)
        self.lbl_w = self._make_label(self.card_roi)
        self.input_w = self._make_input(self.card_roi, '0', 60)
        self.lbl_h = self._make_label(self.card_roi)
        self.input_h = self._make_input(self.card_roi, '0', 60)
        for ctrl in (self.input_x, self.input_y, self.input_w, self.input_h):
            ctrl.Bind(wx.EVT_TEXT_ENTER, self._on_roi_text_commit)
            ctrl.Bind(wx.EVT_KILL_FOCUS, self._on_roi_text_focus_lost)
        for w_item in (self.lbl_x, self.input_x, self.lbl_y, self.input_y,
                       self.lbl_w, self.input_w, self.lbl_h, self.input_h):
            flag = wx.ALIGN_CENTER_VERTICAL if isinstance(w_item, wx.StaticText) else wx.EXPAND
            roi_grid.Add(w_item, 0, flag)
        self.card_roi.body.Add(roi_grid, 0, wx.EXPAND | wx.BOTTOM, d(6))

        self.checkBox_fixed_ROI = wx.CheckBox(self.card_roi, label='')
        self.checkBox_fixed_ROI.SetFont(Theme.font(8.5))
        self.checkBox_fixed_ROI.SetBackgroundColour(Theme.SURFACE)
        self.checkBox_fixed_ROI.SetValue(False)
        self.checkBox_fixed_ROI.Bind(wx.EVT_CHECKBOX, self._on_fixed_roi_toggled)
        self.card_roi.body.Add(self.checkBox_fixed_ROI, 0)
        self._tooltip_bindings.append((self.checkBox_fixed_ROI, 'tip_fixed_roi'))
        sb_sizer.Add(self.card_roi, 0, wx.EXPAND | wx.BOTTOM, d(10))

        # Card 3: Spot Detection
        self.card_spot = CardPanel(self.sidebar, title='', pad=10)
        self.lbl_diameter = self._make_label(self.card_spot)
        self.input_diameter = self._make_input(self.card_spot, '7', 84)
        self._add_field_row(self.card_spot, self.lbl_diameter, self.input_diameter, 'tip_diameter')

        self.lbl_maxsize = self._make_label(self.card_spot)
        self.input_maxsize = self._make_input(self.card_spot, '11', 84)
        self._add_field_row(self.card_spot, self.lbl_maxsize, self.input_maxsize, 'tip_maxsize')

        self.lbl_minmass = self._make_label(self.card_spot)
        self.input_minmass = self._make_input(self.card_spot, '100', 84)
        self._add_field_row(self.card_spot, self.lbl_minmass, self.input_minmass, 'tip_minmass')

        self.lbl_threshold = self._make_label(self.card_spot)
        self.input_threshold = self._make_input(self.card_spot, '"auto"', 84)
        self._add_field_row(self.card_spot, self.lbl_threshold, self.input_threshold, 'tip_threshold')

        self.lbl_ecc = self._make_label(self.card_spot)
        ecc_pair = wx.BoxSizer(wx.HORIZONTAL)
        self.input_ecc_low = self._make_input(self.card_spot, '0', 46)
        dash = self._make_label(self.card_spot, '–')
        self.input_ecc_high = self._make_input(self.card_spot, '1', 46)
        ecc_pair.Add(self.input_ecc_low, 0, wx.RIGHT, d(4))
        ecc_pair.Add(dash, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(4))
        ecc_pair.Add(self.input_ecc_high, 0)
        row_ecc = wx.BoxSizer(wx.HORIZONTAL)
        row_ecc.Add(self.lbl_ecc, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(8))
        row_ecc.Add(ecc_pair, 0, wx.ALIGN_CENTER_VERTICAL)
        self.card_spot.body.Add(row_ecc, 0, wx.EXPAND)
        self._tooltip_bindings.append((self.lbl_ecc, 'tip_ecc'))
        self._tooltip_bindings.append((self.input_ecc_low, 'tip_ecc'))
        self._tooltip_bindings.append((self.input_ecc_high, 'tip_ecc'))
        sb_sizer.Add(self.card_spot, 0, wx.EXPAND | wx.BOTTOM, d(10))

        # Card 4: Analysis & Filtering
        self.card_ana = CardPanel(self.sidebar, title='', pad=10)

        self.lbl_window = self._make_label(self.card_ana)
        self.input_window = self._make_input(self.card_ana, '50', 84)
        self._add_field_row(self.card_ana, self.lbl_window, self.input_window, 'tip_window')

        self.lbl_bg_frames = self._make_label(self.card_ana)
        bg_pair = wx.BoxSizer(wx.HORIZONTAL)
        self.input_blank_0 = self._make_input(self.card_ana, '0', 46)
        bg_dash = self._make_label(self.card_ana, '–')
        self.input_blank_n = self._make_input(self.card_ana, '0', 46)
        bg_pair.Add(self.input_blank_0, 0, wx.RIGHT, d(4))
        bg_pair.Add(bg_dash, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(4))
        bg_pair.Add(self.input_blank_n, 0)
        row_bg = wx.BoxSizer(wx.HORIZONTAL)
        row_bg.Add(self.lbl_bg_frames, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(8))
        row_bg.Add(bg_pair, 0, wx.ALIGN_CENTER_VERTICAL)
        self.card_ana.body.Add(row_bg, 0, wx.EXPAND | wx.BOTTOM, d(6))
        self._tooltip_bindings.append((self.lbl_bg_frames, 'tip_bg_frames'))

        self.lbl_check_frame = self._make_label(self.card_ana)
        self.input_check_frame = self._make_input(self.card_ana, '0', 84)
        self.input_check_frame.Bind(wx.EVT_TEXT, self._on_check_frame_edited)
        self._add_field_row(self.card_ana, self.lbl_check_frame, self.input_check_frame, 'tip_check_frame')

        self.input_checkBox_trim_outliers = wx.CheckBox(self.card_ana, label='')
        self.input_checkBox_trim_outliers.SetFont(Theme.font(8.5))
        self.input_checkBox_trim_outliers.SetBackgroundColour(Theme.SURFACE)
        self.card_ana.body.Add(self.input_checkBox_trim_outliers, 0, wx.BOTTOM, d(4))
        self._tooltip_bindings.append((self.input_checkBox_trim_outliers, 'tip_trim_outliers'))

        out_row = wx.BoxSizer(wx.HORIZONTAL)
        lbl_tb = self._make_label(self.card_ana, 'TB:')
        self.input_outlier_TB = self._make_input(self.card_ana, '1', 50)
        lbl_lr = self._make_label(self.card_ana, 'LR:')
        self.input_outlier_LR = self._make_input(self.card_ana, '3', 50)
        out_row.Add(lbl_tb, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(4))
        out_row.Add(self.input_outlier_TB, 0, wx.RIGHT, d(12))
        out_row.Add(lbl_lr, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(4))
        out_row.Add(self.input_outlier_LR, 0)
        self.card_ana.body.Add(out_row, 0, wx.LEFT, d(18))
        sb_sizer.Add(self.card_ana, 0, wx.EXPAND | wx.BOTTOM, d(10))

        # Card 5: Naming & Project
        self.card_proj = CardPanel(self.sidebar, title='', pad=10)
        self.lbl_naming = self._make_label(self.card_proj)
        self.card_proj.body.Add(self.lbl_naming, 0, wx.BOTTOM, d(3))
        self.input_naming_convention = self._make_input(self.card_proj, '', 200)
        self.card_proj.body.Add(self.input_naming_convention, 0, wx.EXPAND | wx.BOTTOM, d(6))
        self._tooltip_bindings.append((self.lbl_naming, 'tip_naming'))
        self._tooltip_bindings.append((self.input_naming_convention, 'tip_naming'))

        self.lbl_vial_vars = self._make_label(self.card_proj)
        self.input_vial_id_vars = self._make_input(self.card_proj, '2', 64)
        self._add_field_row(self.card_proj, self.lbl_vial_vars, self.input_vial_id_vars, 'tip_vial_vars')

        self.lbl_project = self._make_label(self.card_proj)
        self.card_proj.body.Add(self.lbl_project, 0, wx.BOTTOM, d(3))
        proj_row = wx.BoxSizer(wx.HORIZONTAL)
        self.input_path_project = self._make_input(self.card_proj, '', 160)
        self.button_browse_proj = FlatButton(self.card_proj, variant='secondary', size=wx.Size(58, 26))
        self.button_browse_proj.Bind(wx.EVT_BUTTON, self._on_browse_project_dir)
        proj_row.Add(self.input_path_project, 1, wx.EXPAND | wx.RIGHT, d(6))
        proj_row.Add(self.button_browse_proj, 0, wx.ALIGN_CENTER_VERTICAL)
        self.card_proj.body.Add(proj_row, 0, wx.EXPAND)
        self._tooltip_bindings.append((self.lbl_project, 'tip_project'))
        self._tooltip_bindings.append((self.input_path_project, 'tip_project'))
        sb_sizer.Add(self.card_proj, 0, wx.EXPAND | wx.BOTTOM, d(4))

        self.sidebar.SetSizer(sb_sizer)
        left_sizer.Add(self.sidebar, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, d(10))

        # Pinned Action Card at bottom of sidebar (always visible without scrolling!)
        action_card = CardPanel(left_col, pad=10)

        # Prominent Timing Mode selector right above the One-Click Run button
        tm_row = wx.BoxSizer(wx.HORIZONTAL)
        self.lbl_timing_mode = wx.StaticText(action_card, label='')
        self.lbl_timing_mode.SetFont(Theme.font(8.5, bold=True))
        self.lbl_timing_mode.SetForegroundColour(Theme.ACCENT)
        self.lbl_timing_mode.SetBackgroundColour(Theme.SURFACE)
        self.choice_timing_mode = wx.Choice(action_card, choices=['', '', ''])
        self.choice_timing_mode.SetFont(Theme.font(8.3))
        self.choice_timing_mode.SetSelection(0)  # Default: per_vial (legacy independent window)
        self.choice_timing_mode.Bind(wx.EVT_CHOICE, self._on_timing_mode_changed)

        self.lbl_fixed_sec = self._make_label(action_card)
        self.input_fixed_sec = self._make_input(action_card, '5.0', 44)
        self.input_fixed_sec.Bind(wx.EVT_TEXT, self._on_fixed_sec_edited)

        tm_row.Add(self.lbl_timing_mode, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(5))
        tm_row.Add(self.choice_timing_mode, 1, wx.ALIGN_CENTER_VERTICAL)
        tm_row.Add(self.lbl_fixed_sec, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, d(5))
        tm_row.Add(self.input_fixed_sec, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, d(3))
        action_card.body.Add(tm_row, 0, wx.EXPAND | wx.BOTTOM, d(7))
        self._tooltip_bindings.append((self.lbl_timing_mode, 'tip_timing_mode'))
        self._tooltip_bindings.append((self.choice_timing_mode, 'tip_timing_mode'))
        self._tooltip_bindings.append((self.lbl_fixed_sec, 'tip_fixed_sec'))
        self._tooltip_bindings.append((self.input_fixed_sec, 'tip_fixed_sec'))

        self.checkBox_save_test_files = wx.CheckBox(action_card, label='')
        self.checkBox_save_test_files.SetFont(Theme.font(8.2))
        self.checkBox_save_test_files.SetBackgroundColour(Theme.SURFACE)
        self.checkBox_save_test_files.SetValue(False)
        action_card.body.Add(self.checkBox_save_test_files, 0, wx.BOTTOM, d(7))
        self._tooltip_bindings.append((self.checkBox_save_test_files, 'tip_save_on_test'))

        self.button_auto_run = FlatButton(action_card, variant='accent_soft', size=wx.Size(-1, 34))
        self.button_auto_run.Bind(wx.EVT_BUTTON, self.OnButton_AutoDetectAndRun)
        action_card.body.Add(self.button_auto_run, 0, wx.EXPAND | wx.BOTTOM, d(6))
        self._tooltip_bindings.append((self.button_auto_run, 'tip_auto_run'))

        self.button_test_parameters = FlatButton(action_card, variant='primary', size=wx.Size(-1, 36))
        self.button_test_parameters.Bind(wx.EVT_BUTTON, self.OnButton_testParButton)
        action_card.body.Add(self.button_test_parameters, 0, wx.EXPAND | wx.BOTTOM, d(6))

        # View switcher row: Back to ROI / Back to Results
        view_row = wx.BoxSizer(wx.HORIZONTAL)
        self.button_reload_video = FlatButton(action_card, variant='secondary', size=wx.Size(-1, 30))
        self.button_reload_video.Bind(wx.EVT_BUTTON, self.OnButton_LoadVideo)
        self.button_view_results = FlatButton(action_card, variant='accent_soft', size=wx.Size(-1, 30))
        self.button_view_results.Bind(wx.EVT_BUTTON, self.OnButton_ViewResults)
        self.button_view_results.Hide()
        self._tooltip_bindings.append((self.button_view_results, 'tip_view_results'))
        view_row.Add(self.button_reload_video, 1, wx.EXPAND)
        view_row.Add(self.button_view_results, 1, wx.EXPAND | wx.LEFT, d(6))
        action_card.body.Add(view_row, 0, wx.EXPAND)
        self._action_card = action_card
        self._left_col = left_col
        self._sync_timing_mode_ui()

        left_sizer.Add(action_card, 0, wx.EXPAND | wx.ALL, d(10))
        left_col.SetSizer(left_sizer)
        workspace.Add(left_col, 0, wx.EXPAND)

        # ---- Right Main Stage: Speed Summary Bar (Results mode) + Canvas Card + Visual Timeline Card ----
        self._right_col = wx.Panel(self)
        self._right_col.SetBackgroundColour(Theme.BG)
        self._right_sizer = wx.BoxSizer(wx.VERTICAL)

        # Speed Summary & Export Bar (visible in Results mode!)
        self.speed_bar = SpeedSummaryBar(
            self._right_col,
            on_copy=self._on_copy_speeds,
            on_export_imgs=self._on_open_export_images,
            on_export_vids=self._on_open_export_videos,
            on_height_change=self._refit_results_canvas,
        )
        self._tooltip_bindings.append((self.speed_bar.btn_export_imgs, 'tip_export_hd_imgs'))
        self._tooltip_bindings.append((self.speed_bar.btn_export_vids, 'tip_export_track_vids'))
        self.speed_bar.Hide()
        self._right_sizer.Add(self.speed_bar, 0, wx.EXPAND | wx.TOP | wx.RIGHT, d(10))

        # Canvas Card
        self.canvas_card = CardPanel(self._right_col, pad=8)
        self.figure = Figure(dpi=100, facecolor='#FFFFFF')
        self.canvas = FigureCanvas(self.canvas_card, -1, self.figure)
        self.canvas_card.body.Add(self.canvas, 1, wx.EXPAND)
        self._right_sizer.Add(self.canvas_card, 1, wx.EXPAND | wx.TOP | wx.RIGHT | wx.BOTTOM, d(10))

        # Visual Video Timeline & Trimmer Card (stays active in BOTH ROI and Results views!)
        self.timeline_card = CardPanel(self._right_col, pad=10)

        tl_top = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_play = FlatButton(self.timeline_card, variant='primary', size=wx.Size(74, 28))
        self.btn_prev = FlatButton(self.timeline_card, label='◀', variant='secondary', size=wx.Size(32, 28))
        self.btn_next = FlatButton(self.timeline_card, label='▶', variant='secondary', size=wx.Size(32, 28))
        self.btn_play.Bind(wx.EVT_BUTTON, self._on_toggle_play)
        self.btn_prev.Bind(wx.EVT_BUTTON, lambda e: self._step_frame(-1))
        self.btn_next.Bind(wx.EVT_BUTTON, lambda e: self._step_frame(1))

        self.lbl_cur_frame = wx.StaticText(self.timeline_card, label='')
        self.lbl_cur_frame.SetFont(Theme.font(8.5, bold=True))
        self.lbl_cur_frame.SetForegroundColour(Theme.TEXT)
        self.lbl_cur_frame.SetBackgroundColour(Theme.SURFACE)

        self.lbl_clip_range = wx.StaticText(self.timeline_card, label='')
        self.lbl_clip_range.SetFont(Theme.font(8.5, bold=True))
        self.lbl_clip_range.SetForegroundColour(Theme.ACCENT)
        self.lbl_clip_range.SetBackgroundColour(Theme.SURFACE)

        self.btn_set_check = FlatButton(self.timeline_card, variant='secondary', size=wx.Size(96, 28))
        self.btn_reset_trim = FlatButton(self.timeline_card, variant='ghost', size=wx.Size(78, 28))
        self.btn_export_clip = FlatButton(self.timeline_card, variant='secondary', size=wx.Size(106, 28))
        self.btn_set_check.Bind(wx.EVT_BUTTON, self._on_set_check_frame)
        self.btn_reset_trim.Bind(wx.EVT_BUTTON, self._on_reset_trim)
        self.btn_export_clip.Bind(wx.EVT_BUTTON, self._on_export_trimmed_video)

        self._tooltip_bindings.append((self.btn_set_check, 'tip_tl_set_check'))
        self._tooltip_bindings.append((self.btn_export_clip, 'tip_tl_export'))

        tl_top.Add(self.btn_play, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(4))
        tl_top.Add(self.btn_prev, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(3))
        tl_top.Add(self.btn_next, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(12))
        tl_top.Add(self.lbl_cur_frame, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(14))
        tl_top.Add(self.lbl_clip_range, 1, wx.ALIGN_CENTER_VERTICAL)
        tl_top.Add(self.btn_set_check, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(6))
        tl_top.Add(self.btn_reset_trim, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(6))
        tl_top.Add(self.btn_export_clip, 0, wx.ALIGN_CENTER_VERTICAL)
        self.timeline_card.body.Add(tl_top, 0, wx.EXPAND | wx.BOTTOM, d(4))

        self.timeline = VideoTrimTimeline(
            self.timeline_card,
            on_scrub=self._on_timeline_scrub,
            on_range_change=self._on_timeline_range_changed,
        )
        self.timeline_card.body.Add(self.timeline, 0, wx.EXPAND)

        tl_bot = wx.BoxSizer(wx.HORIZONTAL)
        self.lbl_tl_hint = wx.StaticText(self.timeline_card, label='')
        self.lbl_tl_hint.SetFont(Theme.font(8))
        self.lbl_tl_hint.SetForegroundColour(Theme.TEXT_MUTED)
        self.lbl_tl_hint.SetBackgroundColour(Theme.SURFACE)
        self.chk_sync_bg = wx.CheckBox(self.timeline_card, label='')
        self.chk_sync_bg.SetFont(Theme.font(8))
        self.chk_sync_bg.SetBackgroundColour(Theme.SURFACE)
        self.chk_sync_bg.SetValue(True)
        self._tooltip_bindings.append((self.chk_sync_bg, 'tip_tl_sync_bg'))

        tl_bot.Add(self.lbl_tl_hint, 1, wx.ALIGN_CENTER_VERTICAL)
        tl_bot.Add(self.chk_sync_bg, 0, wx.ALIGN_CENTER_VERTICAL)
        self.timeline_card.body.Add(tl_bot, 0, wx.EXPAND | wx.TOP, d(2))

        self._right_sizer.Add(self.timeline_card, 0, wx.EXPAND | wx.RIGHT | wx.BOTTOM, d(10))
        self._right_col.SetSizer(self._right_sizer)
        workspace.Add(self._right_col, 1, wx.EXPAND)

        root.Add(workspace, 1, wx.EXPAND)

        self.status_bar = self.CreateStatusBar(1)
        self.status_bar.SetFont(Theme.font(8.5))
        self.SetSizer(root)

    # ------------------------------------------------------------------
    # Live Bilingual Switching (Chinese <-> English)
    # ------------------------------------------------------------------
    def OnButton_ToggleLang(self, event):
        self.lang = 'en' if self.lang == 'zh' else 'zh'
        save_language(self.lang)
        self.apply_language()

    def apply_language(self):
        self.SetTitle(self._t('app_title', version=version))
        self._update_subtitle()

        self.button_browse_video.SetLabel(self._t('btn_open_video'))
        self.button_load_config.SetLabel(self._t('btn_load_cfg'))
        self.button_store_parameters.SetLabel(self._t('btn_save_cfg'))
        self.button_batch_process.SetLabel(self._t('btn_batch'))
        self.button_lang.SetLabel(self._t('btn_lang'))
        self.button_lang.SetToolTip(self._t('tip_lang'))

        self.card_cal.set_title(self._t('sec_calibration'))
        self.card_roi.set_title(self._t('sec_roi'))
        self.card_spot.set_title(self._t('sec_spot'))
        self.card_ana.set_title(self._t('sec_analysis'))
        self.card_proj.set_title(self._t('sec_project'))

        self.lbl_px_cm.SetLabel(self._t('lbl_px_cm'))
        self.lbl_vial_size.SetLabel(self._t('lbl_vial_size'))
        self.lbl_fps.SetLabel(self._t('lbl_fps'))
        self.input_convert_to_cm_sec.SetLabel(self._t('chk_cm_sec'))
        self.lbl_roi_hint.SetLabel(self._t('roi_hint'))
        self.button_auto_vials.SetLabel(self._t('btn_auto_vials'))
        self.lbl_x.SetLabel(self._t('lbl_x'))
        self.lbl_y.SetLabel(self._t('lbl_y'))
        self.lbl_w.SetLabel(self._t('lbl_w'))
        self.lbl_h.SetLabel(self._t('lbl_h'))
        self.checkBox_fixed_ROI.SetLabel(self._t('chk_fixed_roi'))

        self.lbl_diameter.SetLabel(self._t('lbl_diameter'))
        self.lbl_maxsize.SetLabel(self._t('lbl_maxsize'))
        self.lbl_minmass.SetLabel(self._t('lbl_minmass'))
        self.lbl_threshold.SetLabel(self._t('lbl_threshold'))
        self.lbl_ecc.SetLabel(self._t('lbl_ecc'))

        self.lbl_vials.SetLabel(self._t('lbl_vials'))
        self.lbl_timing_mode.SetLabel(self._t('lbl_timing_short'))
        tm_sel = self.choice_timing_mode.GetSelection()
        if tm_sel not in (0, 1, 2):
            tm_sel = 0
        self.choice_timing_mode.Set([
            self._t('timing_per_vial'),
            self._t('timing_half_to_top'),
            self._t('timing_fixed_sec'),
        ])
        self.choice_timing_mode.SetSelection(tm_sel)
        self.lbl_fixed_sec.SetLabel(self._t('lbl_fixed_sec'))
        self.lbl_window.SetLabel(self._t('lbl_window'))
        self.lbl_bg_frames.SetLabel(self._t('lbl_bg_frames'))
        self.lbl_check_frame.SetLabel(self._t('lbl_check_frame'))
        self.input_checkBox_trim_outliers.SetLabel(self._t('chk_trim_outliers'))

        self.lbl_naming.SetLabel(self._t('lbl_naming'))
        self.lbl_vial_vars.SetLabel(self._t('lbl_vial_vars'))
        self.lbl_project.SetLabel(self._t('lbl_project'))
        self.button_browse_proj.SetLabel(self._t('btn_dir'))

        self.checkBox_save_test_files.SetLabel(self._t('chk_save_on_test').replace('&', '&&'))
        self._sync_timing_mode_ui()
        self.button_test_parameters.SetLabel(self._t('btn_run_test'))
        self.button_reload_video.SetLabel(self._t('btn_back_roi'))
        self.button_view_results.SetLabel(self._t('btn_view_results'))

        self.speed_bar.btn_copy.SetLabel(self._t('btn_copy_speeds'))
        self.speed_bar.btn_export_imgs.SetLabel(self._t('btn_export_hd_imgs'))
        self.speed_bar.btn_export_vids.SetLabel(self._t('btn_export_track_vids'))

        self.btn_play.SetLabel(('⏸ ' + self._t('tl_pause')) if self._playing else ('▶ ' + self._t('tl_play')))
        self.btn_set_check.SetLabel(self._t('tl_set_check'))
        self.btn_reset_trim.SetLabel(self._t('tl_reset'))
        self.btn_export_clip.SetLabel(self._t('tl_export'))
        self.lbl_tl_hint.SetLabelText(
            self._t('tl_hint_results') if self._view_mode == 'results' else self._t('tl_hint')
        )
        self.chk_sync_bg.SetLabel(self._t('tl_sync_bg'))
        self._update_timeline_readout()

        for widget, tip_key in self._tooltip_bindings:
            widget.SetToolTip(self._t(tip_key))

        if self._view_mode == 'welcome':
            self._show_welcome_canvas()
        elif self._view_mode == 'roi' and self.detector is not None and self.axes:
            self.axes[0].set_title(
                self._t('roi_canvas_title', f=self.current_frame, total=self.detector.n_frames),
                fontsize=9.5, color='#334155', pad=6,
            )
            self.canvas.draw_idle()
        elif self._view_mode == 'results' and self.detector is not None and self._has_results:
            self._refresh_speed_bar()
            self._draw_diagnostic_results()

        self.sidebar.FitInside()
        self.Layout()
        self.Refresh()

    def _update_subtitle(self):
        if self.detector is None or not self.video_file:
            self.lbl_subtitle.SetLabelText(self._t('subtitle_no_video'))
        else:
            fps = self._get_fps_value()
            self.lbl_subtitle.SetLabelText(self._t(
                'subtitle_video',
                name=os.path.basename(self.video_file),
                w=self.detector.width,
                h=self.detector.height,
                n=self.detector.n_frames,
                fps=int(round(fps)),
            ))

    def _get_fps_value(self):
        try:
            v = float(self.input_frame_rate.GetValue())
            return v if v > 0 else 25.0
        except Exception:
            return 25.0

    def _get_timing_mode(self):
        sel = self.choice_timing_mode.GetSelection()
        if sel == 1:
            return 'half_to_top'
        if sel == 2:
            return 'fixed_sec'
        return 'per_vial'

    def _get_fixed_duration_sec(self):
        try:
            v = float(self.input_fixed_sec.GetValue())
            return v if v > 0.2 else 5.0
        except Exception:
            return 5.0

    def _update_auto_run_label(self):
        mode = self._get_timing_mode()
        if mode == 'half_to_top':
            lbl = self._t('btn_auto_run_half_to_top')
        elif mode == 'fixed_sec':
            lbl = self._t('btn_auto_run_fixed_sec', sec=self._get_fixed_duration_sec())
        else:
            lbl = self._t('btn_auto_run_per_vial')
        self.button_auto_run.SetLabel(lbl)

    def _sync_timing_mode_ui(self):
        mode = self._get_timing_mode()
        is_per_vial = (mode == 'per_vial')
        is_fixed = (mode == 'fixed_sec')
        self.input_window.Enable(is_per_vial)
        self.lbl_window.SetForegroundColour(Theme.TEXT_SECONDARY if is_per_vial else Theme.TEXT_MUTED)
        self.lbl_fixed_sec.Show(is_fixed)
        self.input_fixed_sec.Show(is_fixed)
        self.input_fixed_sec.Enable(is_fixed)
        self._update_auto_run_label()
        if hasattr(self, '_action_card') and self._action_card is not None:
            self._action_card.Layout()
            if hasattr(self, '_left_col') and self._left_col is not None:
                self._left_col.Layout()

    def _on_timing_mode_changed(self, event):
        self._sync_timing_mode_ui()

    def _on_fixed_sec_edited(self, event):
        if self._get_timing_mode() == 'fixed_sec':
            self._update_auto_run_label()
        event.Skip()

    def _sync_view_buttons(self):
        """Show/hide Back-to-ROI and Back-to-Results buttons cleanly based on cached state."""
        show_results_btn = (self._has_results and self._view_mode == 'roi')
        self.button_view_results.Show(show_results_btn)
        self.button_reload_video.Show(self._view_mode != 'roi' or not show_results_btn)
        self._action_card.Layout()

        self.speed_bar.Show(self._view_mode == 'results' and self._has_results)
        self.lbl_tl_hint.SetLabelText(
            self._t('tl_hint_results') if self._view_mode == 'results' else self._t('tl_hint')
        )
        self._right_col.Layout()

    # ------------------------------------------------------------------
    # Timeline: Live Scrubbing in BOTH ROI Mode AND Results Mode!
    # ------------------------------------------------------------------
    def _update_timeline_readout(self):
        fps = self._get_fps_value()
        if self.detector is None:
            self.lbl_cur_frame.SetLabel(self._t('tl_cur_frame', f=0, t=0.0))
            self.lbl_clip_range.SetLabel(self._t('tl_clip_range', s=0, e=0, n=0, dur=0.0))
            return
        cur_t = self.current_frame / fps
        self.lbl_cur_frame.SetLabel(self._t('tl_cur_frame', f=self.current_frame, t=cur_t))
        if (
            self._view_mode == 'results'
            and self._has_results
            and self.detector.get_active_stop_frame() is not None
        ):
            s_f = int(self.detector.crop_0)
            e_f = self._get_results_end_frame()
            span = max(0, e_f - s_f)
            dur = span / fps
            t_mode = getattr(self.detector, 'timing_mode', 'per_vial')
            tag = self._t('tl_tag_t50') if t_mode == 'half_to_top' else self._t('tl_tag_fixed')
            self.lbl_clip_range.SetLabel(self._t('tl_analyzed_range', tag=tag, s=s_f, e=e_f, n=span, dur=dur))
        else:
            span = max(0, self.crop_n - self.crop_0)
            dur = span / fps
            self.lbl_clip_range.SetLabel(self._t('tl_clip_range', s=self.crop_0, e=self.crop_n, n=span, dur=dur))
        self.timeline_card.Layout()

    def _show_frame_for_current_mode(self, frame_idx):
        """Update either the ROI video preview OR the live Check-Frame subplot in Results view!"""
        if self.detector is None:
            return
        idx = max(0, min(int(frame_idx), self.detector.n_frames - 1))
        self.current_frame = idx

        if self._view_mode == 'results' and self._has_results and self._results_artists:
            # Clamp to the active analyzed window (truncated at stop frame for Mode 2/3)
            tested_start = int(self.detector.crop_0)
            tested_end = self._get_results_end_frame() - 1
            clamped = max(tested_start, min(idx, tested_end))
            self.current_frame = clamped
            if clamped != idx:
                self.timeline.set_current_frame(clamped, notify=False)
            self.detector.update_results_check_frame(self._results_artists, clamped, lang=self.lang)
            self.canvas.draw_idle()
            self._update_timeline_readout()
            return

        if not self._roi_mode or self._preview_im is None:
            self._render_roi_view(reset_roi=False, frame_idx=idx)
            return

        rgb = self.detector.get_preview_frame_rgb(idx)
        if rgb is not None:
            self._preview_im.set_data(rgb)
            self._roi_bg = None
            self.axes[0].set_title(
                self._t('roi_canvas_title', f=idx, total=self.detector.n_frames),
                fontsize=9.5, color='#334155', pad=6,
            )
            self.canvas.draw_idle()
        self._update_timeline_readout()

    def _on_timeline_scrub(self, frame_idx):
        if self._playing:
            self._stop_playback()
        self._show_frame_for_current_mode(frame_idx)

    def _on_timeline_range_changed(self, start_f, end_f):
        self.crop_0 = int(start_f)
        self.crop_n = int(end_f)
        if self.chk_sync_bg.GetValue():
            self.input_blank_0.ChangeValue(str(self.crop_0))
            self.input_blank_n.ChangeValue(str(self.crop_n))
        try:
            cf = int(float(self.input_check_frame.GetValue()))
        except Exception:
            cf = self.crop_0
        if cf < self.crop_0 or cf >= self.crop_n:
            cf = max(self.crop_0, min(self.crop_n - 1, cf))
            self.input_check_frame.ChangeValue(str(cf))
            self.timeline.set_check_frame(cf)
        self._update_timeline_readout()

    def _get_results_end_frame(self):
        """Return exclusive upper frame bound for Results playback (truncated at stop frame for Mode 2/3)."""
        lo = int(self.detector.crop_0)
        full_hi = lo + self.detector.clean_stack.shape[0]
        stop_rel = self.detector.get_active_stop_frame()
        if stop_rel is not None:
            return min(full_hi, lo + int(stop_rel) + 1)
        return full_hi

    def _on_toggle_play(self, event):
        if self.detector is None or self._busy:
            return
        if self._playing:
            self._stop_playback()
        else:
            lo = int(self.detector.crop_0) if self._view_mode == 'results' else self.crop_0
            hi = self._get_results_end_frame() if self._view_mode == 'results' else self.crop_n
            if self.current_frame < lo or self.current_frame >= hi - 1:
                self.current_frame = lo
            self._playing = True
            self.btn_play.SetLabel('⏸ ' + self._t('tl_pause'))
            interval_ms = max(25, int(round(1000.0 / min(25.0, self._get_fps_value()))))
            self._play_timer.Start(interval_ms)

    def _stop_playback(self):
        if self._playing:
            self._playing = False
            self._play_timer.Stop()
            self.btn_play.SetLabel('▶ ' + self._t('tl_play'))

    def _on_play_tick(self, event):
        if not self._playing or self.detector is None:
            self._stop_playback()
            return
        lo = int(self.detector.crop_0) if self._view_mode == 'results' else self.crop_0
        hi = self._get_results_end_frame() if self._view_mode == 'results' else self.crop_n
        nxt = self.current_frame + 1
        if nxt >= hi:
            nxt = lo
        self.timeline.set_current_frame(nxt, notify=False)
        self._show_frame_for_current_mode(nxt)

    def _step_frame(self, delta):
        if self.detector is None or self._busy:
            return
        self._stop_playback()
        if self._view_mode == 'results' and self._has_results:
            lo = int(self.detector.crop_0)
            hi = self._get_results_end_frame() - 1
            nxt = max(lo, min(hi, self.current_frame + delta))
        else:
            nxt = max(0, min(self.detector.n_frames - 1, self.current_frame + delta))
        self.timeline.set_current_frame(nxt, notify=False)
        self._show_frame_for_current_mode(nxt)

    def _on_set_check_frame(self, event):
        if self.detector is None:
            return
        self.input_check_frame.ChangeValue(str(self.current_frame))
        self.timeline.set_check_frame(self.current_frame)
        self.status_bar.SetStatusText(self._t('status_check_set', f=self.current_frame), 0)

    def _on_reset_trim(self, event):
        if self.detector is None:
            return
        self._stop_playback()
        self.timeline.set_range(0, self.detector.n_frames, notify=True)
        self.timeline.set_current_frame(0, notify=True)

    def _on_fps_edited(self, event):
        self.timeline.set_fps(self._get_fps_value())
        self._update_timeline_readout()
        self._update_subtitle()
        event.Skip()

    def _on_check_frame_edited(self, event):
        if self.detector is not None:
            try:
                cf = int(float(self.input_check_frame.GetValue()))
                self.timeline.set_check_frame(cf)
            except Exception:
                pass
        event.Skip()

    def _on_export_trimmed_video(self, event):
        if self.detector is None or not self.video_file or self._busy:
            return
        self._stop_playback()
        if (
            self._view_mode == 'results'
            and self._has_results
            and self.detector.get_active_stop_frame() is not None
        ):
            s_f, e_f = int(self.detector.crop_0), self._get_results_end_frame()
        else:
            s_f, e_f = self.crop_0, self.crop_n
        default_name = '%s_trim_%d_%d.mp4' % (self.name, s_f, e_f)
        with wx.FileDialog(
            self, self._t('dlg_export_mp4'), self.folder or "", default_name,
            "MP4 Video (*.mp4)|*.mp4",
            wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
        ) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            out_path = dlg.GetPath()

        src_path = self.video_file
        fps = self._get_fps_value()
        self._set_busy(True, self._t('status_exporting', cur=0, tot=max(1, e_f - s_f)))

        def _prog(cur, tot):
            wx.CallAfter(self.status_bar.SetStatusText, self._t('status_exporting', cur=cur, tot=tot), 0)

        def _worker():
            try:
                n_written = export_trimmed_video(src_path, out_path, s_f, e_f, fps=fps, progress_cb=_prog)
                wx.CallAfter(self._on_export_done, out_path, n_written, None)
            except Exception as exc:
                wx.CallAfter(self._on_export_done, out_path, 0, exc)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_export_done(self, out_path, n_written, error):
        self._set_busy(False)
        if error is not None:
            wx.MessageBox(str(error), self._t('msg_export_err_title'), wx.OK | wx.ICON_ERROR, self)
            return
        self.status_bar.SetStatusText(self._t('status_exported', path=out_path, n=n_written), 0)
        wx.MessageBox(
            self._t('msg_export_done_body', n=n_written, path=out_path),
            self._t('msg_export_done_title'),
            wx.OK | wx.ICON_INFORMATION,
            self,
        )

    # ------------------------------------------------------------------
    # Speed Bar & Export Dialog Actions
    # ------------------------------------------------------------------
    def _refit_results_canvas(self):
        """Re-apply tight_layout cleanly when SpeedSummaryBar changes height."""
        if self._view_mode == 'results' and self.figure and len(self.axes) == 6:
            try:
                self.figure.tight_layout(pad=1.2, h_pad=0.9)
                self.canvas.draw_idle()
            except Exception:
                pass

    def _refresh_speed_bar(self):
        if self.detector is None or not self._has_results:
            return
        summary = self.detector.get_vial_speeds_summary()
        self.speed_bar.set_speeds(summary, self._t)

    def _on_copy_speeds(self, event):
        if self.detector is None or not self._has_results:
            return
        summary = self.detector.get_vial_speeds_summary()
        unit = summary['unit_zh'] if self.lang == 'zh' else summary['unit_en']
        lines = ['Vial_ID\tSpeed (%s)\tR_value\tFirst_Frame\tLast_Frame' % unit]
        vial_slopes = []
        for it in summary['items']:
            if not it.get('is_all'):
                vial_slopes.append(float(it['slope']))
            lines.append('%s\t%.4f\t%.4f\t%d\t%d' % (
                it['vial_id'], it['slope'], it['r_value'], it['first_frame'], it['last_frame']
            ))
        if vial_slopes:
            mean_v = sum(vial_slopes) / len(vial_slopes)
            if len(vial_slopes) >= 2:
                sd_v = (sum((x - mean_v) ** 2 for x in vial_slopes) / (len(vial_slopes) - 1)) ** 0.5
            else:
                sd_v = 0.0
            lines.append('Mean_of_Vials\t%.4f\t\t\t' % mean_v)
            lines.append('SD_of_Vials\t%.4f\t\t\t' % sd_v)
        if wx.TheClipboard.Open():
            wx.TheClipboard.SetData(wx.TextDataObject('\n'.join(lines)))
            wx.TheClipboard.Close()
            self.status_bar.SetStatusText(self._t('status_speeds_copied'), 0)

    def _on_open_export_images(self, event):
        if self.detector is None or not self._has_results or self._busy:
            return
        self._stop_playback()
        out_dir = self.input_path_project.GetValue().strip() or self.folder or ''
        with ExportImagesDialog(self, self.detector, self.current_frame, default_dir=out_dir, lang=self.lang) as dlg:
            dlg.ShowModal()

    def _on_open_export_videos(self, event):
        if self.detector is None or not self._has_results or self._busy:
            return
        self._stop_playback()
        out_dir = self.input_path_project.GetValue().strip() or self.folder or ''
        with ExportTrackingVideosDialog(self, self.detector, default_dir=out_dir, lang=self.lang) as dlg:
            dlg.ShowModal()

    # ------------------------------------------------------------------
    # Welcome / ROI / Results Rendering
    # ------------------------------------------------------------------
    def _show_welcome_canvas(self):
        self._view_mode = 'welcome'
        self._roi_mode = False
        self._roi_bg = None
        self._preview_im = None
        self._sync_view_buttons()
        self.figure.clear()
        ax = self.figure.add_subplot(111)
        ax.set_facecolor('#FFFFFF')
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        ax.axis('off')
        # Title anchored va='bottom' & body anchored va='top' so they can NEVER overlap at any window size
        ax.text(
            0.5, 0.67,
            self._t('welcome_title'),
            ha='center', va='bottom', fontsize=15.5, fontweight='bold', color='#0F172A',
            transform=ax.transAxes,
        )
        ax.text(
            0.5, 0.59,
            self._t('welcome_body'),
            ha='center', va='top', fontsize=9.8, color='#475569', linespacing=1.7,
            transform=ax.transAxes,
        )
        ax.text(
            0.5, 0.08,
            'FreeClimber v%s  ·  adapted by Zhenyu' % version,
            ha='center', va='bottom', fontsize=8.5, color='#94A3B8',
            transform=ax.transAxes,
        )
        self.figure.subplots_adjust(left=0.04, right=0.96, top=0.96, bottom=0.04)
        self.canvas.draw()

    def _set_busy(self, busy, status_text=None):
        self._busy = busy
        has_video = self.detector is not None
        self.button_browse_video.Enable(not busy)
        self.button_load_config.Enable(not busy)
        self.button_batch_process.Enable(not busy)
        self.button_reload_video.Enable((not busy) and has_video)
        self.button_view_results.Enable((not busy) and self._has_results)
        self.button_auto_vials.Enable((not busy) and has_video)
        self.button_auto_run.Enable((not busy) and has_video)
        self.button_test_parameters.Enable((not busy) and has_video)
        self.button_store_parameters.Enable((not busy) and has_video)
        self.speed_bar.set_busy(busy)

        for ctrl in (self.btn_play, self.btn_prev, self.btn_next,
                     self.btn_set_check, self.btn_reset_trim, self.btn_export_clip):
            ctrl.Enable((not busy) and has_video)

        if status_text is not None:
            self.status_bar.SetStatusText(status_text, 0)
        if busy:
            if not wx.IsBusy():
                wx.BeginBusyCursor()
        else:
            if wx.IsBusy():
                wx.EndBusyCursor()

    def update_variables(self):
        variables = []
        for name, ctrl in self.numeric_controls:
            val = ctrl.GetValue().strip()
            if name == 'threshold' and val.lower() in ('auto', '"auto"', "'auto'"):
                val = '"auto"'
            variables.append('%s=%s' % (name, val))

        variables.append('crop_0=%d' % int(self.crop_0))
        variables.append('crop_n=%d' % int(self.crop_n))

        for name, ctrl in self.string_controls:
            val = ctrl.GetValue().strip()
            if name == 'path_project':
                val = val.replace('\\', '/')
            variables.append('%s=%r' % (name, val))

        variables.append('file_suffix=%r' % self.file_suffix)

        for name, ctrl in self.bool_controls:
            variables.append('%s=%s' % (name, str(bool(ctrl.GetValue()))))

        variables.append('timing_mode=%r' % self._get_timing_mode())
        variables.append('fixed_duration_sec=%s' % self._get_fixed_duration_sec())

        ## Pass exact per-vial boxes when auto-detected and matching current vial count
        try:
            n_v = int(float(self.input_vials.GetValue()))
        except Exception:
            n_v = 0
        if self.vial_boxes_rel and len(self.vial_boxes_rel) == n_v:
            variables.append('vial_boxes=%r' % self.vial_boxes_rel)
        else:
            variables.append('vial_boxes=None')
        return variables

    def open_video_path(self, path):
        if self._busy:
            return
        self._stop_playback()
        self.video_file = path
        self.load_video(force_decode=True)

    def _render_roi_view(self, reset_roi=False, frame_idx=None):
        """Display video frame with blitted ROI rectangle (preserves cached results so user can return anytime!)."""
        if self.detector is None:
            return
        self._view_mode = 'roi'
        self._roi_mode = True
        self._roi_bg = None
        self._results_artists = None
        self.timeline.set_active_stop(None)
        self._sync_view_buttons()

        if frame_idx is not None:
            self.current_frame = max(0, min(int(frame_idx), self.detector.n_frames - 1))

        self.figure.clear()
        self.axes = [self.figure.add_subplot(111)]

        img = self.detector.get_preview_frame_rgb(self.current_frame)
        self._preview_im = self.axes[0].imshow(img)
        self.axes[0].set_title(
            self._t('roi_canvas_title', f=self.current_frame, total=self.detector.n_frames),
            fontsize=9.5, color='#334155', pad=6,
        )
        for sp_item in self.axes[0].spines.values():
            sp_item.set_color('#CBD5E1')
        self.axes[0].tick_params(colors='#64748B', labelsize=8)

        if reset_roi:
            self.x0, self.y0 = 0, 0
            self.x1, self.y1 = self.detector.width, self.detector.height
        else:
            try:
                self.x0 = max(0, int(float(self.input_x.GetValue())))
                self.y0 = max(0, int(float(self.input_y.GetValue())))
                w = max(1, int(float(self.input_w.GetValue())))
                h = max(1, int(float(self.input_h.GetValue())))
                self.x1 = min(self.detector.width, self.x0 + w)
                self.y1 = min(self.detector.height, self.y0 + h)
            except Exception:
                self.x0, self.y0 = 0, 0
                self.x1, self.y1 = self.detector.width, self.detector.height

        self.rect = Rectangle(
            (self.x0, self.y0),
            max(1, self.x1 - self.x0),
            max(1, self.y1 - self.y0),
            fill=False, ec='#EF4444', lw=2.0, zorder=5,
        )
        self.axes[0].add_patch(self.rect)
        self._roi_handles_artist = Line2D(
            [], [], linestyle='None', marker='s', markersize=6.5,
            markerfacecolor='#FFFFFF', markeredgecolor='#EF4444',
            markeredgewidth=1.6, zorder=6,
        )
        self.axes[0].add_line(self._roi_handles_artist)
        self._update_roi_handles_data()
        self._draw_auto_vial_overlays()
        self.figure.tight_layout()
        self.canvas.draw()
        self.update_ROIdisp()
        self._update_timeline_readout()
        self.checkBox_fixed_ROI.Enable(True)

    def _is_sub_roi(self):
        if self.detector is None:
            return False
        rx0, rx1 = min(self.x0, self.x1), max(self.x0, self.x1)
        ry0, ry1 = min(self.y0, self.y1), max(self.y0, self.y1)
        return ((rx1 - rx0) < self.detector.width * 0.96) or ((ry1 - ry0) < self.detector.height * 0.96)

    def _update_roi_handles_data(self):
        if self._roi_handles_artist is None:
            return
        show = (
            self._roi_mode
            and self.detector is not None
            and (not self.checkBox_fixed_ROI.GetValue())
            and self._is_sub_roi()
        )
        if not show:
            self._roi_handles_artist.set_data([], [])
            self._roi_handles_artist.set_visible(False)
            return
        rx0, rx1 = min(self.x0, self.x1), max(self.x0, self.x1)
        ry0, ry1 = min(self.y0, self.y1), max(self.y0, self.y1)
        xm = 0.5 * (rx0 + rx1)
        ym = 0.5 * (ry0 + ry1)
        self._roi_handles_artist.set_data(
            [rx0, xm, rx1, rx1, rx1, xm, rx0, rx0],
            [ry0, ry0, ry0, ym, ry1, ry1, ry1, ym],
        )
        self._roi_handles_artist.set_visible(True)

    def _on_fixed_roi_toggled(self, event):
        if self._roi_mode and self.canvas is not None:
            self._update_roi_handles_data()
            self._roi_bg = None
            self.canvas.draw_idle()
        event.Skip()

    def _clear_auto_vial_boxes(self, redraw=False):
        self.auto_vial_boxes_abs = None
        self.vial_boxes_rel = None
        for art in self._auto_vial_artists:
            try:
                art.remove()
            except Exception:
                pass
        self._auto_vial_artists = []
        if redraw and self._roi_mode and self.canvas:
            self._draw_auto_vial_overlays()
            self._roi_bg = None
            self.canvas.draw_idle()

    def _draw_auto_vial_overlays(self):
        for art in self._auto_vial_artists:
            try:
                art.remove()
            except Exception:
                pass
        self._auto_vial_artists = []
        if not self._roi_mode or not self.axes:
            return
        ax = self.axes[0]
        rx0, rx1 = min(self.x0, self.x1), max(self.x0, self.x1)
        ry0, ry1 = min(self.y0, self.y1), max(self.y0, self.y1)
        h = max(1, ry1 - ry0)
        if self.auto_vial_boxes_abs:
            for idx, box in enumerate(self.auto_vial_boxes_abs, start=1):
                xl_t, xr_t, xl_b, xr_b = unpack_vial_box(box)
                verts = [(xl_t, ry0), (xr_t, ry0), (xr_b, ry1), (xl_b, ry1)]
                patch = Polygon(
                    verts, closed=True,
                    fill=False, ec='#10B981', lw=1.6, ls='--', zorder=4,
                )
                ax.add_patch(patch)
                txt = ax.text(
                    (xl_t + xr_t) / 2.0, ry0 + 12,
                    'V%d' % idx,
                    ha='center', va='top', fontsize=8.0, fontweight='bold',
                    color='#FFFFFF', zorder=4,
                    bbox=dict(boxstyle='round,pad=0.18', fc='#10B981', ec='none', alpha=0.88),
                )
                self._auto_vial_artists.extend([patch, txt])
        elif self._is_sub_roi():
            # Show subtle equal-width vial dividers when manually boxed with vials > 1
            try:
                n_v = int(float(self.input_vials.GetValue()))
            except Exception:
                n_v = 1
            if 1 < n_v <= 24 and (rx1 - rx0) >= n_v * 12:
                step = (rx1 - rx0) / float(n_v)
                for i in range(1, n_v):
                    xv = rx0 + i * step
                    ln = Line2D(
                        [xv, xv], [ry0, ry1],
                        color='#38BDF8', lw=1.2, ls=':', alpha=0.85, zorder=4,
                    )
                    ax.add_line(ln)
                    self._auto_vial_artists.append(ln)

    def _on_vials_manual_edit(self, event):
        if self.vial_boxes_rel is not None:
            try:
                n_v = int(float(self.input_vials.GetValue()))
                if n_v != len(self.vial_boxes_rel):
                    self._clear_auto_vial_boxes(redraw=True)
            except Exception:
                self._clear_auto_vial_boxes(redraw=True)
        elif self._roi_mode and self.canvas is not None:
            self._draw_auto_vial_overlays()
            self._roi_bg = None
            self.canvas.draw_idle()
        event.Skip()

    def _get_vial_width_cm(self):
        try:
            vw = float(self.input_vial_w_cm.GetValue())
            if vw <= 0:
                vw = 2.5
        except Exception:
            vw = 2.5
        return vw

    def _run_auto_detect(self, then_run_test=False):
        if self._busy or self.detector is None:
            return
        self._stop_playback()
        vw = self._get_vial_width_cm()
        c0, cn = int(self.crop_0), int(self.crop_n)
        self._set_busy(True, self._t('status_auto_detecting', w=vw))

        def _worker():
            try:
                res = self.detector.auto_detect_vials(
                    vial_width_cm=vw,
                    crop_0=c0,
                    crop_n=cn,
                )
                wx.CallAfter(self._on_auto_detect_done, res, then_run_test, None)
            except Exception as exc:
                wx.CallAfter(self._on_auto_detect_done, None, then_run_test, exc)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_auto_detect_done(self, res, then_run_test, error):
        self._set_busy(False)
        if error is not None or res is None:
            wx.MessageBox(
                self._t('msg_auto_fail_body', err=error),
                self._t('msg_auto_fail_title'),
                wx.OK | wx.ICON_WARNING,
                self,
            )
            return

        # Populate ROI, Vial count, auto-calibrated px/cm, and cm/s unit automatically!
        self.x0, self.y0 = res['x'], res['y']
        self.x1, self.y1 = res['x'] + res['w'], res['y'] + res['h']
        self.auto_vial_boxes_abs = res['vial_boxes_abs']
        self.vial_boxes_rel = res['vial_boxes_rel']

        self.input_x.ChangeValue(str(res['x']))
        self.input_y.ChangeValue(str(res['y']))
        self.input_w.ChangeValue(str(res['w']))
        self.input_h.ChangeValue(str(res['h']))
        self.input_vials.ChangeValue(str(res['vials']))
        self.input_pixel_to_cm.ChangeValue(str(res['pixel_to_cm']))
        self.input_convert_to_cm_sec.SetValue(True)

        # Jump video preview to the detected steady experiment start frame so the settled rack aligns 1:1 with boxes!
        exp_start = int(res.get('experiment_start_frame', self.crop_0))
        exp_end = int(res.get('experiment_end_frame', self.crop_n))
        exp_start = max(0, min(exp_start, self.detector.n_frames - 1))
        exp_end = max(exp_start + 2, min(exp_end, self.detector.n_frames))

        if res.get('has_pre_tap') or res.get('has_post_disturb'):
            self.crop_0 = exp_start
            self.crop_n = exp_end
            self.timeline.set_range(self.crop_0, self.crop_n, notify=False)
            self.input_blank_0.ChangeValue(str(self.crop_0))
            self.input_blank_n.ChangeValue(str(self.crop_n))
            fps = self._get_fps_value()
            new_check = min(self.crop_n - 1, self.crop_0 + max(1, int(round(fps * 2.0))))
            self.input_check_frame.ChangeValue(str(new_check))
            self.timeline.set_check_frame(new_check)

        self.current_frame = exp_start
        self.timeline.set_current_frame(exp_start, notify=False)

        # Render green per-vial boxes immediately on the settled experiment-start frame
        self._render_roi_view(reset_roi=False, frame_idx=exp_start)
        self.status_bar.SetStatusText(
            self._t(
                'status_auto_detected',
                n=res['vials'],
                w_px=res['median_vial_w_px'],
                px_cm=res['pixel_to_cm'],
                f=exp_start,
            ),
            0,
        )

        if then_run_test:
            wx.CallAfter(self.OnButton_testParButton, None)

    def OnButton_AutoDetectVials(self, event):
        self._run_auto_detect(then_run_test=False)

    def OnButton_AutoDetectAndRun(self, event):
        self._run_auto_detect(then_run_test=True)

    def _on_canvas_draw(self, event):
        if self._roi_mode and self.rect is not None and self.axes:
            if self.rect.get_animated():
                self._roi_bg = self.canvas.copy_from_bbox(self.axes[0].bbox)
                self.axes[0].draw_artist(self.rect)
                if self._roi_handles_artist is not None and self._roi_handles_artist.get_visible():
                    self.axes[0].draw_artist(self._roi_handles_artist)
                self.canvas.blit(self.axes[0].bbox)

    def load_video(self, force_decode=False):
        if not self.check_specified_video():
            return
        self._stop_playback()

        if (not force_decode) and self.detector is not None and self.loaded_video_file == self.video_file:
            self._render_roi_view(reset_roi=False)
            self.status_bar.SetStatusText(self._t('status_roi_back'), 0)
            return

        # New video clears previous video's cached results & auto-vial boxes
        self._has_results = False
        self._results_artists = None
        self._clear_auto_vial_boxes(redraw=False)
        self.update_names()
        vars_snapshot = self.update_variables()
        target_video = self.video_file
        self._set_busy(True, self._t('status_loading', name=os.path.basename(target_video)))

        def _worker():
            t0 = time.perf_counter()
            try:
                det = detector(target_video, gui=True, variables=vars_snapshot, debug=self.args.debug)
                dt = time.perf_counter() - t0
                wx.CallAfter(self._on_video_loaded, det, target_video, dt, None)
            except Exception as exc:
                wx.CallAfter(self._on_video_loaded, None, target_video, 0.0, exc)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_video_loaded(self, det, target_video, elapsed, error):
        if error is not None or det is None:
            self._set_busy(False, self._t('msg_load_err_title'))
            wx.MessageBox(
                self._t('msg_load_err_body', path=target_video, err=error),
                self._t('msg_load_err_title'),
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return

        self.detector = det
        self.loaded_video_file = target_video

        if getattr(det, 'frame_rate_detected', None):
            self.input_frame_rate.ChangeValue(str(int(det.frame_rate_detected)))
        fps = self._get_fps_value()

        self.crop_0 = 0
        self.crop_n = det.n_frames
        self.current_frame = 0
        self.timeline.set_video_info(det.n_frames, fps=fps)

        self.input_blank_0.ChangeValue('0')
        self.input_blank_n.ChangeValue(str(det.n_frames))
        self.input_ecc_low.ChangeValue('0')
        self.input_ecc_high.ChangeValue('1')
        self.input_path_project.ChangeValue(self.folder)
        self.input_naming_convention.ChangeValue(self.name)
        self.input_vial_id_vars.ChangeValue(str(len(self.name.split('_'))))

        default_check = min(int(fps * 2), max(0, det.n_frames - 1))
        self.input_check_frame.ChangeValue(str(default_check))
        self.timeline.set_check_frame(default_check)

        if det.n_frames < fps * 2:
            self.input_window.ChangeValue(str(max(2, int(det.n_frames * 0.35))))
        else:
            self.input_window.ChangeValue(str(int(fps * 2)))

        self._update_subtitle()
        self._render_roi_view(reset_roi=True, frame_idx=0)
        self._set_busy(False, self._t(
            'status_loaded',
            name=os.path.basename(target_video),
            n=det.n_frames, w=det.width, h=det.height, dt=elapsed,
        ))

    def update_names(self):
        self.folder, basename = os.path.split(self.video_file)
        self.name, ext = os.path.splitext(basename)
        self.file_suffix = ext.lstrip('.')
        self.name_noext = os.path.join(self.folder, self.name)
        if not self.input_path_project.GetValue().strip():
            self.input_path_project.ChangeValue(self.folder)

    def check_specified_video(self):
        if self.video_file and os.path.isfile(self.video_file):
            self.update_names()
            return True
        return False

    # ------------------------------------------------------------------
    # Blitted Interactive 8-Handle ROI Selection (Resize / Move / Draw)
    # ------------------------------------------------------------------
    def _hit_test_roi(self, event):
        """Determine interaction mode ('nw','ne','sw','se','n','s','w','e','move','new') at mouse event."""
        if (not self._roi_mode) or self.detector is None or not self.axes:
            return 'new'
        if event.xdata is None or event.ydata is None:
            return 'new'
        if self.checkBox_fixed_ROI.GetValue():
            return 'move'
        if not self._is_sub_roi():
            return 'new'

        ax = self.axes[0]
        rx0, rx1 = min(self.x0, self.x1), max(self.x0, self.x1)
        ry0, ry1 = min(self.y0, self.y1), max(self.y0, self.y1)
        # Convert ROI corners to display pixels (note: imshow has inverted y-axis, so p0[1] > p1[1])
        p_tl = ax.transData.transform((rx0, ry0))
        p_br = ax.transData.transform((rx1, ry1))
        lx, rx_d = min(p_tl[0], p_br[0]), max(p_tl[0], p_br[0])
        by_d, ty_d = min(p_tl[1], p_br[1]), max(p_tl[1], p_br[1])  # ty_d = top edge (ry0), by_d = bottom edge (ry1)
        mx, my = float(event.x), float(event.y)
        hit = 10.0

        # Corners first
        if abs(mx - lx) <= hit and abs(my - ty_d) <= hit:
            return 'nw'
        if abs(mx - rx_d) <= hit and abs(my - ty_d) <= hit:
            return 'ne'
        if abs(mx - lx) <= hit and abs(my - by_d) <= hit:
            return 'sw'
        if abs(mx - rx_d) <= hit and abs(my - by_d) <= hit:
            return 'se'
        # Edges
        if (lx - hit) <= mx <= (rx_d + hit) and abs(my - ty_d) <= hit:
            return 'n'
        if (lx - hit) <= mx <= (rx_d + hit) and abs(my - by_d) <= hit:
            return 's'
        if (by_d - hit) <= my <= (ty_d + hit) and abs(mx - lx) <= hit:
            return 'w'
        if (by_d - hit) <= my <= (ty_d + hit) and abs(mx - rx_d) <= hit:
            return 'e'
        # Inside sub-ROI -> smooth move
        if lx < mx < rx_d and by_d < my < ty_d:
            return 'move'
        return 'new'

    def _set_roi_cursor_for_mode(self, mode):
        cmap = {
            'nw': wx.CURSOR_SIZENWSE,
            'se': wx.CURSOR_SIZENWSE,
            'ne': wx.CURSOR_SIZENESW,
            'sw': wx.CURSOR_SIZENESW,
            'w': wx.CURSOR_SIZEWE,
            'e': wx.CURSOR_SIZEWE,
            'n': wx.CURSOR_SIZENS,
            's': wx.CURSOR_SIZENS,
            'move': wx.CURSOR_SIZING,
            'new': wx.CURSOR_CROSS,
        }
        self.canvas.SetCursor(wx.Cursor(cmap.get(mode, wx.CURSOR_CROSS)))

    def ChangeCursor(self, event):
        if self._roi_mode:
            self.canvas.SetCursor(wx.Cursor(wx.CURSOR_CROSS))
        else:
            self.canvas.SetCursor(wx.NullCursor)

    def _blit_rect(self):
        if self._roi_bg is None or self.rect is None:
            self.canvas.draw()
            return
        self.canvas.restore_region(self._roi_bg)
        self.axes[0].draw_artist(self.rect)
        if self._roi_handles_artist is not None and self._roi_handles_artist.get_visible():
            self.axes[0].draw_artist(self._roi_handles_artist)
        self.canvas.blit(self.axes[0].bbox)

    def _on_roi_text_commit(self, event):
        self._sync_rect_from_inputs()
        event.Skip()

    def _on_roi_text_focus_lost(self, event):
        self._sync_rect_from_inputs()
        event.Skip()

    def _sync_rect_from_inputs(self):
        if not self._roi_mode or self.rect is None or self.detector is None:
            return
        try:
            x0 = max(0, min(self.detector.width - 1, int(float(self.input_x.GetValue()))))
            y0 = max(0, min(self.detector.height - 1, int(float(self.input_y.GetValue()))))
            w = max(1, min(self.detector.width - x0, int(float(self.input_w.GetValue()))))
            h = max(1, min(self.detector.height - y0, int(float(self.input_h.GetValue()))))
            self.x0, self.y0, self.x1, self.y1 = x0, y0, x0 + w, y0 + h
            self.rect.set_xy((self.x0, self.y0))
            self.rect.set_width(w)
            self.rect.set_height(h)
            self._update_roi_handles_data()
            self._draw_auto_vial_overlays()
            self._roi_bg = None
            self.canvas.draw_idle()
        except Exception:
            pass

    def draw_rectangle(self, event):
        if (not self._roi_mode) or self._busy or event.inaxes is None:
            return
        if event.xdata is None or event.ydata is None or getattr(event, 'button', 1) != 1:
            return
        self._stop_playback()

        mode = self._hit_test_roi(event)
        self.pressed = True
        self._drag_mode = mode
        self._drag_started = False
        self._drag_press_disp = (float(event.x), float(event.y))
        self._drag_press_data = (float(event.xdata), float(event.ydata))
        rx0, rx1 = min(self.x0, self.x1), max(self.x0, self.x1)
        ry0, ry1 = min(self.y0, self.y1), max(self.y0, self.y1)
        self._drag_orig_rect = (rx0, ry0, rx1, ry1)
        self._drag_orig_vials = list(self.auto_vial_boxes_abs) if self.auto_vial_boxes_abs else None
        self._set_roi_cursor_for_mode(mode)

    def _begin_roi_blit(self):
        """Enter fast blitting mode once actual mouse drag begins (protects against stray single clicks)."""
        self._drag_started = True
        self.status_bar.SetStatusText(self._t('status_roi_drag'), 0)
        # Hide green/guide overlays during drag so blit background stays spotless
        for art in self._auto_vial_artists:
            try:
                art.set_visible(False)
            except Exception:
                pass
        self.rect.set_animated(True)
        if self._roi_handles_artist is not None:
            self._roi_handles_artist.set_animated(True)
        self.canvas.draw()
        self._roi_bg = self.canvas.copy_from_bbox(self.axes[0].bbox)

    def on_motion(self, event):
        if (not self._roi_mode) or self._busy or self.detector is None:
            return
        if not self.pressed:
            if event.inaxes is not None and event.xdata is not None and event.ydata is not None:
                self._set_roi_cursor_for_mode(self._hit_test_roi(event))
            return
        if event.xdata is None or event.ydata is None:
            return

        # Require >= 3 display pixels of movement before mutating ROI (prevents stray clicks wiping/jumping box)
        if not self._drag_started:
            dx_d = float(event.x) - self._drag_press_disp[0]
            dy_d = float(event.y) - self._drag_press_disp[1]
            if (dx_d * dx_d + dy_d * dy_d) < 9.0:
                return
            self._begin_roi_blit()

        try:
            W, H = self.detector.width, self.detector.height
            ox0, oy0, ox1, oy1 = self._drag_orig_rect
            px, py = self._drag_press_data
            cx, cy = float(event.xdata), float(event.ydata)
            mode = self._drag_mode

            if mode == 'new':
                nx0 = max(0, min(W, int(round(px))))
                ny0 = max(0, min(H, int(round(py))))
                nx1 = max(0, min(W, int(round(cx))))
                ny1 = max(0, min(H, int(round(cy))))
                rx0, rx1 = min(nx0, nx1), max(nx0, nx1)
                ry0, ry1 = min(ny0, ny1), max(ny0, ny1)
            elif mode == 'move':
                bw = ox1 - ox0
                bh = oy1 - oy0
                dx = int(round(cx - px))
                dy = int(round(cy - py))
                rx0 = max(0, min(W - bw, ox0 + dx))
                ry0 = max(0, min(H - bh, oy0 + dy))
                rx1 = rx0 + bw
                ry1 = ry0 + bh
            else:
                rx0, ry0, rx1, ry1 = ox0, oy0, ox1, oy1
                min_sz = 12
                if 'w' in mode:
                    rx0 = max(0, min(rx1 - min_sz, int(round(cx))))
                if 'e' in mode:
                    rx1 = min(W, max(rx0 + min_sz, int(round(cx))))
                if 'n' in mode:
                    ry0 = max(0, min(ry1 - min_sz, int(round(cy))))
                if 's' in mode:
                    ry1 = min(H, max(ry0 + min_sz, int(round(cy))))

            self.x0, self.y0, self.x1, self.y1 = rx0, ry0, rx1, ry1
            self.rect.set_xy((rx0, ry0))
            self.rect.set_width(max(1, rx1 - rx0))
            self.rect.set_height(max(1, ry1 - ry0))
            self._update_roi_handles_data()
            self._blit_rect()
            self.update_ROIdisp()
        except Exception:
            pass

    def on_release(self, event):
        if not self.pressed:
            return
        self.pressed = False
        was_started = self._drag_started
        mode = self._drag_mode
        orig_rect = self._drag_orig_rect
        orig_vials = self._drag_orig_vials
        self._drag_started = False
        self._drag_mode = None

        if (not self._roi_mode) or (not was_started):
            return

        rx0 = max(0, min(self.x0, self.x1))
        ry0 = max(0, min(self.y0, self.y1))
        rx1 = min(self.detector.width, max(self.x0, self.x1))
        ry1 = min(self.detector.height, max(self.y0, self.y1))

        # Reject tiny accidental new boxes (< 8x8 px) by restoring previous ROI
        if mode == 'new' and ((rx1 - rx0) < 8 or (ry1 - ry0) < 8) and orig_rect is not None:
            rx0, ry0, rx1, ry1 = orig_rect

        self.x0, self.y0, self.x1, self.y1 = rx0, ry0, rx1, ry1
        self.rect.set_xy((rx0, ry0))
        self.rect.set_width(max(1, rx1 - rx0))
        self.rect.set_height(max(1, ry1 - ry0))
        self.rect.set_animated(False)
        if self._roi_handles_artist is not None:
            self._roi_handles_artist.set_animated(False)
        self._roi_bg = None

        # Keep auto-detected green vial boxes (including slanted trapezoids) synced on vertical resize (n/s) or move;
        # clear them when user resizes horizontally or draws a fresh manual box.
        if orig_vials:
            W = self.detector.width
            if mode in ('n', 's') and orig_rect is not None:
                oy0, oy1 = orig_rect[1], orig_rect[3]
                oh = float(max(1, oy1 - oy0))
                t_top = (ry0 - oy0) / oh
                t_bot = (ry1 - oy0) / oh
                resliced = []
                for box in orig_vials:
                    xl_t, xr_t, xl_b, xr_b = unpack_vial_box(box)
                    n_xlt = max(0, min(W - 1, int(round(xl_t + t_top * (xl_b - xl_t)))))
                    n_xrt = max(n_xlt + 1, min(W, int(round(xr_t + t_top * (xr_b - xr_t)))))
                    n_xlb = max(0, min(W - 1, int(round(xl_t + t_bot * (xl_b - xl_t)))))
                    n_xrb = max(n_xlb + 1, min(W, int(round(xr_t + t_bot * (xr_b - xr_t)))))
                    resliced.append((n_xlt, n_xrt, n_xlb, n_xrb))
                self.auto_vial_boxes_abs = resliced
                self.vial_boxes_rel = [
                    [int(a - rx0), int(b - rx0), int(c - rx0), int(d - rx0)]
                    for a, b, c, d in resliced
                ]
            elif mode == 'move' and orig_rect is not None:
                dx = rx0 - orig_rect[0]
                shifted = []
                for box in orig_vials:
                    xl_t, xr_t, xl_b, xr_b = unpack_vial_box(box)
                    shifted.append((
                        max(0, min(W - 1, int(round(xl_t + dx)))),
                        max(1, min(W, int(round(xr_t + dx)))),
                        max(0, min(W - 1, int(round(xl_b + dx)))),
                        max(1, min(W, int(round(xr_b + dx)))),
                    ))
                self.auto_vial_boxes_abs = shifted
                self.vial_boxes_rel = [
                    [int(a - rx0), int(b - rx0), int(c - rx0), int(d - rx0)]
                    for a, b, c, d in shifted
                ]
            else:
                self.auto_vial_boxes_abs = None
                self.vial_boxes_rel = None

        self._update_roi_handles_data()
        self._draw_auto_vial_overlays()
        self.canvas.draw()
        self.update_ROIdisp()

        self.status_bar.SetStatusText(
            self._t('status_roi_set', x=rx0, y=ry0, w=rx1 - rx0, h=ry1 - ry0),
            0,
        )

    def update_ROIdisp(self):
        rx0, rx1 = min(self.x0, self.x1), max(self.x0, self.x1)
        ry0, ry1 = min(self.y0, self.y1), max(self.y0, self.y1)
        self.input_x.ChangeValue(str(rx0))
        self.input_y.ChangeValue(str(ry0))
        self.input_w.ChangeValue(str(rx1 - rx0))
        self.input_h.ChangeValue(str(ry1 - ry0))

    # ------------------------------------------------------------------
    # Async Parameter Testing & Instant Cached Results Switching
    # ------------------------------------------------------------------
    def _translate_progress(self, raw_msg):
        m = raw_msg.lower()
        if 'loading' in m:
            return self._t('prog_load')
        if 'step 1' in m:
            return self._t('prog_step1')
        if 'step 2' in m:
            return self._t('prog_step2')
        if 'step 3' in m and 'saving' in m:
            return self._t('prog_step3_save')
        if 'step 3' in m:
            return self._t('prog_step3')
        if 'step 4' in m:
            return self._t('prog_step4')
        return raw_msg

    def OnButton_testParButton(self, event):
        if self._busy or self.detector is None:
            return
        self._stop_playback()

        variables = self.update_variables() + ['debug=' + str(self.args.debug)]
        save_outputs = self.checkBox_save_test_files.GetValue()
        self.checkBox_fixed_ROI.Enable(False)
        self._roi_mode = False
        self._set_busy(True, self._t('status_testing'))

        def _progress(msg):
            wx.CallAfter(self.status_bar.SetStatusText, self._translate_progress(msg), 0)

        def _worker():
            t0 = time.perf_counter()
            try:
                self.detector.run_parameter_testing_compute(
                    variables,
                    save_outputs=save_outputs,
                    progress_cb=_progress,
                )
                dt = time.perf_counter() - t0
                wx.CallAfter(self._on_test_complete, dt, None)
            except Exception as exc:
                wx.CallAfter(self._on_test_complete, 0.0, exc)

        threading.Thread(target=_worker, daemon=True).start()

    def _draw_diagnostic_results(self, use_frame=None):
        self._view_mode = 'results'
        self._roi_mode = False
        self._preview_im = None
        self._sync_view_buttons()

        target_frame = use_frame if use_frame is not None else int(self.detector.check_frame)
        res_end_excl = self._get_results_end_frame()
        if self.detector.get_active_stop_frame() is not None:
            self.timeline.set_active_stop(res_end_excl)
        else:
            self.timeline.set_active_stop(None)
        res_hi = res_end_excl - 1
        self.current_frame = max(int(self.detector.crop_0), min(target_frame, res_hi))
        self.timeline.set_current_frame(self.current_frame, notify=False)
        self._update_timeline_readout()

        self.figure.clear()
        self.axes = [
            self.figure.add_subplot(231),
            self.figure.add_subplot(232),
            self.figure.add_subplot(233),
            self.figure.add_subplot(234),
            self.figure.add_subplot(235),
            self.figure.add_subplot(236),
        ]
        self._results_artists = self.detector.render_parameter_testing_plots(
            self.axes, lang=self.lang, check_frame_override=self.current_frame
        )
        self.figure.tight_layout(pad=1.2, h_pad=0.9)
        self.canvas.draw()

    def _on_test_complete(self, elapsed, error):
        if error is not None:
            self._set_busy(False, self._t('status_test_fail'))
            wx.MessageBox(
                self._t('msg_test_err_body', err=error),
                self._t('msg_test_err_title'),
                wx.OK | wx.ICON_WARNING,
                self,
            )
            return

        try:
            self._has_results = True
            self._refresh_speed_bar()
            self._draw_diagnostic_results(use_frame=int(self.detector.check_frame))
        finally:
            self._set_busy(False)

        self.status_bar.SetStatusText(self._t('status_test_done', dt=elapsed), 0)

    def OnButton_ViewResults(self, event):
        """Return immediately to cached detection results without re-running detection!"""
        if self._busy or not self._has_results or self.detector is None:
            return
        self._stop_playback()
        self._refresh_speed_bar()
        self._draw_diagnostic_results(use_frame=self.current_frame)

    # ------------------------------------------------------------------
    # Config Save / Load / Browse / Batch
    # ------------------------------------------------------------------
    def OnButton_strParButton(self, event):
        if self.detector is None:
            return
        saved = self.save_parameter()
        if saved:
            self.status_bar.SetStatusText(self._t('status_cfg_saved', path=saved), 0)
            wx.MessageBox(
                self._t('msg_saved_body', path=saved),
                self._t('msg_saved_title'),
                wx.OK | wx.ICON_INFORMATION,
                self,
            )

    def set_config_file(self):
        proj_dir = self.input_path_project.GetValue().strip()
        if proj_dir and os.path.isdir(proj_dir):
            self.path_parameters = os.path.join(proj_dir, self.name + '.cfg')
        else:
            self.path_parameters = self.name_noext + '.cfg'
        return self.path_parameters

    def save_parameter(self):
        variables = self.update_variables()
        self.path_parameters = self.set_config_file()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(self.path_parameters, 'w', encoding='utf-8') as f:
            print('## FreeClimber ##', file=f)
            print('## Generated from file: ' + (self.video_file or ''), file=f)
            print('##     @ ' + now_str, file=f)
            print('##', file=f)
            print('## Analysis parameters:', file=f)
            for item in variables:
                print(item, file=f)
        self.last_saved_cfg = self.path_parameters
        return self.path_parameters

    def apply_config_file(self, cfg_path):
        try:
            with open(cfg_path, 'r', encoding='utf-8') as f:
                lines = f.readlines()
        except Exception as exc:
            wx.MessageBox(str(exc), self._t('btn_load_cfg'), wx.OK | wx.ICON_ERROR, self)
            return

        vals = {}
        for line in lines:
            parsed = parse_config_line(line)
            if parsed is not None:
                vals[parsed[0]] = parsed[1]

        for name, ctrl in self.numeric_controls:
            if name in vals:
                v = vals[name]
                ctrl.ChangeValue('"auto"' if (name == 'threshold' and str(v).lower() == 'auto') else str(v))
        for name, ctrl in self.string_controls:
            if name in vals:
                ctrl.ChangeValue(str(vals[name]))
        for name, ctrl in self.bool_controls:
            if name in vals:
                ctrl.SetValue(bool(vals[name]))

        if 'timing_mode' in vals:
            tm_v = str(vals['timing_mode']).strip().lower()
            if tm_v in ('half_to_top', 't50', 'first_to_top', 'half'):
                self.choice_timing_mode.SetSelection(1)
            elif tm_v in ('fixed_sec', 'fixed', 'fixed_time'):
                self.choice_timing_mode.SetSelection(2)
            else:
                self.choice_timing_mode.SetSelection(0)
        if 'fixed_duration_sec' in vals:
            self.input_fixed_sec.ChangeValue(str(vals['fixed_duration_sec']))
        self._sync_timing_mode_ui()

        self.timeline.set_fps(self._get_fps_value())
        if 'crop_0' in vals or 'crop_n' in vals:
            c0 = int(float(vals.get('crop_0', self.crop_0)))
            cn = int(float(vals.get('crop_n', self.crop_n)))
            self.crop_0, self.crop_n = c0, cn
            if self.detector is not None:
                self.timeline.set_range(c0, cn, notify=False)
                self._update_timeline_readout()
        elif self.detector is not None:
            self._update_timeline_readout()

        if 'check_frame' in vals and self.detector is not None:
            self.timeline.set_check_frame(int(float(vals['check_frame'])))

        vb = vals.get('vial_boxes')
        if isinstance(vb, (list, tuple)) and len(vb) > 0:
            self.vial_boxes_rel = [list(unpack_vial_box(b)) for b in vb]
            try:
                rx = int(float(self.input_x.GetValue()))
                self.auto_vial_boxes_abs = [
                    (rx + b[0], rx + b[1], rx + b[2], rx + b[3])
                    for b in self.vial_boxes_rel
                ]
            except Exception:
                self.auto_vial_boxes_abs = None
        else:
            self._clear_auto_vial_boxes(redraw=False)

        self.last_saved_cfg = cfg_path
        if self._roi_mode and self.detector is not None:
            self._render_roi_view(reset_roi=False)
        self._update_subtitle()
        self.status_bar.SetStatusText(self._t('status_cfg_loaded', path=cfg_path), 0)

    def OnButton_LoadConfig(self, event):
        with wx.FileDialog(
            self, self._t('dlg_open_cfg'), self.folder or "", "",
            "Config files (*.cfg)|*.cfg|All files (*.*)|*.*",
            wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        ) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                self.apply_config_file(dlg.GetPath())

    def OnButton_BatchProcess(self, event):
        self._stop_playback()
        default_cfg = self.last_saved_cfg
        if not default_cfg and self.folder and self.name:
            candidate = os.path.join(self.folder, self.name + '.cfg')
            if os.path.isfile(candidate):
                default_cfg = candidate
        def _fval(ctrl, fb):
            try:
                return float(ctrl.GetValue())
            except Exception:
                return fb
        spot_params = {
            'diameter': int(round(_fval(self.input_diameter, 7))),
            'maxsize': int(round(_fval(self.input_maxsize, 11))),
            'minmass': _fval(self.input_minmass, 100),
            'threshold': self.input_threshold.GetValue().strip() or '"auto"',
            'ecc_low': _fval(self.input_ecc_low, 0.0),
            'ecc_high': _fval(self.input_ecc_high, 1.0),
            'trim_outliers': bool(self.input_checkBox_trim_outliers.GetValue()),
            'outlier_TB': _fval(self.input_outlier_TB, 1.0),
            'outlier_LR': _fval(self.input_outlier_LR, 3.0),
        }
        with BatchProcessDialog(
            self,
            default_dir=self.folder or self.input_path_project.GetValue().strip(),
            default_cfg=default_cfg,
            vial_width_cm=self._get_vial_width_cm(),
            spot_params=spot_params,
            default_timing_mode=self._get_timing_mode(),
            default_fixed_sec=self._get_fixed_duration_sec(),
            lang=self.lang,
        ) as dlg:
            dlg.ShowModal()

    def _on_browse_project_dir(self, event):
        with wx.DirDialog(
            self, self._t('dlg_select_dir'),
            defaultPath=self.input_path_project.GetValue().strip() or self.folder or "",
            style=wx.DD_DEFAULT_STYLE,
        ) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                self.input_path_project.ChangeValue(dlg.GetPath())

    def OnButton_Browse(self, event):
        if self._busy:
            return
        self._stop_playback()
        with wx.FileDialog(
            self, self._t('dlg_open_video'), self.folder or "", "",
            "Video files (*.mp4;*.avi;*.mov;*.h264;*.mkv)|*.mp4;*.avi;*.mov;*.h264;*.mkv|All files (*.*)|*.*",
            wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        ) as openFileDialog:
            if openFileDialog.ShowModal() == wx.ID_OK:
                self.video_file = openFileDialog.GetPath()
                self.load_video(force_decode=True)

    def OnButton_LoadVideo(self, event):
        if self._busy:
            return
        self.load_video(force_decode=False)

    def _on_frame_close(self, event):
        self._stop_playback()
        event.Skip()


def create(parent, file_path):
    return main_gui(parent, file_path)


def startup():
    line_length = 72
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        '#' * line_length,
        '## FreeClimber v.%s ' % str(version),
        '## Please cite: %s ' % doi,
        '## Beginning program @ %s ' % str(now_str),
        '#' * line_length,
    ]
    if sys.stdout is not None:
        print('\n')
        for line in lines:
            print(line + '#' * max(0, line_length - len(line)))
    return define_argument_parser()


def define_argument_parser():
    parser = argparse.ArgumentParser(
        prog='FreeClimber',
        description='Calculates the climbing velocity of flies in a negative geotaxis assay',
        usage='%(prog)s [options]',
        epilog='For documentation and a tutorial, see https://github.com/adamspierer/FreeClimber',
        allow_abbrev=False,
    )
    parser.add_argument('--video_file', type=str, required=False, default=None, help="Path to video file")
    parser.add_argument('positional_video', nargs='?', default=None, help="Optional video file path")
    parser.add_argument('--debug', required=False, default=False, action='store_true', help="Debug logs")
    parser.version = version
    parser.add_argument('-v', '--version', action='version')

    args_parsed, _ = parser.parse_known_args()
    if not args_parsed.video_file and args_parsed.positional_video:
        args_parsed.video_file = args_parsed.positional_video
    return args_parsed


def check_args(parsed_args):
    try:
        if parsed_args.video_file and os.path.isfile(parsed_args.video_file):
            print('--> Video file: ', parsed_args.video_file)
            return parsed_args.video_file
    except Exception:
        pass
    parsed_args.video_file = None
    return None


if __name__ == '__main__':
    multiprocessing.freeze_support()
    args = startup()
    file_name = check_args(args)
    app = App(0)
    app.MainLoop()
