#!/usr/bin/env python
# -*- coding: utf-8 -*-

## File name : FreeClimber_main.py
## Created by: Adam N. Spierer
## Date      : May 2020
## Purpose   : Command line interface wrapper for FreeClimber

## Version number
version = '0.4.1'
doi = 'https://doi.org/10.1242/jeb.229377'  ## Link to published paper

## Importing external package(s)
import os
import gc
import sys
import math
import argparse
import traceback
from time import time, ctime
from datetime import datetime
from types import SimpleNamespace
import numpy as np
from pandas import read_csv, concat

import matplotlib
matplotlib.rcParams['font.sans-serif'] = [
    'Microsoft YaHei', 'PingFang SC', 'Hiragino Sans GB',
    'Noto Sans CJK SC', 'WenQuanYi Micro Hei', 'SimHei',
    'Segoe UI', 'DejaVu Sans',
]
matplotlib.rcParams['axes.unicode_minus'] = False
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.patches import Rectangle, Polygon
from matplotlib.lines import Line2D

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
except ImportError:
    openpyxl = None

## Importing local module(s)
import detector as detector


class FreeClimber(object):
    def __init__(self, config_file, args=None):
        '''Initializing the detector with the configuration file and arguments'''
        self.config_file = config_file
        self.args = args if args is not None else define_argument_parser()
        if self.args.debug:
            print('FreeClimber.__init__')

        ## Load main parameters and get the list of files to process
        self.load_parameters()
        self.get_filelist()

        ## Basic variables
        self.count = 0
        self.first_run = True
        return

    def load_parameters(self):
        '''Loads parameters for the FreeClimber object'''
        if self.args.debug:
            print('FreeClimber.load_parameters')

        with open(self.config_file, 'r', encoding='utf-8') as f:
            lines = f.readlines()

        for raw in lines:
            parsed = detector.parse_config_line(raw)
            if parsed is not None:
                key, val = parsed
                setattr(self, key, val)
        return

    ## Reading file with video paths for --process_custom argument
    def read_custom(self, file):
        '''Reads in process file (.prc) containing individual video file paths to process.'''
        if self.args.debug:
            print('FreeClimber.read_custom')

        with open(file, 'r', encoding='utf-8') as f:
            lines = [line.strip() for line in f if line.strip() and not line.strip().startswith('#')]

        _lines = [vid for vid in lines if os.path.isfile(vid)]
        print('----> %s of %s specified files have valid paths' % (len(_lines), len(lines)))
        return _lines

    def get_filelist(self):
        '''Gets the list of files to process. Defaults to all'''
        if self.args.debug:
            print('FreeClimber.get_filelist')

        if self.args.process_undone:
            self.file_list = self.file_walker(self.path_project, endswith=self.file_suffix, undone=True)
            return

        elif self.args.process_custom not in (False, None, ''):
            if os.path.isfile(self.args.process_custom):
                if self.args.process_custom.endswith('.prc'):
                    self.file_list = self.read_custom(file=self.args.process_custom)
                    return
                else:
                    raise ValueError("Custom file lacks '.prc' suffix: %s" % self.args.process_custom)
            else:
                raise FileNotFoundError("Custom file path is invalid: %s" % self.args.process_custom)

        else:
            self.file_list = self.file_walker(self.path_project, endswith=self.file_suffix)

    def print_new_project(self):
        '''Prints out a header for the new project'''
        if self.args.debug:
            print('FreeClimber.print_new_project')

        print("##\n## Analyzing videos in: %s \n##" % self.path_project)
        print("## Processing %s videos\n##\n##" % (str(len(self.file_list))))
        return

    def file_walker(self, folder=None, endswith=None, undone=False):
        '''From a specified parent folder, find all child files with the specified suffix'''
        if self.args.debug:
            print('FreeClimber.file_walker')

        suffix = str(endswith or '').lstrip('.')
        dot_suffix = '.' + suffix if suffix else ''
        dot_suffix_lower = dot_suffix.lower()

        _list1, _list2 = [], []
        for root, dirs, files in os.walk(folder):
            dirs[:] = [
                d for d in sorted(dirs)
                if not is_hidden_path(os.path.join(root, d)) and not d.startswith('FreeClimber_Batch_')
            ]
            for name in files:
                full_p = os.path.join(root, name)
                if is_hidden_path(full_p):
                    continue
                if dot_suffix_lower and name.lower().endswith(dot_suffix_lower):
                    _list1.append(full_p)
                elif not dot_suffix_lower and name.endswith(str(endswith)):
                    _list1.append(full_p)
                if undone and name.endswith('.slopes.csv'):
                    base = name[:-11]
                    _list2.append(os.path.normcase(os.path.join(root, base + dot_suffix)))

        if not undone:
            return sorted(set(_list1))

        done_set = set(_list2)
        _list = sorted(p for p in set(_list1) if os.path.normcase(p) not in done_set)
        if len(_list) == 0:
            print('All files previously processed, re-evaluate your inputs if this message is a surprise.')
        return _list

    def timer(self, time_begin):
        '''Timer for measuring each video's processing time'''
        if self.args.debug:
            print('FreeClimber.timer')

        time_elapsed = time() - time_begin
        time_str = "%d min : %d seconds" % (int(time_elapsed // 60), int(time_elapsed % 60))
        print("Time elapsed: ", time_str)
        print('=' * 72)
        return time_elapsed

    def print_new_video(self, name):
        '''Prints header for a new video with file name, how many processed, and remainder'''
        if self.args.debug:
            print('FreeClimber.print_new_video')

        print('=' * 72)
        line_to_print = '== [%s || %s] %s' % (self.count, len(self.file_list), self.name)
        if len(line_to_print) <= 71:
            print(line_to_print, '=' * (71 - len(line_to_print)))
        else:
            print(line_to_print)
        print('=' * 72)
        return

    def process(self, video_file, variables, config_file=None, gui=False):
        '''Executes the steps in the detector object'''
        if self.args.debug:
            print('FreeClimber.process')

        if config_file is None:
            print('Requires a valid configuration file')
        else:
            self.print_new_video(video_file)
            d = detector.detector(video_file=video_file, config_file=config_file, gui=gui, debug=self.args.debug)
            d.step_1(gui=self.args.optimization_plots)
            d.step_2()
            d.step_3(gui=self.args.optimization_plots)
            d.step_4()
            d.step_5()
            d.step_6(gui=self.args.optimization_plots)
            d.step_7()
            self.first_run = False
        return

    def concat_slopes(self):
        '''Concatenate the .slopes.csv files into a single results.csv file in path_project folder'''
        if self.args.debug:
            print('FreeClimber.concat_slopes')

        print("\nFinal step: Concatenating slope files")
        slope_files = self.file_walker(self.path_project, endswith='.slopes.csv')
        if not slope_files:
            print("    - No .slopes.csv files found to concatenate.")
            return None

        print("    - Concatenating", len(slope_files), "files")
        self.slopes = concat([read_csv(item) for item in slope_files], ignore_index=True)

        self.path_result = os.path.join(self.path_project, 'results.csv')
        print("    - Saving:", self.path_result)
        self.slopes.to_csv(self.path_result, index=False)
        return self.path_result

    def create_log_header(self):
        '''Creates a header for the completed and skipped log files'''
        if self.args.debug:
            print('FreeClimber.create_log_header')

        log_dir = os.path.join(self.path_project, 'log')
        os.makedirs(log_dir, exist_ok=True)
        self.path_completed = os.path.join(log_dir, 'completed.log')
        self.path_skipped = os.path.join(log_dir, 'skipped.log')
        time_stamp = str(ctime())

        for path, text in ((self.path_completed, 'completed'), (self.path_skipped, 'skipped')):
            print('Creating', text, '.log file: ', path)
            with open(path, 'w', encoding='utf-8') as f:
                print('## FreeClimber ##', file=f)
                print('##', file=f)
                print('## Generated from configuration file: ' + self.config_file, file=f)
                print('## Run on ' + time_stamp, file=f)
                print('##', file=f)
                print('## Files %s:' % text, file=f)
        return

    def log_video(self, file_name, completed=True):
        '''Records which videos were processed and which were skipped.'''
        if self.args.debug:
            print('FreeClimber.log_video :: completed =', completed)

        rel_path = os.path.join('log', 'completed.log' if completed else 'skipped.log')
        full_path = os.path.join(self.path_project, rel_path)
        if not completed:
            print('Appending to', rel_path + ': ', file_name)
        with open(full_path, 'a', encoding='utf-8') as f:
            print(file_name, file=f)
        return

    def print_closing(self):
        '''Print statements when program is complete.'''
        if self.args.debug:
            print('FreeClimber.print_closing')

        print('\nVideo processing complete!\n')
        print('Total videos: %s' % len(self.file_list))
        return


def run_batch(config_file, mode='all', custom_file=None, optimization_plots=False,
              no_concat=False, debug=False, progress_cb=None, stop_event=None):
    """Programmatic batch runner used by both CLI and GUI Batch Process dialog."""
    def _emit(current, total, msg):
        if progress_cb is not None:
            progress_cb(current, total, msg)

    args = SimpleNamespace(
        config_file=config_file,
        process_all=(mode == 'all'),
        process_undone=(mode == 'undone'),
        process_custom=(custom_file if mode == 'custom' else False),
        no_concat=no_concat,
        optimization_plots=optimization_plots,
        debug=debug,
    )

    fc = FreeClimber(config_file=config_file, args=args)
    total = len(fc.file_list)
    if total == 0:
        _emit(0, 0, "No matching videos found in: %s (suffix: %s)" % (fc.path_project, fc.file_suffix))
        return {'total': 0, 'completed': 0, 'skipped': 0, 'results_path': None}

    fc.create_log_header()
    _emit(0, total, "Found %d video(s) in %s" % (total, fc.path_project))

    completed_cnt = 0
    skipped_cnt = 0

    for idx, vid_file in enumerate(fc.file_list, start=1):
        if stop_event is not None and stop_event.is_set():
            _emit(idx - 1, total, "Stopped by user.")
            break

        fc.count = idx
        fc.name = os.path.basename(vid_file)
        _emit(idx - 1, total, "[%d/%d] Processing %s ..." % (idx, total, fc.name))
        t0 = time()
        try:
            fc.process(video_file=vid_file, variables=None, config_file=fc.config_file, gui=True)
            elapsed = fc.timer(t0)
            fc.log_video(completed=True, file_name=vid_file)
            completed_cnt += 1
            _emit(idx, total, "[%d/%d] Done: %s (%.1fs)" % (idx, total, fc.name, elapsed))
        except Exception as exc:
            fc.log_video(completed=False, file_name=vid_file)
            skipped_cnt += 1
            err_msg = str(exc) or traceback.format_exc(limit=2)
            _emit(idx, total, "[%d/%d] Skipped %s: %s" % (idx, total, fc.name, err_msg))

    results_path = None
    if not no_concat and completed_cnt > 0:
        _emit(total, total, "Concatenating .slopes.csv -> results.csv ...")
        results_path = fc.concat_slopes()

    _emit(total, total, "Finished! Completed: %d, Skipped: %d" % (completed_cnt, skipped_cnt))
    return {
        'total': total,
        'completed': completed_cnt,
        'skipped': skipped_cnt,
        'results_path': results_path,
    }


VIDEO_EXTENSIONS = ('.mp4', '.mov', '.avi', '.h264', '.mkv', '.m4v')
_IGNORED_EXPORT_SUFFIXES = ('.tracking_overlay.mp4', '.dots_only.mp4', '.trimmed.mp4')
_MIN_VIDEO_BYTES = 4096


def is_hidden_path(path):
    """Return True if a file or directory is hidden/system (macOS ._* AppleDouble, dotfiles, Windows Hidden/System)."""
    name = os.path.basename(os.path.normpath(path))
    if not name or name.startswith('.') or name.startswith('~$') or name.startswith('$'):
        return True
    if os.name == 'nt':
        try:
            import ctypes
            attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
            # 0x2 = FILE_ATTRIBUTE_HIDDEN, 0x4 = FILE_ATTRIBUTE_SYSTEM
            if attrs != -1 and (attrs & 0x6):
                return True
        except Exception:
            pass
    return False


def is_valid_source_video(path):
    """Return True if path is a non-hidden, non-stub, non-exported source video file."""
    if not path or not os.path.isfile(path) or is_hidden_path(path):
        return False
    low = os.path.basename(path).lower()
    if not low.endswith(VIDEO_EXTENSIONS):
        return False
    if any(low.endswith(s) for s in _IGNORED_EXPORT_SUFFIXES):
        return False
    try:
        if os.path.getsize(path) < _MIN_VIDEO_BYTES:
            return False
    except OSError:
        return False
    return True


def discover_videos_in_folder(folder, recursive=False):
    """Find valid source videos in a folder, skipping hidden/system files, stubs, exports & batch output dirs."""
    if not folder or not os.path.isdir(folder):
        return []
    found = []
    if recursive:
        for root, dirs, files in os.walk(folder):
            dirs[:] = [
                d for d in sorted(dirs)
                if not d.startswith('FreeClimber_Batch_') and not is_hidden_path(os.path.join(root, d))
            ]
            for name in sorted(files):
                full = os.path.join(root, name)
                if is_valid_source_video(full):
                    found.append(full)
    else:
        for name in sorted(os.listdir(folder)):
            full = os.path.join(folder, name)
            if is_valid_source_video(full):
                found.append(full)
    return found


def _save_batch_check_image(det, out_path, vid_idx, vid_name, roi_rect, vial_boxes_abs,
                            exp_start, exp_end, check_frame, summary, px_cm, fps, lang='en'):
    """Render a crisp 2-panel verification PNG (Top: full-frame ROI & green V1..Vn boxes; Bottom: tracked check frame)."""
    is_zh = (lang == 'zh')
    rx, ry, rw, rh = roi_rect
    unit = summary['unit_zh'] if is_zh else summary['unit_en']
    vial_items = [it for it in summary.get('items', []) if not it['is_all']]
    slopes = [float(it['slope']) for it in vial_items if math.isfinite(float(it['slope']))]
    mean_v = (sum(slopes) / len(slopes)) if slopes else 0.0
    sd_v = (math.sqrt(sum((x - mean_v) ** 2 for x in slopes) / (len(slopes) - 1))) if len(slopes) >= 2 else 0.0
    t_mode = summary.get('timing_mode', 'per_vial')
    st_sec = summary.get('stop_sec')
    st_v = summary.get('stop_trigger_vial')

    fig = Figure(figsize=(12.2, 8.2), dpi=130, facecolor='#FFFFFF')
    canvas = FigureCanvasAgg(fig)
    gs = fig.add_gridspec(2, 1, height_ratios=[1.35, 1.0], hspace=0.28, top=0.90, bottom=0.06, left=0.05, right=0.97)

    if is_zh:
        if t_mode == 'half_to_top' and st_sec is not None:
            mode_tag = ('T50 半数达顶止 %.2fs (V%d)' % (st_sec, st_v)) if (summary.get('stop_reached') and st_v) else ('同时间窗 %.2fs' % st_sec)
        elif t_mode == 'fixed_sec' and st_sec is not None:
            mode_tag = '固定前 %.1fs' % st_sec
        else:
            mode_tag = '全程独立窗'
        banner = '#%02d  %s  |  %d 管  |  %.1f px/cm  |  %s  |  均值: %.3f ± %.3f %s' % (
            vid_idx, vid_name, len(vial_items), px_cm, mode_tag, mean_v, sd_v, unit
        )
        t1 = '果蝇管自动框选验证（实验起点第 %d 帧 · 红框=ROI · 绿框=各独立果蝇管）' % exp_start
        t2 = '粒子追踪检查帧 #%d（彩圈=有效识别果蝇 · 蓝+=过滤噪点）' % check_frame
    else:
        if t_mode == 'half_to_top' and st_sec is not None:
            mode_tag = ('T50 half-to-top %.2fs (V%d)' % (st_sec, st_v)) if (summary.get('stop_reached') and st_v) else ('Same window %.2fs' % st_sec)
        elif t_mode == 'fixed_sec' and st_sec is not None:
            mode_tag = 'Fixed %.1fs' % st_sec
        else:
            mode_tag = 'Full clip'
        banner = '#%02d  %s  |  %d vials  |  %.1f px/cm  |  %s  |  Mean: %.3f ± %.3f %s' % (
            vid_idx, vid_name, len(vial_items), px_cm, mode_tag, mean_v, sd_v, unit
        )
        t1 = 'Vial Detection Check (Experiment Start Frame #%d · Red=ROI · Green=Detected Vials)' % exp_start
        t2 = 'Tracked Spots Check Frame #%d (Colored Circles=Accepted Flies · Blue +=Filtered)' % check_frame

    fig.suptitle(banner, fontsize=11.0, fontweight='bold', color='#0F172A', y=0.965)

    # Panel 1: Full video frame at experiment start with Red ROI + Green V1..Vn boxes
    ax1 = fig.add_subplot(gs[0])
    img_full = det.get_preview_frame_rgb(exp_start)
    if img_full is not None:
        ax1.imshow(img_full)
    ax1.add_patch(Rectangle((rx, ry), max(1, rw), max(1, rh), fill=False, ec='#EF4444', lw=2.2, zorder=5))
    if vial_boxes_abs:
        for i_v, b_raw in enumerate(vial_boxes_abs, start=1):
            xl_t, xr_t, xl_b, xr_b = detector.unpack_vial_box(b_raw)
            poly = Polygon(
                [(xl_t, ry), (xr_t, ry), (xr_b, ry + rh), (xl_b, ry + rh)],
                closed=True, fill=False, ec='#10B981', lw=1.6, ls='--', zorder=4,
            )
            ax1.add_patch(poly)
            ax1.text(
                0.5 * (xl_t + xr_t), ry + 12, 'V%d' % i_v,
                ha='center', va='top', fontsize=8.0, fontweight='bold', color='#FFFFFF', zorder=6,
                bbox=dict(boxstyle='round,pad=0.18', fc='#10B981', ec='none', alpha=0.90),
            )
    elif len(vial_items) > 1:
        step = rw / float(len(vial_items))
        for i_v in range(1, len(vial_items)):
            xv = rx + i_v * step
            ax1.add_line(Line2D([xv, xv], [ry, ry + rh], color='#38BDF8', lw=1.4, ls=':', zorder=4))
        for i_v in range(len(vial_items)):
            xc = rx + (i_v + 0.5) * step
            ax1.text(
                xc, ry + 12, 'V%d' % (i_v + 1),
                ha='center', va='top', fontsize=8.0, fontweight='bold', color='#FFFFFF', zorder=6,
                bbox=dict(boxstyle='round,pad=0.18', fc='#0284C7', ec='none', alpha=0.88),
            )
    ax1.set_title(t1, fontsize=9.5, color='#334155', pad=5)
    ax1.tick_params(labelsize=7.5, colors='#64748B')

    # Panel 2: Cropped Check Frame with colored tracked spots + per-vial velocity tags
    ax2 = fig.add_subplot(gs[1])
    rel_idx = max(0, min(int(check_frame) - int(det.crop_0), det.clean_stack.shape[0] - 1))
    ax2.imshow(det.clean_stack[rel_idx], cmap='gray', vmin=0, vmax=255)
    H_c, W_c = det.clean_stack.shape[1], det.clean_stack.shape[2]

    if det.df_big is not None and not det.df_big.empty:
        sub_all = det.df_big[det.df_big['frame'] == rel_idx]
        if not sub_all.empty and 'True_particle' in sub_all.columns:
            sub_false = sub_all[~sub_all['True_particle']]
            if not sub_false.empty:
                ax2.scatter(sub_false['x'], sub_false['y'], s=16, marker='+', color='#3B82F6', alpha=0.65, linewidths=0.9, zorder=3)
            sub_true = sub_all[sub_all['True_particle']]
            if not sub_true.empty:
                for item in vial_items:
                    v_i = item['vial_idx']
                    pts = sub_true[sub_true['vial'] == v_i]
                    if not pts.empty:
                        col = tuple(c / 255.0 for c in item['rgb'])
                        ax2.scatter(pts['x'], pts['y'], s=52, facecolors='none', edgecolors=[col], linewidths=1.6, zorder=4)

    # Draw slanted or vertical vial divider lines on Panel 2
    det._draw_dividers_mpl(ax2, x_off=0.0, y_top=0.0, y_bot=float(H_c), color='#FFFFFF', alpha=0.65, linewidth=0.9)
    ax2.set_xlim(0, W_c)
    ax2.set_ylim(H_c, 0)

    # Annotate each vial's computed velocity cleanly along the bottom of Panel 2
    v_boxes_rel = getattr(det, 'vial_boxes', None)
    compact = len(vial_items) >= 7
    for idx_i, item in enumerate(vial_items):
        if v_boxes_rel and idx_i < len(v_boxes_rel):
            xl_t, xr_t, xl_b, xr_b = detector.unpack_vial_box(v_boxes_rel[idx_i])
            xc = 0.5 * (xl_b + xr_b)
        else:
            xc = (idx_i + 0.5) * (W_c / float(max(1, len(vial_items))))
        col = tuple(c / 255.0 for c in item['rgb'])
        lbl = ('V%d\n%.2f' if compact else 'V%d: %.2f') % (item['vial_idx'], item['slope'])
        ax2.text(
            xc, H_c - 6, lbl, ha='center', va='bottom', fontsize=(6.8 if compact else 7.8), fontweight='bold',
            color='#FFFFFF', zorder=6, linespacing=1.05,
            bbox=dict(boxstyle='round,pad=0.16', fc=col, ec='none', alpha=0.88),
        )

    ax2.set_title(t2, fontsize=9.5, color='#334155', pad=5)
    ax2.tick_params(labelsize=7.5, colors='#64748B')

    canvas.print_png(out_path)
    fig.clear()


def _save_batch_failed_image(det, out_path, vid_idx, vid_name, err_text, lang='en'):
    """Save a diagnostic snapshot when a video fails auto-detection/tracking so user can inspect why."""
    fig = Figure(figsize=(10.5, 6.0), dpi=110, facecolor='#FEF2F2')
    canvas = FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    if det is not None and det.image_stack is not None and len(det.image_stack) > 0:
        mid = len(det.image_stack) // 2
        img = det.get_preview_frame_rgb(mid)
        if img is not None:
            ax.imshow(img)
    else:
        ax.set_facecolor('#1E293B')
    title_prefix = '失败' if lang == 'zh' else 'FAILED'
    fig.suptitle('#%02d  %s  —  %s' % (vid_idx, vid_name, title_prefix),
                 fontsize=12, fontweight='bold', color='#B91C1C', y=0.96)
    ax.set_title(str(err_text)[:160], fontsize=9.5, color='#991B1B', pad=8)
    ax.axis('off')
    canvas.print_png(out_path)
    fig.clear()


def _write_batch_excel(excel_path, summary_rows, detail_rows, unit_str='cm/s', lang='en'):
    """Write/update a cleanly styled 2-sheet Excel workbook (.xlsx) atomically after every video.

    Sheet 1 (Summary / 速度汇总): Vertical column-per-video layout (Prism / Excel Column Table ready —
      each video occupies one column with Vial_1..Vial_N stacked vertically underneath!).
    Sheet 2 (Per_Vial / 各管明细): Long-format per-vial detail table.
    """
    is_zh = (lang == 'zh')
    max_vials = 0
    for r in summary_rows:
        max_vials = max(max_vials, len(r.get('vial_speeds', [])))

    # Build vertical metric rows: Vial_1..N RIGHT AT THE TOP for 1-drag copy into Prism/Excel,
    # followed by Mean, SD, Pooled, calibration & metadata below!
    # kind: 'vial' | 'mean' | 'f3' | 'f2' | 'int' | 'str'
    if is_zh:
        metric_specs = [('管 %d (%s)' % (i + 1, unit_str), i, 'vial') for i in range(max_vials)] + [
            ('各管平均 (%s)' % unit_str, 'mean', 'mean'),
            ('标准差 SD', 'sd', 'f3'),
            ('合池拟合 (%s)' % unit_str, 'pooled', 'f3'),
            ('合池 R', 'pooled_r', 'f3'),
            ('检测模式', 'timing_mode', 'str'),
            ('截止时间 (s)', 'stop_sec', 'f2'),
            ('管数', 'vials', 'int'),
            ('比例尺 (px/cm)', 'px_cm', 'f2'),
            ('帧率 (fps)', 'fps', 'int'),
            ('起始帧', 'start_frame', 'int'),
            ('结束帧', 'end_frame', 'int'),
            ('状态', 'status', 'str'),
            ('序号', 'no', 'int'),
            ('识别截图', 'check_image', 'str'),
            ('坐标表文件', 'coords_file', 'str'),
            ('备注', 'note', 'str'),
        ]
        corner_lbl = '指标 \\ 视频'
    else:
        metric_specs = [('Vial_%d (%s)' % (i + 1, unit_str), i, 'vial') for i in range(max_vials)] + [
            ('Mean (%s)' % unit_str, 'mean', 'mean'),
            ('SD (%s)' % unit_str, 'sd', 'f3'),
            ('Pooled (%s)' % unit_str, 'pooled', 'f3'),
            ('Pooled_R', 'pooled_r', 'f3'),
            ('Timing_Mode', 'timing_mode', 'str'),
            ('Stop_Time (s)', 'stop_sec', 'f2'),
            ('Vials', 'vials', 'int'),
            ('Scale (px/cm)', 'px_cm', 'f2'),
            ('FPS', 'fps', 'int'),
            ('Start_Frame', 'start_frame', 'int'),
            ('End_Frame', 'end_frame', 'int'),
            ('Status', 'status', 'str'),
            ('No.', 'no', 'int'),
            ('Check_Image', 'check_image', 'str'),
            ('Coords_File', 'coords_file', 'str'),
            ('Note', 'note', 'str'),
        ]
        corner_lbl = 'Metric \\ Video'

    def _extract_val(r, key, kind):
        if kind == 'vial':
            vs = r.get('vial_speeds', [])
            return vs[key] if key < len(vs) else None
        return r.get(key)

    if openpyxl is None:
        # Fallback CSV in the exact same vertical column-per-video layout
        import pandas as pd
        csv_path = os.path.splitext(excel_path)[0] + '.csv'
        data = {corner_lbl: [lbl for lbl, _, _ in metric_specs]}
        used_names = {}
        for r in summary_rows:
            vname = r['video']
            if vname in used_names:
                used_names[vname] += 1
                vname = '%s (%d)' % (vname, used_names[vname])
            else:
                used_names[vname] = 1
            data[vname] = [_extract_val(r, k, kind) for _, k, kind in metric_specs]
        pd.DataFrame(data).to_csv(csv_path, index=False, encoding='utf-8-sig')
        return csv_path

    wb = openpyxl.Workbook()

    # Shared styles
    hdr_fill = PatternFill(start_color='1E3A8A', end_color='1E3A8A', fill_type='solid')
    hdr_font = Font(name='Calibri', size=10, bold=True, color='FFFFFF')
    lbl_fill = PatternFill(start_color='F1F5F9', end_color='F1F5F9', fill_type='solid')
    lbl_font = Font(name='Calibri', size=10, bold=True, color='1E293B')
    mean_fill = PatternFill(start_color='EFF6FF', end_color='EFF6FF', fill_type='solid')
    alt_fill = PatternFill(start_color='F8FAFC', end_color='F8FAFC', fill_type='solid')
    err_fill = PatternFill(start_color='FEE2E2', end_color='FEE2E2', fill_type='solid')
    err_font = Font(name='Calibri', size=10, color='991B1B')
    body_font = Font(name='Calibri', size=10, color='0F172A')
    bold_font = Font(name='Calibri', size=10, bold=True, color='1D4ED8')
    thin_side = Side(style='thin', color='CBD5E1')
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    # ---- Sheet 1: Summary (Vertical — One column per video, Vial_1..Vial_N stacked vertically!) ----
    ws1 = wb.active
    ws1.title = '速度汇总' if is_zh else 'Summary'

    # Row 1: Corner label + Video filenames as column headers
    header_row = [corner_lbl] + [r['video'] for r in summary_rows]
    ws1.append(header_row)
    for col_i in range(1, len(header_row) + 1):
        c = ws1.cell(row=1, column=col_i)
        c.fill = hdr_fill
        c.font = hdr_font
        c.alignment = Alignment(horizontal='center', vertical='center')
        c.border = cell_border
    ws1.row_dimensions[1].height = 24
    ws1.freeze_panes = 'B2'

    # Rows 2..M: Each metric/vial is a row; each video is a column
    for row_offset, (lbl, key, kind) in enumerate(metric_specs, start=2):
        row_vals = [lbl] + [_extract_val(r, key, kind) for r in summary_rows]
        ws1.append(row_vals)

        # Column A: metric label cell
        c_lbl = ws1.cell(row=row_offset, column=1)
        c_lbl.fill = mean_fill if kind == 'mean' else lbl_fill
        c_lbl.font = bold_font if kind == 'mean' else lbl_font
        c_lbl.alignment = Alignment(horizontal='left', vertical='center')
        c_lbl.border = cell_border

        # Columns B..N: video values
        for vid_i, r in enumerate(summary_rows):
            col_i = vid_i + 2
            c = ws1.cell(row=row_offset, column=col_i)
            c.border = cell_border
            is_err = (r['status'] != 'OK')
            if is_err:
                c.fill = err_fill
                c.font = err_font
            elif kind == 'mean':
                c.fill = mean_fill
                c.font = bold_font
            else:
                if kind == 'vial' and (key % 2 == 1):
                    c.fill = alt_fill
                c.font = body_font

            if kind in ('mean', 'f3', 'vial'):
                c.alignment = Alignment(horizontal='right', vertical='center')
                if isinstance(c.value, (int, float)):
                    c.number_format = '0.000'
            elif kind == 'f2':
                c.alignment = Alignment(horizontal='right', vertical='center')
                if isinstance(c.value, (int, float)):
                    c.number_format = '0.00'
            elif kind == 'int':
                c.alignment = Alignment(horizontal='center', vertical='center')
            else:
                c.alignment = Alignment(horizontal='center' if key == 'status' else 'left', vertical='center')

    for col_i in range(1, len(header_row) + 1):
        max_len = max(len(str(ws1.cell(row=rr, column=col_i).value or '')) for rr in range(1, len(metric_specs) + 2))
        ws1.column_dimensions[get_column_letter(col_i)].width = min(40, max(14 if col_i == 1 else 16, max_len + 4))

    # ---- Sheet 2: Per-Vial Details (Long format for statistics / Prism / R) ----
    ws2 = wb.create_sheet(title='各管明细' if is_zh else 'Per_Vial')
    if is_zh:
        headers2 = [
            '序号', '视频文件名', '管号', 'Vial_ID',
            '速度 (%s)' % unit_str, '拟合优度 R', '回归起始帧', '回归结束帧',
            '比例尺 (px/cm)', '帧率 (fps)', 'ROI_X', 'ROI_Y', 'ROI_W', 'ROI_H',
        ]
    else:
        headers2 = [
            'No.', 'Video', 'Vial', 'Vial_ID',
            'Speed (%s)' % unit_str, 'R_value', 'First_Frame', 'Last_Frame',
            'Scale (px/cm)', 'FPS', 'ROI_X', 'ROI_Y', 'ROI_W', 'ROI_H',
        ]

    ws2.append(headers2)
    for col_i in range(1, len(headers2) + 1):
        c = ws2.cell(row=1, column=col_i)
        c.fill = hdr_fill
        c.font = hdr_font
        c.alignment = Alignment(horizontal='center', vertical='center')
        c.border = cell_border
    ws2.row_dimensions[1].height = 24
    ws2.freeze_panes = 'A2'

    for r_idx, drow in enumerate(detail_rows, start=2):
        vals = [
            drow['no'], drow['video'], drow['vial'], drow['vial_id'],
            drow['speed'], drow['r_value'], drow['first_frame'], drow['last_frame'],
            drow['px_cm'], drow['fps'], drow['roi_x'], drow['roi_y'], drow['roi_w'], drow['roi_h'],
        ]
        ws2.append(vals)
        for col_i in range(1, len(vals) + 1):
            c = ws2.cell(row=r_idx, column=col_i)
            c.border = cell_border
            c.font = body_font
            if r_idx % 2 == 1:
                c.fill = alt_fill
            if col_i in (5, 6):
                c.alignment = Alignment(horizontal='right', vertical='center')
                if isinstance(c.value, (int, float)):
                    c.number_format = '0.000'
            elif col_i == 9:
                c.alignment = Alignment(horizontal='right', vertical='center')
                if isinstance(c.value, (int, float)):
                    c.number_format = '0.00'
            elif col_i in (1, 3, 7, 8, 10, 11, 12, 13, 14):
                c.alignment = Alignment(horizontal='center', vertical='center')
            else:
                c.alignment = Alignment(horizontal='left', vertical='center')

    for col_i in range(1, len(headers2) + 1):
        max_len = max(len(str(ws2.cell(row=rr, column=col_i).value or '')) for rr in range(1, len(detail_rows) + 2))
        ws2.column_dimensions[get_column_letter(col_i)].width = min(40, max(10, max_len + 4))

    # Atomic save (never corrupts workbook if cancelled; handles Excel file-lock gracefully)
    tmp_path = excel_path + '.tmp.xlsx'
    try:
        wb.save(tmp_path)
        os.replace(tmp_path, excel_path)
        return excel_path
    except PermissionError:
        alt_path = os.path.splitext(excel_path)[0] + '_latest.xlsx'
        wb.save(alt_path)
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
        return alt_path


def run_auto_batch(video_files, base_folder=None, vial_width_cm=2.5, config_file=None,
                   spot_params=None, timing_mode='per_vial', fixed_duration_sec=5.0, export_coords=False,
                   lang='en', progress_cb=None, stop_event=None):
    """Smart sequential batch processor:
      - Accepts a folder's videos or an arbitrary subset of selected videos.
      - Creates a new timestamped subfolder inside `base_folder`.
      - Processes videos one by one (Auto-Detect Vials + Width Calibration + Auto Landing-Frame Trim,
        or optional fixed .cfg mode), supporting `per_vial` (default), `half_to_top` (T50), and `fixed_sec`.
      - Optionally exports per-video full coordinate Excel & legacy CSV tables into `coordinates/`.
      - Immediately saves each video's verification check PNG AND atomically updates `batch_results.xlsx`
        after every video, so stopping mid-batch preserves 100% of completed results ("做到哪是哪").
    """
    is_zh = (lang == 'zh')
    valid_videos = [p for p in (video_files or []) if p and os.path.isfile(p)]
    total = len(valid_videos)
    if total == 0:
        raise ValueError("No valid video files selected.")

    if not base_folder or not os.path.isdir(base_folder):
        try:
            base_folder = os.path.commonpath([os.path.dirname(os.path.abspath(p)) for p in valid_videos])
        except Exception:
            base_folder = os.path.dirname(os.path.abspath(valid_videos[0]))

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(base_folder, 'FreeClimber_Batch_%s' % stamp)
    os.makedirs(out_dir, exist_ok=True)
    coords_dir = os.path.join(out_dir, 'coordinates') if export_coords else None
    if coords_dir:
        os.makedirs(coords_dir, exist_ok=True)
    excel_path = os.path.join(out_dir, 'batch_results.xlsx')
    tm_raw = str(timing_mode or 'per_vial').strip().lower()
    if tm_raw in ('half_to_top', 't50', 'first_to_top', 'half'):
        tm = 'half_to_top'
    elif tm_raw in ('fixed_sec', 'fixed', 'fixed_time'):
        tm = 'fixed_sec'
    else:
        tm = 'per_vial'
    try:
        fixed_sec = max(0.5, float(fixed_duration_sec))
    except Exception:
        fixed_sec = 5.0

    def _emit(current, tot, msg, stage_dir=out_dir):
        if progress_cb is not None:
            progress_cb(current, tot, msg, stage_dir)

    # Parse optional .cfg overrides if user chose Fixed Config mode
    cfg_vals = {}
    if config_file and os.path.isfile(config_file):
        with open(config_file, 'r', encoding='utf-8') as f:
            for line in f:
                parsed = detector.parse_config_line(line)
                if parsed is not None:
                    cfg_vals[parsed[0]] = parsed[1]

    sp = dict(spot_params or {})
    diameter = int(sp.get('diameter', 7))
    maxsize = int(sp.get('maxsize', 11))
    minmass = float(sp.get('minmass', 100))
    threshold_val = sp.get('threshold', '"auto"')
    ecc_low = float(sp.get('ecc_low', 0.0))
    ecc_high = float(sp.get('ecc_high', 1.0))
    trim_outliers = bool(sp.get('trim_outliers', False))
    outlier_TB = float(sp.get('outlier_TB', 1))
    outlier_LR = float(sp.get('outlier_LR', 3))
    window_sec = float(sp.get('window_sec', 2.0))

    use_cfg = bool(cfg_vals)
    unit_str = 'cm/s' if (not use_cfg or bool(cfg_vals.get('convert_to_cm_sec', True))) else 'px/frame'

    if is_zh:
        _emit(0, total, "输出目录已创建: %s（共 %d 个视频）" % (out_dir, total))
    else:
        _emit(0, total, "Output folder created: %s (%d video(s))" % (out_dir, total))

    summary_rows = []
    detail_rows = []
    completed_cnt = 0
    failed_cnt = 0
    cancelled = False

    for idx, vid_path in enumerate(valid_videos, start=1):
        if stop_event is not None and stop_event.is_set():
            cancelled = True
            break

        vid_name = os.path.basename(vid_path)
        stem, ext = os.path.splitext(vid_name)
        suffix = ext.lstrip('.') or 'mp4'
        t0 = time()

        if is_zh:
            _emit(idx - 1, total, "[%d/%d] 正在解码: %s ..." % (idx, total, vid_name))
        else:
            _emit(idx - 1, total, "[%d/%d] Decoding: %s ..." % (idx, total, vid_name))

        det = None
        try:
            init_vars = [
                'x=0', 'y=0', 'w=0', 'h=0', 'check_frame=0', 'blank_0=0', 'blank_n=0',
                'crop_0=0', 'crop_n=0', 'threshold="auto"', 'diameter=%d' % diameter,
                'minmass=%s' % minmass, 'maxsize=%d' % maxsize,
                'ecc_low=%s' % ecc_low, 'ecc_high=%s' % ecc_high,
                'vials=1', 'window=50', 'pixel_to_cm=1', 'frame_rate=30',
                'vial_id_vars=%d' % max(1, len(stem.split('_'))),
                'outlier_TB=%s' % outlier_TB, 'outlier_LR=%s' % outlier_LR,
                'naming_convention=%r' % stem, 'path_project=%r' % out_dir.replace('\\', '/'),
                'file_suffix=%r' % suffix, 'convert_to_cm_sec=True',
                'trim_outliers=%s' % str(trim_outliers), 'debug=False',
            ]
            det = detector.detector(video_file=vid_path, variables=init_vars, gui=True, debug=False)

            if stop_event is not None and stop_event.is_set():
                cancelled = True
                break

            fps = float(getattr(det, 'frame_rate_detected', None) or cfg_vals.get('frame_rate', 30) or 30)
            n_frames = int(det.n_frames)

            if not use_cfg:
                if is_zh:
                    _emit(idx - 1, total, "[%d/%d] 正在自动识别果蝇管与标定: %s ..." % (idx, total, vid_name))
                else:
                    _emit(idx - 1, total, "[%d/%d] Auto-detecting vials & scale: %s ..." % (idx, total, vid_name))

                res = det.auto_detect_vials(vial_width_cm=float(vial_width_cm))
                if stop_event is not None and stop_event.is_set():
                    cancelled = True
                    break

                rx, ry, rw, rh = res['x'], res['y'], res['w'], res['h']
                n_vials = res['vials']
                px_cm = float(res['pixel_to_cm'])
                vial_boxes_abs = res['vial_boxes_abs']
                vial_boxes_rel = res['vial_boxes_rel']
                exp_start = int(res.get('experiment_start_frame', 0))
                exp_end = int(res.get('experiment_end_frame', n_frames))
                if not (res.get('has_pre_tap') or res.get('has_post_disturb')):
                    exp_start, exp_end = 0, n_frames
                span = max(2, exp_end - exp_start)
                win_frames = min(max(10, int(round(fps * window_sec))), max(6, int(span * 0.45)))
                check_f = min(exp_end - 1, exp_start + max(1, int(round(fps * 2.0))))
                conv_cm = True
                thr_str = '"auto"' if str(threshold_val).strip().lower() in ('auto', '"auto"', "'auto'") else str(threshold_val)
                vars_run = [
                    'x=%d' % rx, 'y=%d' % ry, 'w=%d' % rw, 'h=%d' % rh,
                    'check_frame=%d' % check_f, 'blank_0=%d' % exp_start, 'blank_n=%d' % exp_end,
                    'crop_0=%d' % exp_start, 'crop_n=%d' % exp_end,
                    'threshold=%s' % thr_str, 'diameter=%d' % diameter,
                    'minmass=%s' % minmass, 'maxsize=%d' % maxsize,
                    'ecc_low=%s' % ecc_low, 'ecc_high=%s' % ecc_high,
                    'vials=%d' % n_vials, 'window=%d' % win_frames,
                    'pixel_to_cm=%s' % px_cm, 'frame_rate=%d' % int(round(fps)),
                    'vial_id_vars=%d' % max(1, len(stem.split('_'))),
                    'outlier_TB=%s' % outlier_TB, 'outlier_LR=%s' % outlier_LR,
                    'naming_convention=%r' % stem, 'path_project=%r' % out_dir.replace('\\', '/'),
                    'file_suffix=%r' % suffix, 'convert_to_cm_sec=True',
                    'trim_outliers=%s' % str(trim_outliers),
                    'timing_mode=%r' % tm,
                    'fixed_duration_sec=%s' % fixed_sec,
                    'vial_boxes=%r' % vial_boxes_rel, 'debug=False',
                ]
            else:
                rx = int(cfg_vals.get('x', 0))
                ry = int(cfg_vals.get('y', 0))
                rw = int(cfg_vals.get('w', det.width))
                rh = int(cfg_vals.get('h', det.height))
                n_vials = int(cfg_vals.get('vials', 1))
                px_cm = float(cfg_vals.get('pixel_to_cm', 1))
                fps = float(cfg_vals.get('frame_rate', fps))
                exp_start = max(0, min(int(cfg_vals.get('crop_0', 0)), n_frames - 2))
                exp_end = int(cfg_vals.get('crop_n', n_frames))
                if exp_end <= exp_start or exp_end > n_frames:
                    exp_end = n_frames
                check_f = max(exp_start, min(int(cfg_vals.get('check_frame', exp_start + int(fps * 2))), exp_end - 1))
                vb = cfg_vals.get('vial_boxes')
                if isinstance(vb, (list, tuple)) and len(vb) == n_vials:
                    vial_boxes_rel = [
                        [int(round(v)) for v in detector.unpack_vial_box(b)] for b in vb
                    ]
                    vial_boxes_abs = [
                        (rx + b[0], rx + b[1], rx + b[2], rx + b[3]) for b in vial_boxes_rel
                    ]
                else:
                    vial_boxes_rel = None
                    vial_boxes_abs = None
                conv_cm = bool(cfg_vals.get('convert_to_cm_sec', True))
                thr_raw = cfg_vals.get('threshold', 'auto')
                thr_str = '"auto"' if str(thr_raw).lower() == 'auto' else str(thr_raw)
                vars_run = [
                    'x=%d' % rx, 'y=%d' % ry, 'w=%d' % rw, 'h=%d' % rh,
                    'check_frame=%d' % check_f,
                    'blank_0=%d' % int(cfg_vals.get('blank_0', exp_start)),
                    'blank_n=%d' % int(cfg_vals.get('blank_n', exp_end)),
                    'crop_0=%d' % exp_start, 'crop_n=%d' % exp_end,
                    'threshold=%s' % thr_str,
                    'diameter=%d' % int(cfg_vals.get('diameter', diameter)),
                    'minmass=%s' % cfg_vals.get('minmass', minmass),
                    'maxsize=%d' % int(cfg_vals.get('maxsize', maxsize)),
                    'ecc_low=%s' % cfg_vals.get('ecc_low', ecc_low),
                    'ecc_high=%s' % cfg_vals.get('ecc_high', ecc_high),
                    'vials=%d' % n_vials,
                    'window=%d' % int(cfg_vals.get('window', 50)),
                    'pixel_to_cm=%s' % px_cm,
                    'frame_rate=%d' % int(round(fps)),
                    'vial_id_vars=%d' % int(cfg_vals.get('vial_id_vars', max(1, len(stem.split('_'))))),
                    'outlier_TB=%s' % cfg_vals.get('outlier_TB', outlier_TB),
                    'outlier_LR=%s' % cfg_vals.get('outlier_LR', outlier_LR),
                    'naming_convention=%r' % str(cfg_vals.get('naming_convention', stem)),
                    'path_project=%r' % out_dir.replace('\\', '/'),
                    'file_suffix=%r' % suffix,
                    'convert_to_cm_sec=%s' % str(conv_cm),
                    'trim_outliers=%s' % str(bool(cfg_vals.get('trim_outliers', False))),
                    'timing_mode=%r' % tm,
                    'fixed_duration_sec=%s' % fixed_sec,
                    'vial_boxes=%r' % vial_boxes_rel,
                    'debug=False',
                ]

            if is_zh:
                _emit(idx - 1, total, "[%d/%d] 正在追踪果蝇并计算 %d 管速度: %s ..." % (idx, total, n_vials, vid_name))
            else:
                _emit(idx - 1, total, "[%d/%d] Tracking flies across %d vial(s): %s ..." % (idx, total, n_vials, vid_name))

            det.run_parameter_testing_compute(vars_run, save_outputs=False)
            summary = det.get_vial_speeds_summary()
            unit_str = summary['unit_zh'] if is_zh else summary['unit_en']

            vial_items = [it for it in summary['items'] if not it['is_all']]
            all_item = next((it for it in summary['items'] if it['is_all']), None)
            vial_speeds = [round(float(it['slope']), 4) for it in vial_items]
            finite_v = [v for v in vial_speeds if math.isfinite(v)]
            mean_v = (sum(finite_v) / len(finite_v)) if finite_v else None
            sd_v = (math.sqrt(sum((x - mean_v) ** 2 for x in finite_v) / (len(finite_v) - 1))) if len(finite_v) >= 2 else (0.0 if finite_v else None)

            img_fname = '%02d_%s_check.png' % (idx, stem)
            img_path = os.path.join(out_dir, img_fname)
            stop_rel_b = det.get_active_stop_frame()
            check_f_disp = min(check_f, exp_start + int(stop_rel_b)) if stop_rel_b is not None else check_f
            _save_batch_check_image(
                det, img_path, idx, vid_name, (rx, ry, rw, rh), vial_boxes_abs,
                exp_start, exp_end, check_f_disp, summary, px_cm, fps, lang=lang,
            )

            coords_rel = ''
            if export_coords and coords_dir:
                c_xlsx_name = '%02d_%s.coordinates.xlsx' % (idx, stem)
                c_xlsx_path = os.path.join(coords_dir, c_xlsx_name)
                det.export_coordinates_excel(c_xlsx_path, lang=lang)
                c_csv_path = os.path.join(coords_dir, '%02d_%s.filtered.csv' % (idx, stem))
                det.df_filtered.to_csv(c_csv_path, index=False)
                coords_rel = os.path.join('coordinates', c_xlsx_name)

            if tm == 'half_to_top':
                mode_disp = 'T50半数达顶止' if is_zh else 'half_to_top'
            elif tm == 'fixed_sec':
                mode_disp = ('固定前%.1fs' % fixed_sec) if is_zh else ('fixed_%.1fs' % fixed_sec)
            else:
                mode_disp = '全程独立窗' if is_zh else 'per_vial'
            summary_rows.append({
                'no': idx,
                'video': vid_name,
                'status': 'OK',
                'vials': len(vial_items),
                'mean': round(mean_v, 4) if mean_v is not None else None,
                'sd': round(sd_v, 4) if sd_v is not None else None,
                'pooled': round(float(all_item['slope']), 4) if all_item else None,
                'pooled_r': round(float(all_item['r_value']), 4) if all_item else None,
                'timing_mode': mode_disp,
                'stop_sec': summary.get('stop_sec'),
                'px_cm': round(px_cm, 2),
                'fps': int(round(fps)),
                'start_frame': exp_start,
                'end_frame': exp_end,
                'vial_speeds': vial_speeds,
                'check_image': img_fname,
                'coords_file': coords_rel,
                'note': '',
            })
            for it in vial_items:
                detail_rows.append({
                    'no': idx,
                    'video': vid_name,
                    'vial': it['vial_idx'],
                    'vial_id': it['vial_id'],
                    'speed': round(float(it['slope']), 4),
                    'r_value': round(float(it['r_value']), 4),
                    'first_frame': int(it['first_frame']),
                    'last_frame': int(it['last_frame']),
                    'px_cm': round(px_cm, 2),
                    'fps': int(round(fps)),
                    'roi_x': rx, 'roi_y': ry, 'roi_w': rw, 'roi_h': rh,
                })

            # Incrementally save Excel right after each video ("做到哪是哪"!)
            saved_excel = _write_batch_excel(excel_path, summary_rows, detail_rows, unit_str=unit_str, lang=lang)
            completed_cnt += 1
            dt = time() - t0
            if is_zh:
                _emit(idx, total, "[%d/%d] 完成: %s | %d 管 | 均值 %.3f ± %.3f %s | 截图已保存 (%.1fs)" % (
                    idx, total, vid_name, len(vial_items), mean_v or 0.0, sd_v or 0.0, unit_str, dt
                ))
            else:
                _emit(idx, total, "[%d/%d] Done: %s | %d vials | Mean %.3f ± %.3f %s | Check PNG saved (%.1fs)" % (
                    idx, total, vid_name, len(vial_items), mean_v or 0.0, sd_v or 0.0, unit_str, dt
                ))
        except Exception as exc:
            failed_cnt += 1
            err_msg = str(exc) or traceback.format_exc(limit=2)
            fail_img = '%02d_%s_FAILED.png' % (idx, stem)
            try:
                _save_batch_failed_image(det, os.path.join(out_dir, fail_img), idx, vid_name, err_msg, lang=lang)
            except Exception:
                fail_img = ''
            summary_rows.append({
                'no': idx, 'video': vid_name, 'status': 'FAILED', 'vials': 0,
                'mean': None, 'sd': None, 'pooled': None, 'pooled_r': None,
                'timing_mode': tm, 'stop_sec': None,
                'px_cm': None, 'fps': None, 'start_frame': None, 'end_frame': None,
                'vial_speeds': [], 'check_image': fail_img, 'coords_file': '', 'note': err_msg[:200],
            })
            saved_excel = _write_batch_excel(excel_path, summary_rows, detail_rows, unit_str=unit_str, lang=lang)
            if is_zh:
                _emit(idx, total, "[%d/%d] 失败跳过: %s — %s" % (idx, total, vid_name, err_msg))
            else:
                _emit(idx, total, "[%d/%d] Failed: %s — %s" % (idx, total, vid_name, err_msg))
        finally:
            if det is not None:
                del det
            gc.collect()

    # Final safety write (if at least 1 video ran)
    final_excel = None
    if summary_rows:
        final_excel = _write_batch_excel(excel_path, summary_rows, detail_rows, unit_str=unit_str, lang=lang)

    if cancelled:
        if is_zh:
            _emit(completed_cnt + failed_cnt, total,
                  "⏹ 已由用户中止（做到哪是哪）：已完成 %d 个、失败 %d 个，结果已实时保存至 %s" % (
                      completed_cnt, failed_cnt, out_dir))
        else:
            _emit(completed_cnt + failed_cnt, total,
                  "⏹ Stopped by user: saved %d completed (%d failed) to %s" % (
                      completed_cnt, failed_cnt, out_dir))
    else:
        if is_zh:
            _emit(total, total,
                  "✅ 批量处理全部完成！成功 %d 个，失败 %d 个 → Excel 与识别截图已保存在: %s" % (
                      completed_cnt, failed_cnt, out_dir))
        else:
            _emit(total, total,
                  "✅ Batch complete! %d succeeded, %d failed → Excel & check snapshots saved to: %s" % (
                      completed_cnt, failed_cnt, out_dir))

    return {
        'total': total,
        'completed': completed_cnt,
        'failed': failed_cnt,
        'cancelled': cancelled,
        'out_dir': out_dir,
        'excel_path': final_excel,
    }


def define_argument_parser():
    '''Defines arguments to be parsed, via argparse module.'''
    parser = argparse.ArgumentParser(
        prog='FreeClimber',
        description='Calculates the climbing velocity of flies in a negative geotaxis assay',
        epilog='For documentation and a tutorial, see https://github.com/adamspierer/FreeClimber',
        allow_abbrev=False,
    )

    parser.add_argument('--config_file', type=str, required=True,
                        help="Path to configuration file (ends with '.cfg')")

    group_method = parser.add_mutually_exclusive_group(required=False)
    group_method.add_argument('--process_all', default=False, action='store_true',
                              help="Process all files")
    group_method.add_argument('--process_undone', default=False, action='store_true',
                              help="Process previously unprocessed files")
    group_method.add_argument('--process_custom', default=False, type=str,
                              help="Process custom list of files, must include file path as argument")

    parser.add_argument('--no_concat', required=False, default=False, action='store_true',
                        help="Use this flag to prevent results files from concatenating")
    parser.add_argument('--optimization_plots', required=False, default=False, action='store_true',
                        help="Creates the detector optimization plots with spot metrics for each video")
    parser.add_argument('--debug', required=False, default=False, action='store_true',
                        help="Prints each function's name as it is run--not very pretty")

    parser.version = version
    parser.add_argument('-v', '--version', action='version')
    args = parser.parse_args()
    if args.debug:
        print(args)
    return args


def check_config(args):
    '''Checks arguments passed to parser and kills program if invalid path.'''
    if args.debug:
        print('__main__.check_config')

    if not os.path.isfile(args.config_file):
        print('!Not valid!', args.config_file, '\n')
        print("--> Exiting program: Invalid file path, not a configuration file, or file lacks '.cfg' suffix")
        raise SystemExit(1)
    return args.config_file


def startup():
    '''Function prints top line.'''
    line_length = 72
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def print_line(line):
        if len(line) <= line_length:
            print(line + '#' * (line_length - len(line)))
        else:
            print(line)

    lines = [
        '#' * line_length,
        '## FreeClimber v.%s ' % str(version),
        '## Please cite: %s ' % doi,
        '## Beginning program @ %s ' % str(now),
        '#' * line_length,
    ]
    print('\n')
    for line in lines:
        print_line(line)
    return


def main():
    '''Main loop for FreeClimber'''
    startup()
    args = define_argument_parser()
    config_file = check_config(args)

    fc = FreeClimber(config_file=config_file, args=args)
    fc.create_log_header()

    for vid_file in fc.file_list:
        if args.debug:
            print(vid_file)
            t0 = time()
            fc.count += 1
            fc.name = os.path.basename(vid_file)
            fc.process(video_file=vid_file, variables=None, config_file=fc.config_file)
            fc.timer(t0)
            fc.log_video(completed=True, file_name=vid_file)
        else:
            try:
                t0 = time()
                fc.count += 1
                fc.name = os.path.basename(vid_file)
                fc.process(video_file=vid_file, variables=None, config_file=fc.config_file)
                fc.timer(t0)
                fc.log_video(completed=True, file_name=vid_file)
            except Exception as exc:
                print('Error processing %s: %s' % (vid_file, exc))
                fc.log_video(completed=False, file_name=vid_file)

    if not args.no_concat:
        fc.concat_slopes()

    fc.print_closing()
    return


if __name__ == '__main__':
    main()
    sys.exit(0)
