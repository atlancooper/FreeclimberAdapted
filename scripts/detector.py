#!/usr/bin/env python
# -*- coding: utf-8 -*-

## File name : detector.py
## Created by: Adam N. Spierer
## Date      : December 2020
## Purpose   : Script contains main functions used in FreeClimber package, as well as added functionality

version = '0.8.5'
publication = False

import ast
import os
import sys
import time
import shutil
import subprocess as sp
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import trackpy as tp
from scipy.stats import linregress
from scipy.signal import find_peaks, peak_prominences
from scipy.ndimage import gaussian_filter1d, uniform_filter, uniform_filter1d, binary_opening, binary_dilation, grey_erosion

import matplotlib
import matplotlib.pyplot as plt
import matplotlib.cm as cm
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.lines import Line2D

try:
    import cv2
except ImportError:
    cv2 = None

try:
    import ffmpeg
except ImportError:
    ffmpeg = None

try:
    import imageio_ffmpeg
except ImportError:
    imageio_ffmpeg = None

## Issue with 'SettingWithCopyWarning' in step_3 (pandas < 3.0)
try:
    pd.options.mode.chained_assignment = None
except Exception:
    pass


def unpack_vial_box(box):
    """Unpack either a legacy 2-tuple (xl, xr) or trapezoid 4-tuple (xl_top, xr_top, xl_bot, xr_bot)."""
    if len(box) >= 4:
        return float(box[0]), float(box[1]), float(box[2]), float(box[3])
    xl, xr = float(box[0]), float(box[1])
    return xl, xr, xl, xr


def _get_colormap(name):
    """Cross-version matplotlib colormap lookup."""
    try:
        return matplotlib.colormaps[name]
    except Exception:
        return plt.cm.get_cmap(name)


def _fast_refine_2d_iso(raw_image, image, radius, coords, max_iterations=10,
                        shift_thresh=0.6, characterize=True):
    """Vectorized 2D isotropic center-of-mass refinement matching trackpy._refine."""
    from trackpy.masks import binary_mask, r_squared_mask, cosmask, sinmask

    N = coords.shape[0]
    if N == 0:
        cols = 7 if characterize else 3
        return np.empty((0, cols), dtype=np.float64)

    ry, rx = int(radius[0]), int(radius[1])
    H, W = image.shape
    mask = binary_mask((ry, rx), 2)
    my, mx = np.nonzero(mask)
    dy = (my - ry).astype(np.intp)
    dx = (mx - rx).astype(np.intp)
    dy_f = dy.astype(np.float64)
    dx_f = dx.astype(np.float64)

    cy = coords[:, 0].astype(np.intp, copy=True)
    cx = coords[:, 1].astype(np.intp, copy=True)
    final_y = np.empty(N, dtype=np.float64)
    final_x = np.empty(N, dtype=np.float64)

    active = np.arange(N, dtype=np.intp)
    upper_y = H - 1 - ry
    upper_x = W - 1 - rx

    for iteration in range(max_iterations):
        ay = cy[active]
        ax = cx[active]
        vals = image[ay[:, None] + dy[None, :], ax[:, None] + dx[None, :]]
        m = vals.sum(axis=1, dtype=np.float64)
        nz = m != 0
        off_y = np.zeros_like(m)
        off_x = np.zeros_like(m)
        if nz.any():
            off_y[nz] = (vals[nz] @ dy_f) / m[nz]
            off_x[nz] = (vals[nz] @ dx_f) / m[nz]

        final_y[active] = ay + off_y
        final_x[active] = ax + off_x

        move = (np.abs(off_y) >= shift_thresh) | (np.abs(off_x) >= shift_thresh)
        if not move.any() or iteration == max_iterations - 1:
            break

        m_idx = active[move]
        oy = off_y[move]
        ox = off_x[move]
        ny = cy[m_idx] + (oy > shift_thresh).astype(np.intp) - (oy < -shift_thresh).astype(np.intp)
        nx = cx[m_idx] + (ox > shift_thresh).astype(np.intp) - (ox < -shift_thresh).astype(np.intp)
        cy[m_idx] = np.clip(ny, ry, upper_y)
        cx[m_idx] = np.clip(nx, rx, upper_x)
        active = m_idx

    vals = image[cy[:, None] + dy[None, :], cx[:, None] + dx[None, :]]
    mass = vals.sum(axis=1, dtype=np.float64)
    if not characterize:
        return np.column_stack([final_y, final_x, mass])

    r2 = r_squared_mask((ry, rx), 2)[mask].astype(np.float64)
    cm_mask = cosmask((ry, rx))[mask].astype(np.float64)
    sm_mask = sinmask((ry, rx))[mask].astype(np.float64)

    with np.errstate(divide='ignore', invalid='ignore'):
        Rg = np.sqrt((vals @ r2) / mass)
    center_val = image[cy, cx].astype(np.float64)
    ecc = np.sqrt((vals @ cm_mask) ** 2 + (vals @ sm_mask) ** 2) / (mass - center_val + 1e-6)
    signal = vals.max(axis=1).astype(np.float64)
    raw_vals = raw_image[cy[:, None] + dy[None, :], cx[:, None] + dx[None, :]]
    raw_mass = raw_vals.sum(axis=1, dtype=np.float64)
    return np.column_stack([final_y, final_x, mass, Rg, ecc, signal, raw_mass])


def _install_fast_trackpy_refine():
    """Patch trackpy's pure-Python 2D isotropic _refine with a vectorized NumPy version."""
    try:
        import trackpy.refine.center_of_mass as tp_com
        if getattr(tp_com, '_freeclimber_patched', False):
            return
        orig_refine = tp_com._refine

        def _patched_refine(raw_image, image, radius, coords, max_iterations,
                            shift_thresh, characterize, walkthrough):
            if image.ndim == 2 and radius[0] == radius[1] and not walkthrough:
                return _fast_refine_2d_iso(
                    raw_image, image, radius, coords,
                    max_iterations=max_iterations,
                    shift_thresh=shift_thresh,
                    characterize=characterize,
                )
            return orig_refine(raw_image, image, radius, coords, max_iterations,
                               shift_thresh, characterize, walkthrough)

        tp_com._refine = _patched_refine
        tp_com._freeclimber_patched = True
    except Exception:
        pass


_install_fast_trackpy_refine()


def parse_config_line(line):
    """Safely parse a `key=value` assignment line from a .cfg file or GUI variable list.

    Handles Windows backslash paths inside quoted strings without exec().
    Returns (key, value) or None if the line is empty/comment.
    """
    s = line.strip()
    if not s or s.startswith('#') or '=' not in s:
        return None
    key, raw_val = s.split('=', 1)
    key = key.strip()
    raw_val = raw_val.strip()
    if not key.isidentifier():
        return None

    # Handle quoted strings safely (preserving Windows backslashes like "D:\data\test")
    if len(raw_val) >= 2 and raw_val[0] == raw_val[-1] and raw_val[0] in ('"', "'"):
        inner = raw_val[1:-1]
        # Try literal_eval first for properly escaped strings; fall back to raw inner text
        try:
            val = ast.literal_eval(raw_val)
            # If literal_eval interpreted e.g. \t or \n in what looks like a Windows path, prefer raw
            if os.sep == '\\' and ('\\' in inner) and any(c in val for c in '\a\b\f\n\r\t\v'):
                val = inner
        except Exception:
            val = inner
        return key, val

    # Booleans / None / numbers
    try:
        return key, ast.literal_eval(raw_val)
    except Exception:
        pass

    # Bare unquoted string fallback (e.g. threshold=auto)
    return key, raw_val


def _find_ffmpeg_binary():
    """Locate an ffmpeg executable (bundled imageio-ffmpeg or system PATH)."""
    if imageio_ffmpeg is not None:
        try:
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            if exe and os.path.isfile(exe):
                return exe
        except Exception:
            pass
    exe = shutil.which('ffmpeg')
    if exe:
        return exe
    return None


def export_trimmed_video(input_path, output_path, start_frame, end_frame, fps=None, progress_cb=None):
    """Export frames [start_frame, end_frame) from input_path into an MP4 file using OpenCV."""
    if cv2 is None:
        raise RuntimeError("OpenCV (cv2) is required to export trimmed videos.")
    cap = cv2.VideoCapture(input_path)
    if not cap.isOpened():
        cap.release()
        raise RuntimeError("Could not open source video: %s" % input_path)

    try:
        src_fps = cap.get(cv2.CAP_PROP_FPS)
        out_fps = float(fps) if (fps and float(fps) > 0) else (src_fps if (src_fps and 1 <= src_fps <= 240) else 25.0)
        start_f = max(0, int(start_frame))
        end_f = max(start_f + 1, int(end_frame))
        total_out = end_f - start_f

        writer = None
        written = 0
        idx = 0
        while idx < end_f:
            ret, frame = cap.read()
            if not ret:
                break
            if idx >= start_f:
                if writer is None:
                    h, w = frame.shape[:2]
                    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
                    writer = cv2.VideoWriter(output_path, fourcc, out_fps, (w, h))
                    if not writer.isOpened():
                        raise RuntimeError("Failed to initialize VideoWriter for: %s" % output_path)
                writer.write(frame)
                written += 1
                if progress_cb is not None and (written % 10 == 0 or written == total_out):
                    progress_cb(written, total_out)
            idx += 1

        if writer is not None:
            writer.release()
        if written == 0:
            raise RuntimeError("No frames were exported for range [%d, %d)." % (start_f, end_f))
        return written
    finally:
        cap.release()


class detector(object):
    '''Particle detection platform for identifying the group climbing velocity of a
    group of flies (or particles) in a Drosophila negative geotaxis (climbing) assay.
    This platform is designed to take videos of varying background homogeneity and
    applying a background subtraction step before extracting the x,y,time coordinates of
    spots/flies. Climbing velocities are calculated as the most linear portion of a user-defined
    subset of frames by vial (vertical divisions of evenly spaced bins from the min/max
    X-range.
    '''
    def __init__(self, video_file, config_file=None, gui=False, variables=None, debug=False, **kwargs):
        '''Initializing detector object
        ----
        Inputs:
          video_file (str): Path to video file to process
          config_file (str): Path to configuration (.cfg) file
          gui (bool): GUI-specific functions
          variables: None if importing from a file, or list if doing so manually
          debug (bool): Prints out each function as it runs.
          **kwargs: Keyword arguments that are unspecified but can be passed to various plot functions
        ----
        Returns:
          None -- variables are saved to the detector object
        '''
        self.debug = debug
        self.gui_mode = gui
        if self.debug:
            print('detector.__init__')

        self.config_file = config_file
        self.video_file = self.check_video(video_file)
        self.first_frame_rgb = None
        self.frame_rate_detected = None
        self.vial_boxes = None
        self.timing_mode = 'per_vial'
        self.fixed_duration_sec = 5.0
        self.stop_frame_rel = None
        self.stop_trigger_vial = None
        self.stop_reached = False

        ## Load variables
        if variables is not None:
            self.load_for_gui(variables=variables)
        elif config_file is not None:
            self.load_for_main(config_file=config_file)
        else:
            self._fail('\n\nExiting program. No variable list or config file loaded')
        self.check_variable_formats()

        ## Setting a color map
        self.vial_color_map = cm.jet

        ## Create a conversion factor
        self._update_conversion_factor()

        print('')
        self.specify_paths_details(video_file)
        self.image_stack = self.video_to_array(video_file, loglevel='panic')
        return

    def _fail(self, message):
        """Raise an informative error in GUI mode, or SystemExit in CLI mode."""
        print(message)
        if self.gui_mode:
            raise RuntimeError(message.strip())
        raise SystemExit(1)

    def _update_conversion_factor(self):
        if getattr(self, 'convert_to_cm_sec', False):
            self.conversion_factor = float(self.pixel_to_cm) / float(self.frame_rate)
        else:
            self.conversion_factor = 1

    ## Loading functions
    def load_for_gui(self, variables):
        '''Loads experimental and detections variables to the detector object for GUI
        ----
        Inputs:
          variables (list): List of variables found in the configuration file, order is irrelevant
        ----
        Returns:
          None -- variables are saved to the detector object'''
        if self.debug:
            print('detector.load_for_gui')
        self.config = None
        self.path_project = None

        ## Exit program if no variables are passed
        if variables is None:
            self._fail('\n\nExiting program. No variable list loaded')

        ## Pass imported variables to the detector object
        if self.debug:
            print('detector.load_for_gui: --------variables--------')
        for item in variables:
            if self.debug:
                print('detector.load_for_gui:', item)
            parsed = parse_config_line(str(item))
            if parsed is not None:
                key, val = parsed
                setattr(self, key, val)
            elif str(item).strip() and not str(item).strip().startswith('#'):
                print('detector.load_for_gui: !! Could not import ( %s )' % item)
        ## Timing mode ('per_vial' default | 'half_to_top' T50 | 'fixed_sec' fixed N seconds)
        tm = str(getattr(self, 'timing_mode', 'per_vial') or 'per_vial').strip().lower()
        if tm in ('half_to_top', 't50', 'first_to_top', 'half'):
            self.timing_mode = 'half_to_top'
        elif tm in ('fixed_sec', 'fixed', 'fixed_time'):
            self.timing_mode = 'fixed_sec'
        else:
            self.timing_mode = 'per_vial'
        try:
            fds = float(getattr(self, 'fixed_duration_sec', 5.0))
            self.fixed_duration_sec = fds if fds > 0.2 else 5.0
        except Exception:
            self.fixed_duration_sec = 5.0

        self._update_conversion_factor()
        return

    def load_for_main(self, config_file=None):
        '''Loads experimental and detections variables to the detector object for command
        line interface.
        ----
        Inputs:
          config_file (str): Path to configuration (.cfg) file
        ----
        Returns:
          None -- variables are saved to the detector object'''
        if self.debug:
            print('detector.load_for_main')

        ## Read in lines from configuration (.cfg) file
        try:
            with open(config_file, 'r', encoding='utf-8') as f:
                variables = f.readlines()

            ## Filter, format, and import variables to detector object
            if self.debug:
                print('detector.load_for_main:  --------variables--------')
            for raw in variables:
                item = raw.strip()
                if not item or item.startswith('#'):
                    continue
                if self.debug:
                    print('detector.load_for_main:', item)
                parsed = parse_config_line(item)
                if parsed is not None:
                    key, val = parsed
                    setattr(self, key, val)
                else:
                    print('detector.load_for_main: !! Could not import ( %s )' % item)
            self._update_conversion_factor()
            return
        except Exception as exc:
            self._fail(
                '\n\nExiting program. Could not read in file.cfg (%s) -- likely a formatting issue' % exc
            )

    ## Checking video path is valid
    def check_video(self, video_file=None):
        '''Checking video path is valid, exiting if not.
        Input:
          video_file (str): Video file path
        ----
        Returns:
          video_file (str): Video file path'''
        if self.debug:
            print('detector.check_video...', end='')

        ## Check if file path is valid, exit if not
        if video_file and os.path.isfile(video_file):
            return video_file
        else:
            self._fail('\n\nExiting program. Invalid path to video file: %s' % video_file)

    ## Specifying variables
    def specify_paths_details(self, video_file):
        '''Takes in the video file and other imported variables and parses them as needed.
        ----
        Inputs:
          video_file (str): Video file path
        ----
        Returns:
          None -- Passes parsed variables back to detector object
        '''
        if self.debug:
            print('detector.specify_paths_details')

        ## Set file and path names (supports any extension length and multi-dot names)
        folder, basename = os.path.split(video_file)
        self.name, _ = os.path.splitext(basename)
        self.name_nosuffix, _ = os.path.splitext(video_file)

        ## Defining final file names and destinations
        file_names = ['data', 'filtered', 'diagnostic', 'slope']
        file_suffixes = ['.raw.csv', '.filtered.csv', '.diagnostic.png', '.slopes.csv']
        for item, jtem in zip(file_names, file_suffixes):
            file_path = self.name_nosuffix + jtem
            if self.debug:
                print('detector.specify_paths_details: self.path_%s=%r' % (item, file_path))
            setattr(self, 'path_' + item, file_path)

        ## Project folder specific paths
        if self.path_project is None:
            self.path_project = os.path.join(folder, self.name + '.cfg')

        ## Extracting file details and naming individual vials
        self.file_details = dict(zip(str(self.naming_convention).split('_'), self.name.split('_')))
        self.experiment_details = self.name.split('_')
        self.vial_ID = self.experiment_details[:int(self.vial_id_vars)]

        ## Creating a list of colors for plotting
        self.color_list = [self.vial_color_map(i) for i in np.linspace(0, 1, int(self.vials))]
        return

    ## Checking to make sure variables are entered properly
    def check_variable_formats(self):
        '''Checks to make sure at least some of the variables input formatted properly'''
        if self.debug:
            print('detector.check_variable_formats')

        ## Normalize numeric types
        for attr in ('x', 'y', 'w', 'h', 'check_frame', 'blank_0', 'blank_n',
                     'crop_0', 'crop_n', 'diameter', 'vials', 'window', 'vial_id_vars'):
            if hasattr(self, attr):
                setattr(self, attr, int(float(getattr(self, attr))))
        for attr in ('minmass', 'maxsize', 'ecc_low', 'ecc_high', 'pixel_to_cm',
                     'frame_rate', 'outlier_TB', 'outlier_LR'):
            if hasattr(self, attr):
                setattr(self, attr, float(getattr(self, attr)))

        ## Vial number
        if self.vials < 1:
            print('!! Issue with vials: now = 1')
            self.vials = 1

        ## Spot diameter must be odd number >= 3
        if self.diameter < 3:
            self.diameter = 3
        if self.diameter % 2 == 0:
            print('!! Issue with diameter: was %s, now %s' % (self.diameter, self.diameter + 1))
            self.diameter += 1

        ## Frame rate must be greater than 0
        if self.frame_rate <= 0:
            print('!! Issue with frame_rate: was %s, now 1' % self.frame_rate)
            self.frame_rate = 1

        ## Clamp crop/blank/check_frame if video is already loaded
        n_frames = getattr(self, 'n_frames', None)
        if n_frames is not None and n_frames > 0:
            if self.crop_0 < 0:
                self.crop_0 = 0
            if self.crop_n > n_frames or self.crop_n <= self.crop_0:
                self.crop_n = n_frames

        ## Background blank cannot be outside cropped range
        if self.blank_0 < self.crop_0:
            self.blank_0 = self.crop_0
        if self.blank_n > self.crop_n:
            self.blank_n = self.crop_n

        ## Window size vs. frames to test
        span = self.crop_n - self.crop_0
        if span > 1 and span <= self.window:
            self.window = max(2, int(span * 0.8))

        ## Check frame is still valid
        if self.check_frame < self.crop_0:
            self.check_frame = self.crop_0
        if self.check_frame >= self.crop_n and self.crop_n > 0:
            self.check_frame = self.crop_n - 1

        ## Timing mode ('per_vial' default | 'half_to_top' T50 | 'fixed_sec' fixed N seconds)
        tm = str(getattr(self, 'timing_mode', 'per_vial') or 'per_vial').strip().lower()
        if tm in ('half_to_top', 't50', 'first_to_top', 'half'):
            self.timing_mode = 'half_to_top'
        elif tm in ('fixed_sec', 'fixed', 'fixed_time'):
            self.timing_mode = 'fixed_sec'
        else:
            self.timing_mode = 'per_vial'
        try:
            fds = float(getattr(self, 'fixed_duration_sec', 5.0))
            self.fixed_duration_sec = fds if fds > 0.2 else 5.0
        except Exception:
            self.fixed_duration_sec = 5.0

        self._update_conversion_factor()
        return

    ## Video processing functions
    def _decode_with_opencv(self, file):
        """Decode video via OpenCV directly into a (N, H, W) uint8 grayscale stack + frame 0 RGB."""
        if cv2 is None:
            return None
        cap = cv2.VideoCapture(file)
        if not cap.isOpened():
            cap.release()
            return None

        fps = cap.get(cv2.CAP_PROP_FPS)
        if fps and 1.0 <= fps <= 240.0:
            self.frame_rate_detected = round(fps)

        frames = []
        first_rgb = None
        try:
            while True:
                ret, frame = cap.read()
                if not ret:
                    break
                if first_rgb is None:
                    first_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                frames.append(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
        finally:
            cap.release()

        if not frames:
            return None

        self.first_frame_rgb = first_rgb
        stack = np.asarray(frames, dtype=np.uint8)
        self.n_frames, self.height, self.width = stack.shape
        return stack

    def _decode_with_ffmpeg(self, file, **kwargs):
        """Fallback video decoder using ffmpeg subprocess (supports bundled imageio-ffmpeg)."""
        creationflags = sp.CREATE_NO_WINDOW if os.name == 'nt' else 0
        ffmpeg_exe = _find_ffmpeg_binary()

        # Probe dimensions via ffmpeg-python (ffprobe) or OpenCV metadata
        width = height = None
        if ffmpeg is not None:
            try:
                probe = ffmpeg.probe(file)
                video_info = next(x for x in probe['streams'] if x['codec_type'] == 'video')
                width = int(video_info['width'])
                height = int(video_info['height'])
            except Exception:
                pass

        if (width is None or height is None) and ffmpeg_exe:
            # Parse video dimensions from `ffmpeg -i <file>` stderr
            import re
            proc = sp.run(
                [ffmpeg_exe, '-i', file],
                stdout=sp.PIPE, stderr=sp.PIPE,
                creationflags=creationflags,
            )
            stderr_txt = proc.stderr.decode('utf-8', errors='ignore')
            m = re.search(r'Video:.*?,\s*(\d{2,5})x(\d{2,5})', stderr_txt)
            if m:
                width, height = int(m.group(1)), int(m.group(2))

        if width is None or height is None:
            self._fail(
                '!! Could not read %s into FreeClimber. Likely unsupported video file or FFmpeg not installed.' % file
            )

        self.width = width
        self.height = height

        cmd = [
            ffmpeg_exe or 'ffmpeg',
            '-loglevel', kwargs.get('loglevel', 'panic'),
            '-i', file,
            '-f', 'rawvideo',
            '-pix_fmt', 'gray',
            'pipe:1',
        ]
        proc = sp.run(cmd, stdout=sp.PIPE, stderr=sp.PIPE, creationflags=creationflags)
        out = proc.stdout
        frame_bytes = self.height * self.width
        if not out or len(out) < frame_bytes:
            self._fail('!! Could not decode video file to an array: %s' % proc.stderr.decode('utf-8', errors='ignore'))

        self.n_frames = len(out) // frame_bytes
        image_stack = np.frombuffer(out[:self.n_frames * frame_bytes], np.uint8).reshape(
            (self.n_frames, self.height, self.width)
        ).copy()
        self.first_frame_rgb = None
        return image_stack

    def video_to_array(self, file, **kwargs):
        '''Converts video into an nd-array using OpenCV (fast, zero-setup) with FFmpeg fallback.
        ----
        Inputs:
          file (str): Path to video file
          kwargs: Optional arguments passed to fallback ffmpeg decoder.
        ----
        Returns:
          image_stack (nd-array): (N, H, W) uint8 grayscale array of the video
        '''
        if self.debug:
            print('detector.video_to_array')

        stack = self._decode_with_opencv(file)
        if stack is not None:
            return stack

        return self._decode_with_ffmpeg(file, **kwargs)

    def get_preview_frame_rgb(self, frame_idx=0):
        """Return an (H, W, 3) uint8 RGB frame for fast live preview scrubbing."""
        if self.image_stack is None or len(self.image_stack) == 0:
            return None
        idx = max(0, min(int(frame_idx), len(self.image_stack) - 1))
        if idx == 0 and self.first_frame_rgb is not None:
            return self.first_frame_rgb
        frame = self.image_stack[idx]
        if frame.ndim == 2:
            if cv2 is not None:
                return cv2.cvtColor(frame, cv2.COLOR_GRAY2RGB)
            return np.repeat(frame[:, :, np.newaxis], 3, axis=2)
        return frame

    def auto_detect_vials(self, vial_width_cm=2.5, vial_height_cm=None, crop_0=None, crop_n=None):
        """Automatically detect active vials, individual bounding boxes, ROI, and pixel_to_cm calibration.

        Pipeline:
          1. Sample up to 80 frames in [crop_0, crop_n) and build an exact median background `bg`.
          2. Remove per-frame horizontal rolling-shutter flicker bands (`raw - row_median`) and
             automatically reject hand-tapping / camera-shake frames.
          3. Compute a robust fly-scale high-pass motion map across steady frames to locate the
             vertical climbing zone [y0, y1] and active horizontal span [x0_act, x1_act].
          4. Build a vertical glass-wall profile (`|Sobel-X| + dark-wall dip`) on clean `bg[y0:y1]`.
          5. Use periodic glass-wall comb matching (for tightly packed multi-vial racks) with
             active-fly filtering, or fall back to motion-segment + wall-valley splitting for
             sparse / single-vial layouts.
          6. Calibrate `pixel_to_cm` from median outer glass width (`vial_width_cm`, default 2.5 cm).
        """
        if self.image_stack is None or len(self.image_stack) < 2:
            raise RuntimeError("No video frames loaded for auto-detection.")

        n_total, H, W = self.image_stack.shape[:3]
        c0 = 0 if crop_0 is None else max(0, min(int(crop_0), n_total - 2))
        cn = n_total if crop_n is None else max(c0 + 2, min(int(crop_n), n_total))
        sub_stack = self.image_stack[c0:cn]
        if sub_stack.ndim == 4:
            sub_stack = np.tensordot(
                sub_stack, np.array([0.2989, 0.5870, 0.1140], dtype=np.float32), axes=([-1], [0])
            ).astype(np.uint8)

        # 1. Detect the main steady climbing segment [seg_start, seg_end] inside sub_stack
        #    (automatically skips pre-tap rack repositioning / hand tapping and post-assay hand reach-in)
        n_span = sub_stack.shape[0]
        n_probe = min(100, n_span)
        probe_idx = np.linspace(0, n_span - 1, n_probe, dtype=int)
        probe_sub = sub_stack[probe_idx]

        step_frac = np.zeros(len(probe_sub), dtype=np.float32)
        for i_p in range(1, len(probe_sub)):
            raw_s = probe_sub[i_p].astype(np.float32) - probe_sub[i_p - 1].astype(np.float32)
            corr_s = raw_s - np.median(raw_s, axis=1, keepdims=True)
            step_frac[i_p] = float(np.mean(np.abs(corr_s) > 25.0))

        med_s = float(np.median(step_frac[1:])) if len(probe_sub) > 1 else 0.0
        thr_s = max(med_s * 3.5, med_s + 0.025, 0.035)
        stable = step_frac <= thr_s
        stable[0] = True

        runs = []
        r_i = 0
        while r_i < len(probe_sub):
            if stable[r_i]:
                r_j = r_i
                while r_j < len(probe_sub) and stable[r_j]:
                    r_j += 1
                runs.append((r_i, r_j - 1))
                r_i = r_j
            else:
                r_i += 1

        seg_start = 0
        seg_end = n_span - 1
        has_pre_tap = False
        has_post_disturb = False
        if runs:
            best_a, best_b = max(runs, key=lambda r: r[1] - r[0])
            ref_sub = probe_sub[best_a:best_b + 1]
            bg_ref = np.partition(ref_sub, len(ref_sub) // 2, axis=0)[len(ref_sub) // 2].astype(np.float32)

            bg_frac = np.empty(len(probe_sub), dtype=np.float32)
            for k_p, fp in enumerate(probe_sub):
                raw_b = bg_ref - fp.astype(np.float32)
                corr_b = raw_b - np.median(raw_b, axis=1, keepdims=True)
                bg_frac[k_p] = float(np.mean(np.abs(corr_b) > 25.0))

            med_bg = float(np.median(bg_frac[best_a:best_b + 1]))
            thr_bg = max(med_bg * 3.5, med_bg + 0.025, 0.035)
            match = bg_frac <= thr_bg
            while best_a > 0 and match[best_a - 1]:
                best_a -= 1
            while best_a < best_b and not match[best_a]:
                best_a += 1
            while best_b < len(probe_sub) - 1 and match[best_b + 1]:
                best_b += 1

            has_pre_tap = best_a > max(1, int(0.03 * len(probe_sub)))
            has_post_disturb = best_b < (len(probe_sub) - 1 - max(2, int(0.04 * len(probe_sub))))
            if has_pre_tap:
                best_a = min(best_b, best_a + 1)
                seg_start = int(probe_idx[best_a])
            if has_post_disturb:
                seg_end = int(probe_idx[best_b])

        steady_stack = sub_stack[seg_start:max(seg_start + 2, seg_end + 1)]

        # 2. Sample up to 80 frames strictly inside the steady experiment segment for exact median bg
        n_st = steady_stack.shape[0]
        n_samp = min(80, n_st)
        idx = np.linspace(0, n_st - 1, n_samp, dtype=int)
        sub = steady_stack[idx]
        bg = np.partition(sub, len(idx) // 2, axis=0)[len(idx) // 2].astype(np.float32)

        # 3. Per-frame horizontal flicker removal (50/60Hz rolling-shutter banding) + residual shake rejection
        diffs_norm = []
        change_fracs = np.empty(len(sub), dtype=np.float32)
        for i_f, f in enumerate(sub):
            raw = bg - f.astype(np.float32)
            corr = raw - np.median(raw, axis=1, keepdims=True)
            diffs_norm.append(corr)
            change_fracs[i_f] = float(np.mean(np.abs(corr) > 22.0))

        med_frac = float(np.median(change_fracs))
        steady_thresh = max(med_frac * 2.5, med_frac + 0.015, 0.025)
        steady_idx = np.where(change_fracs <= steady_thresh)[0]
        if len(steady_idx) < max(8, len(sub) // 4):
            steady_idx = np.argsort(change_fracs)[:max(8, int(len(sub) * 0.6))]

        # On very long recordings (>400 steady frames, e.g. 50-70s double-vial clips), add a few extra
        # early-climb frames to the motion map so fast initial upward climbing from the bottom isn't undersampled.
        extra_frames = []
        extra_diffs = []
        if n_st > 400:
            seen_idx = set(int(i) for i in idx)
            early_cand = np.linspace(0, min(n_st - 1, 240), 16, dtype=int)
            for ei in early_cand:
                ei_i = int(ei)
                if ei_i in seen_idx:
                    continue
                seen_idx.add(ei_i)
                ef = steady_stack[ei_i]
                raw_e = bg - ef.astype(np.float32)
                corr_e = raw_e - np.median(raw_e, axis=1, keepdims=True)
                if float(np.mean(np.abs(corr_e) > 22.0)) <= steady_thresh:
                    extra_frames.append(ef)
                    extra_diffs.append(corr_e)

        # 3. Robust per-frame fly-scale high-pass motion map with large-dark-object (black glove / sleeve) suppression
        bg_bright = float(np.percentile(bg, 75))
        use_dark_mask = bg_bright >= 65.0
        dark_thr = bg_bright * 0.50
        open_sz = max(13, int(round(min(H, W) / 48.0))) | 1
        dil_bg_sz = max(15, int(round(min(H, W) / 38.0))) | 1
        dil_f_sz = max(13, int(round(min(H, W) / 48.0))) | 1

        dark_bg_mask = np.zeros((H, W), dtype=bool)
        if use_dark_mask:
            if cv2 is not None:
                k_open = np.ones((open_sz, open_sz), dtype=np.uint8)
                k_dil_bg = np.ones((dil_bg_sz, dil_bg_sz), dtype=np.uint8)
                k_dil_f = np.ones((dil_f_sz, dil_f_sz), dtype=np.uint8)
                k_erode3 = np.ones((3, 3), dtype=np.uint8)
                ld_bg = cv2.morphologyEx((bg < dark_thr).astype(np.uint8), cv2.MORPH_OPEN, k_open)
                if ld_bg.any():
                    dark_bg_mask = cv2.dilate(ld_bg, k_dil_bg) > 0
            else:
                st_open = np.ones((open_sz, open_sz), dtype=bool)
                st_dil_bg = np.ones((dil_bg_sz, dil_bg_sz), dtype=bool)
                st_dil_f = np.ones((dil_f_sz, dil_f_sz), dtype=bool)
                ld_bg = binary_opening(bg < dark_thr, structure=st_open)
                if ld_bg.any():
                    dark_bg_mask = binary_dilation(ld_bg, structure=st_dil_bg)
        elif cv2 is not None:
            k_erode3 = np.ones((3, 3), dtype=np.uint8)

        box_sz = max(13, int(round(min(H, W) / 38.0))) | 1
        hp_max = np.zeros((H, W), dtype=np.float32)
        motion_pairs = [(sub[int(si)], diffs_norm[int(si)]) for si in steady_idx]
        if extra_frames:
            motion_pairs.extend(zip(extra_frames, extra_diffs))
        for f, d_corr in motion_pairs:
            pos = np.clip(d_corr, 0.0, 255.0)
            if cv2 is not None:
                hp = np.clip(pos - cv2.blur(pos, (box_sz, box_sz)), 0.0, 255.0)
                hp_e = cv2.erode(hp, k_erode3)
                if use_dark_mask:
                    ld_f = cv2.morphologyEx((f < dark_thr).astype(np.uint8), cv2.MORPH_OPEN, k_open)
                    if ld_f.any():
                        dfm = cv2.dilate(ld_f, k_dil_f) > 0
                        hp_e[dfm | dark_bg_mask] = 0.0
                    else:
                        hp_e[dark_bg_mask] = 0.0
            else:
                hp = np.clip(pos - uniform_filter(pos, size=box_sz), 0.0, 255.0)
                hp_e = grey_erosion(hp, size=(3, 3))
                if use_dark_mask:
                    ld_f = binary_opening(f < dark_thr, structure=st_open)
                    if ld_f.any():
                        dfm = binary_dilation(ld_f, structure=st_dil_f)
                        hp_e[dfm | dark_bg_mask] = 0.0
                    else:
                        hp_e[dark_bg_mask] = 0.0
            np.maximum(hp_max, hp_e, out=hp_max)

        valid_px = ~dark_bg_mask
        use_clean = use_dark_mask and int(valid_px.sum()) > int(0.15 * H * W)
        hp_eval = hp_max[valid_px] if use_clean else hp_max.ravel()
        noise_floor = float(np.percentile(hp_eval, 75))
        peak_val = float(np.percentile(hp_eval, 99.7))
        if peak_val - noise_floor < 5.0 and use_clean:
            use_clean = False
            dark_bg_mask[:] = False
            noise_floor = float(np.percentile(hp_max, 75))
            peak_val = float(np.percentile(hp_max, 99.7))
        if peak_val - noise_floor < 5.0:
            raise RuntimeError("No moving flies detected in the selected clip range.")
        thr = max(10.0, noise_floor + 0.22 * (peak_val - noise_floor))
        motion_mask = hp_max > thr
        if int(motion_mask.sum()) < 20:
            motion_mask = hp_max > max(8.0, noise_floor + 0.16 * (peak_val - noise_floor))

        # 4. Vertical climbing band [y0, y1] (merges upper+lower halves across middle coupler rack in double-vial setups!)
        y_prof = uniform_filter1d(motion_mask.sum(axis=1).astype(np.float32), size=max(7, H // 45))
        if float(y_prof.max()) <= 0:
            raise RuntimeError("No moving flies detected in the selected clip range.")
        y_active = np.where(y_prof > max(1.5, float(y_prof.max()) * 0.07))[0]
        if len(y_active) < 10:
            raise RuntimeError("Moving region too small to identify vials.")
        y_splits = np.where(np.diff(y_active) > max(18, H // 20))[0] + 1
        y_runs = np.split(y_active, y_splits)
        run_energies = [float(y_prof[r].sum()) for r in y_runs]
        best_r_idx = int(np.argmax(run_energies))
        max_e = run_energies[best_r_idx]
        best_x_mask = motion_mask[y_runs[best_r_idx], :].sum(axis=0) > 0
        best_x_cnt = max(1, int(best_x_mask.sum()))
        sig_runs = [y_runs[best_r_idx]]
        for idx_r, (r, e) in enumerate(zip(y_runs, run_energies)):
            if idx_r == best_r_idx:
                continue
            if e >= max_e * 0.04:
                gap_v = min(
                    abs(int(r[0]) - int(y_runs[best_r_idx][-1])),
                    abs(int(y_runs[best_r_idx][0]) - int(r[-1])),
                )
                r_x_mask = motion_mask[r, :].sum(axis=0) > 0
                r_x_cnt = max(1, int(r_x_mask.sum()))
                x_overlap = float((best_x_mask & r_x_mask).sum()) / float(min(best_x_cnt, r_x_cnt))
                if gap_v <= int(H * 0.34) and x_overlap >= 0.35:
                    sig_runs.append(r)

        is_double_vial = len(sig_runs) >= 2
        upper_run_y = (int(min(r[0] for r in sig_runs)), int(min(r[-1] for r in sig_runs))) if is_double_vial else None
        y0 = max(0, int(min(r[0] for r in sig_runs)) - 6)
        y1 = min(H - 1, int(max(r[-1] for r in sig_runs)) + 6)
        roi_h = max(1, y1 - y0)

        x_raw = motion_mask[y0:y1, :].sum(axis=0).astype(np.float32)
        x_prof = uniform_filter1d(x_raw, size=max(5, W // 120))
        x_active = np.where(x_prof > max(0.8, float(x_prof.max()) * 0.04))[0]
        if len(x_active) < 10:
            raise RuntimeError("Could not separate vial columns from motion profile.")
        x0_act, x1_act = int(x_active[0]), int(x_active[-1])
        span_w = max(1, x1_act - x0_act)

        # 5. Perspective-aware full-height vertical glass-wall profile on clean median background bg[y0:y1, :]
        #    Estimates global camera perspective tilt (top wider/narrower than bottom, or slight roll) so
        #    vial boxes automatically adapt into trapezoids when the camera is angled!
        s_lo = max(0, x0_act - 20)
        s_hi = min(W, x1_act + 20)

        def _band_wall(sub_band):
            if cv2 is not None:
                gx_h = np.abs(cv2.Sobel(sub_band, cv2.CV_32F, 1, 0, ksize=3))
            else:
                gx_h = np.abs(np.diff(sub_band, axis=1, prepend=sub_band[:, :1]))
            ex = np.mean(gx_h, axis=0)
            bs = uniform_filter1d(sub_band, size=max(15, W // 36), axis=1)
            dx = np.mean(np.clip(bs - sub_band, 0.0, 255.0), axis=0)
            en = ex / (float(np.percentile(ex[s_lo:s_hi], 95)) + 1e-6)
            dn = dx / (float(np.percentile(dx[s_lo:s_hi], 95)) + 1e-6)
            return uniform_filter1d(np.clip(en + 0.7 * dn, 0.0, None), size=3)

        band_h = max(12, int(round(roi_h * 0.36)))
        wall_top = _band_wall(bg[y0:min(y1, y0 + band_h), :])
        wall_bot = _band_wall(bg[max(y0, y1 - band_h):y1, :])
        wall_full = _band_wall(bg[y0:y1, :])

        # 5b. Estimate 2-parameter linear perspective mapping from top-band center (y0 + 0.18*roi_h)
        #     to bottom-band center (y1 - 0.18*roi_h): x_bot(x) = p_xc + p_scale * (x - p_xc) + p_shift
        p_xc = 0.5 * (s_lo + s_hi)
        p_scale, p_shift = 1.0, 0.0
        xs_all = np.arange(W, dtype=np.float64)
        xs_roi = np.arange(s_lo, s_hi, dtype=np.float64)
        if len(xs_roi) >= 40 and roi_h >= 40:
            wt_s = wall_top[s_lo:s_hi].astype(np.float64)
            wt_n = wt_s - wt_s.mean()
            wt_norm = float(np.linalg.norm(wt_n))
            if wt_norm > 1e-6:
                half_span = max(1.0, 0.5 * (s_hi - s_lo))
                max_edge_dx = max(24.0, min(60.0, 0.13 * roi_h))

                def _eval_warp(sc, sh):
                    xb = p_xc + sc * (xs_roi - p_xc) + sh
                    wb_w = np.interp(xb, xs_all, wall_bot, left=0.0, right=0.0)
                    wb_n = wb_w - wb_w.mean()
                    bn = float(np.linalg.norm(wb_n))
                    return float(np.dot(wt_n, wb_n) / (wt_norm * bn)) if bn > 1e-6 else -1.0

                corr_id = _eval_warp(1.0, 0.0)
                best_c, best_s, best_d = corr_id, 1.0, 0.0
                for sc_t in np.linspace(0.88, 1.12, 25):
                    s_edge = abs(sc_t - 1.0) * half_span
                    if s_edge > max_edge_dx:
                        continue
                    for sh_t in np.linspace(-18.0, 18.0, 19):
                        if s_edge + abs(sh_t) > max_edge_dx:
                            continue
                        cc = _eval_warp(float(sc_t), float(sh_t))
                        if cc > best_c:
                            best_c, best_s, best_d = cc, float(sc_t), float(sh_t)
                # Fine refinement around best coarse warp
                for sc_t in np.linspace(max(0.88, best_s - 0.01), min(1.12, best_s + 0.01), 11):
                    s_edge = abs(sc_t - 1.0) * half_span
                    for sh_t in np.linspace(max(-18.0, best_d - 2.0), min(18.0, best_d + 2.0), 9):
                        if s_edge + abs(sh_t) > max_edge_dx:
                            continue
                        cc = _eval_warp(float(sc_t), float(sh_t))
                        if cc > best_c:
                            best_c, best_s, best_d = cc, float(sc_t), float(sh_t)

                # Extrapolated max corner shift across full ROI height (band centers are 0.64*roi_h apart)
                max_full_shift = (abs(best_s - 1.0) * half_span + abs(best_d)) / 0.64
                if best_c >= 0.42 and (best_c - corr_id) >= 0.03 and max_full_shift >= 4.0:
                    p_scale, p_shift = best_s, best_d

        has_perspective = (abs(p_scale - 1.0) > 1e-4 or abs(p_shift) > 0.25)
        if has_perspective:
            xb_all = p_xc + p_scale * (xs_all - p_xc) + p_shift
            wall_bot_aligned = np.interp(xb_all, xs_all, wall_bot, left=0.0, right=0.0).astype(np.float32)
            wall_geo = np.sqrt(np.clip(wall_top * wall_bot_aligned, 0.0, None))
            wall = 0.40 * 0.5 * (wall_top + wall_bot_aligned) + 0.60 * wall_geo
        else:
            wall_geo = np.sqrt(np.clip(wall_top * wall_bot, 0.0, None))
            wall = 0.35 * wall_full + 0.65 * wall_geo

        def _map_tb_to_top_bot(x_tb):
            """Extrapolate a top-band coordinate x_tb (at y0 + 0.18*roi_h) to exact (x_at_y0, x_at_y1)."""
            if not has_perspective:
                xv = float(max(0, min(W - 1, x_tb)))
                return xv, xv
            x_bb = p_xc + p_scale * (float(x_tb) - p_xc) + p_shift
            dx_full = (x_bb - float(x_tb)) / 0.64
            x_y0 = max(0.0, min(float(W - 1), float(x_tb) - 0.18 * dx_full))
            x_y1 = max(0.0, min(float(W - 1), x_bb + 0.18 * dx_full))
            return x_y0, x_y1

        # Precompute row-wise cumulative sums for O(roi_h) exact trapezoid motion & dark-mask integration
        mm_roi_cs = np.pad(np.cumsum(motion_mask[y0:y1, :], axis=1, dtype=np.int32), ((0, 0), (1, 0)))
        dk_roi_cs = (
            np.pad(np.cumsum(dark_bg_mask[y0:y1, :], axis=1, dtype=np.int32), ((0, 0), (1, 0)))
            if use_clean else None
        )
        row_idx_all = np.arange(roi_h, dtype=np.intp)
        row_alpha_all = row_idx_all.astype(np.float64) / float(max(1, roi_h - 1))

        def _trap_sum(cs_mat, xl_tb, xr_tb, y_sub0=0, y_sub1=None):
            if y_sub1 is None:
                y_sub1 = roi_h
            y_sub0 = max(0, min(roi_h, int(y_sub0)))
            y_sub1 = max(y_sub0, min(roi_h, int(y_sub1)))
            if y_sub1 <= y_sub0:
                return 0.0, 1.0
            xl_t, xl_b = _map_tb_to_top_bot(xl_tb)
            xr_t, xr_b = _map_tb_to_top_bot(xr_tb)
            al = row_alpha_all[y_sub0:y_sub1]
            ri = row_idx_all[y_sub0:y_sub1]
            xl_r = np.clip(np.round(xl_t + al * (xl_b - xl_t)).astype(np.intp), 0, W)
            xr_r = np.clip(np.round(xr_t + al * (xr_b - xr_t)).astype(np.intp), 0, W)
            s_val = float(np.maximum(0, cs_mat[ri, xr_r] - cs_mat[ri, xl_r]).sum())
            area = float(np.maximum(1, xr_r - xl_r).sum())
            return s_val, area

        v_w_cm = max(0.5, float(vial_width_cm))
        # Height-agnostic width bounds: supports both standard single vials and stacked 2x double-vials
        min_vial_w = max(24, int(round(min(roi_h / 9.5, W / 24.0))))
        max_vial_w = min(W // 2, max(min_vial_w * 2, int(round(roi_h / 1.4))))

        # 6A. Periodic glass-wall comb matching (ideal for tightly-packed multi-vial racks)
        boxes = []
        if span_w >= min_vial_w * 2.2:
            roi_w_sig = wall[s_lo:s_hi] - float(np.mean(wall[s_lo:s_hi]))
            ac = np.correlate(roi_w_sig, roi_w_sig, mode='full')[len(roi_w_sig) - 1:]
            ac = ac / (float(ac[0]) + 1e-9)
            lag_lo = min_vial_w
            lag_hi = min(len(ac) - 1, int(round(max_vial_w * 1.65)))
            if lag_hi > lag_lo + 8:
                ac_pks, _ = find_peaks(ac[lag_lo:lag_hi], distance=max(10, lag_lo // 3), prominence=0.05)
                ac_pks = ac_pks + lag_lo
                if len(ac_pks) > 0:
                    best_pitch = int(ac_pks[np.argmax(ac[ac_pks])])
                    best_ac = float(ac[best_pitch])
                    # Prefer fundamental pitch over 2x harmonic if a strong half-lag peak exists
                    half_cands = [int(p) for p in ac_pks if abs(p - best_pitch * 0.5) <= max(6, best_pitch * 0.12)]
                    if half_cands:
                        hc = max(half_cands, key=lambda p: float(ac[p]))
                        if float(ac[hc]) >= best_ac * 0.72:
                            best_pitch = hc
                            best_ac = float(ac[hc])
                    if best_ac >= 0.255 and (span_w / best_pitch) >= 1.7:
                        w_lo = max(min_vial_w, int(round(best_pitch * 0.64)))
                        w_hi = min(best_pitch - 5, max_vial_w)
                        w_cumsum = np.concatenate([[0.0], np.cumsum(wall)])
                        wg_cumsum = np.concatenate([[0.0], np.cumsum(wall_geo)])

                        def _cs_mean(cs, a, b):
                            a = max(0, min(W - 1, a))
                            b = max(a + 1, min(W, b))
                            return float(cs[b] - cs[a]) / (b - a)

                        best_tot = -1e9
                        best_cfg = None
                        step_w = max(1, (w_hi - w_lo) // 26)
                        for w_try in range(w_lo, w_hi + 1, step_w):
                            in_pad = max(4, int(round(w_try * 0.08)))
                            for ph in range(0, best_pitch, 2):
                                k_min = int(np.floor((x0_act - ph - best_pitch * 0.45) / best_pitch))
                                k_max = int(np.ceil((x1_act - ph - w_try + best_pitch * 0.45) / best_pitch))
                                xs_l = [ph + k * best_pitch for k in range(k_min, k_max + 1)]
                                xs_l = [xl for xl in xs_l if xl >= 0 and xl + w_try < W]
                                if len(xs_l) < 2:
                                    continue
                                tot = 0.0
                                n_pos = 0
                                for xl in xs_l:
                                    xr = xl + w_try
                                    wl_v = _cs_mean(w_cumsum, xl - 2, xl + 3)
                                    wr_v = _cs_mean(w_cumsum, xr - 2, xr + 3)
                                    ia = xl + in_pad
                                    ib = xr - in_pad
                                    if ib > ia + 2:
                                        in_mean = _cs_mean(w_cumsum, ia, ib)
                                        in_max = float(wall[ia:ib].max())
                                    else:
                                        in_mean = _cs_mean(w_cumsum, xl + 3, xr - 3)
                                        in_max = in_mean
                                    # Penalize internal vertical walls so w_try never shifts to bridge wall(k)->wall(k+1)
                                    s = 0.5 * (wl_v + wr_v) - 0.65 * in_mean - 0.65 * in_max
                                    if min(wl_v, wr_v) > 0.22 and s > 0.05:
                                        tot += s
                                        n_pos += 1
                                if n_pos >= 2 and tot > best_tot:
                                    best_tot = tot
                                    best_cfg = (w_try, ph, xs_l)

                        if best_cfg is not None:
                            w_opt, _ph_opt, xs_l = best_cfg
                            cands = []
                            rim_pad = max(2, min(4, int(round((best_pitch - w_opt) * 0.18))))
                            in_m = max(4, int(round(w_opt * 0.13)))
                            for xl in xs_l:
                                xr = xl + w_opt
                                l0, l1 = max(0, xl - 5), min(W, xl + 5)
                                r0, r1 = max(0, xr - 4), min(W, xr + 6)
                                xl_s = l0 + int(np.argmax(wall[l0:l1])) if l1 > l0 else xl
                                xr_s = r0 + int(np.argmax(wall[r0:r1])) if r1 > r0 else xr
                                if xr_s - xl_s < min_vial_w * 0.8:
                                    xl_s, xr_s = xl, xr
                                # Evaluate full-height glass walls (and allow strong-fly override under uneven side lighting)
                                wl_g = _cs_mean(wg_cumsum, xl_s - 2, xl_s + 3)
                                wr_g = _cs_mean(wg_cumsum, xr_s - 2, xr_s + 3)
                                in_g = _cs_mean(wg_cumsum, xl_s + max(5, w_opt // 6), xr_s - max(5, w_opt // 6))
                                both_wall = min(wl_g, wr_g) - 0.45 * in_g
                                max_wall = max(wl_g, wr_g)
                                xl_p = max(0, xl_s - rim_pad)
                                xr_p = min(W - 1, xr_s + rim_pad)
                                # Measure fly activity strictly inside the clear glass trapezoid interior
                                ix0 = min(xr_s - 1, xl_s + in_m)
                                ix1 = max(ix0 + 1, xr_s - in_m)
                                act, _ = _trap_sum(mm_roi_cs, ix0, ix1)
                                if upper_run_y:
                                    up_act, _ = _trap_sum(mm_roi_cs, ix0, ix1, upper_run_y[0] - y0, upper_run_y[1] - y0)
                                else:
                                    up_act = act
                                if dk_roi_cs is not None and xr_s > xl_s:
                                    d_sum, d_area = _trap_sum(dk_roi_cs, xl_s, xr_s)
                                    dark_frac = d_sum / max(1.0, d_area)
                                else:
                                    dark_frac = 0.0
                                cands.append((int(xl_p), int(xr_p), both_wall, max_wall, act, up_act, dark_frac))

                            active_dfs = [c[6] for c in cands if c[4] > 20.0]
                            med_df = float(np.median(active_dfs)) if active_dfs else 0.0
                            df_thr = min(0.32, med_df + 0.22)
                            top_g = sorted([c[2] for c in cands if c[6] <= df_thr], reverse=True)
                            if not top_g:
                                top_g = sorted([c[2] for c in cands], reverse=True)
                            ref_g = float(np.median(top_g[:max(2, len(top_g) // 2)])) if top_g else 0.0
                            max_act = max((c[4] for c in cands if c[6] <= df_thr), default=0.0)
                            max_up = max((c[5] for c in cands if c[6] <= df_thr), default=0.0)
                            geo_thr = max(0.10, ref_g * 0.18)
                            act_thr = max(10.0, max_act * 0.04)
                            strong_act_thr = max(80.0, max_act * 0.22)
                            up_thr = max(5.0, max_up * 0.03) if is_double_vial else 0.0
                            kept = [
                                (a, b) for a, b, bw_sc, mw_sc, act, uact, dfrac in cands
                                if dfrac <= df_thr and uact >= up_thr and (
                                    (bw_sc >= geo_thr and act >= act_thr) or
                                    (mw_sc >= geo_thr and act >= strong_act_thr)
                                )
                            ]
                            if len(kept) >= 2:
                                boxes = kept

        # 6B. Fallback: Motion-segment + glass-wall/valley splitting + wall snapping
        if not boxes:
            sm_w = max(11, int(round(W * 0.012)), int(round(min_vial_w * 0.25)))
            smooth_x = uniform_filter1d(x_raw, size=sm_w)
            thr_x = max(1.0, float(smooth_x.max()) * 0.07)
            active = smooth_x > thr_x
            padded = np.concatenate([[False], active, [False]])
            starts = np.where(padded[1:] & ~padded[:-1])[0]
            ends = np.where(~padded[1:] & padded[:-1])[0]
            segs = [(int(s), int(e)) for s, e in zip(starts, ends) if (e - s) >= max(10, min_vial_w // 2)]

            gap_merge = max(12, int(round(W * 0.014)), min_vial_w // 4)
            merged = []
            for s, e in segs:
                if merged and (s - merged[-1][1]) < gap_merge:
                    merged[-1] = (merged[-1][0], e)
                else:
                    merged.append((s, e))

            split_segs = []
            if len(merged) >= 2:
                exp_mid = float(np.median([e - s for s, e in merged]))
            else:
                exp_mid = max(float(min_vial_w) * 1.3, roi_h / 3.5)
            for s, e in merged:
                sw = e - s
                if sw > exp_mid * 1.55:
                    sub_m = smooth_x[s:e]
                    sub_w = wall[s:e]
                    m_norm = sub_m / (float(sub_m.max()) + 1e-6)
                    w_norm = sub_w / (float(np.percentile(sub_w, 95)) + 1e-6)
                    split_sig = w_norm - 0.8 * m_norm
                    cuts, _ = find_peaks(
                        split_sig,
                        distance=max(16, int(round(min_vial_w * 0.85))),
                        prominence=0.25,
                    )
                    cuts = [c for c in cuts if c > min_vial_w * 0.6 and (sw - c) > min_vial_w * 0.6]
                    pts = [s] + [s + int(c) for c in cuts] + [e]
                    for a, b in zip(pts[:-1], pts[1:]):
                        if (b - a) >= max(12, min_vial_w * 0.5):
                            split_segs.append((a, b))
                else:
                    split_segs.append((s, e))

            for s, e in split_segs:
                pad_search = max(14, int(round((e - s) * 0.30)))
                l0, l1 = max(0, s - pad_search), min(W, s + max(8, (e - s) // 4))
                r0, r1 = max(0, e - max(8, (e - s) // 4)), min(W, e + pad_search)
                xl = l0 + int(np.argmax(wall[l0:l1])) if l1 > l0 else s
                xr = r0 + int(np.argmax(wall[r0:r1])) if r1 > r0 else e
                if xr > xl + 10:
                    boxes.append((int(xl), int(xr)))

            if len(boxes) > 1:
                ws0 = [xr - xl for xl, xr in boxes]
                med_w0 = float(np.median(ws0))
                acts0 = [_trap_sum(mm_roi_cs, xl, xr)[0] for xl, xr in boxes]
                med_act0 = float(np.median(acts0)) if acts0 else 0.0
                filtered = [
                    b for b, bw, a in zip(boxes, ws0, acts0)
                    if bw >= max(14, med_w0 * 0.45) and a >= med_act0 * 0.08
                ]
                if filtered:
                    boxes = filtered

        if not boxes:
            raise RuntimeError("Could not separate vial columns from motion profile.")

        # Convert top-band boxes into full-height perspective trapezoids (xl_top, xr_top, xl_bot, xr_bot)
        boxes.sort(key=lambda b: b[0])
        trap_boxes = []
        for xl_tb, xr_tb in boxes:
            xl_t, xl_b = _map_tb_to_top_bot(xl_tb)
            xr_t, xr_b = _map_tb_to_top_bot(xr_tb)
            trap_boxes.append([int(round(xl_t)), int(round(xr_t)), int(round(xl_b)), int(round(xr_b))])

        for i in range(len(trap_boxes) - 1):
            if trap_boxes[i][1] >= trap_boxes[i + 1][0]:
                mid_t = (trap_boxes[i][1] + trap_boxes[i + 1][0]) // 2
                trap_boxes[i][1] = mid_t
                trap_boxes[i + 1][0] = mid_t + 1
            if trap_boxes[i][3] >= trap_boxes[i + 1][2]:
                mid_b = (trap_boxes[i][3] + trap_boxes[i + 1][2]) // 2
                trap_boxes[i][3] = mid_b
                trap_boxes[i + 1][2] = mid_b + 1

        widths = [0.5 * ((b[1] - b[0]) + (b[3] - b[2])) for b in trap_boxes]
        med_w = float(np.median(widths)) if widths else 1.0
        px_per_cm = round(med_w / v_w_cm, 2)

        # Build clean enclosing ROI with small safe padding around outermost trapezoid corners
        margin_x = max(6, int(round(med_w * 0.08)))
        roi_x0 = max(0, min(min(b[0], b[2]) for b in trap_boxes) - margin_x)
        roi_x1 = min(W, max(max(b[1], b[3]) for b in trap_boxes) + margin_x)
        roi_w = max(10, roi_x1 - roi_x0)
        roi_h = max(10, y1 - y0)

        # 7. Pass-2 exact start/end refinement INSIDE the vial ROI only!
        #    Hands pulling away or entering at the left/right edges outside the vials are ignored;
        #    we start at the exact first frame where the vials themselves have landed and stopped moving.
        if has_pre_tap or has_post_disturb:
            bg_roi = bg[y0:y1, roi_x0:roi_x1]
            core_roi_sub = sub[:, y0:y1, roi_x0:roi_x1]
            core_fracs = np.empty(len(core_roi_sub), dtype=np.float32)
            for ci, cf in enumerate(core_roi_sub):
                raw_c = bg_roi - cf.astype(np.float32)
                corr_c = raw_c - np.median(raw_c, axis=1, keepdims=True)
                core_fracs[ci] = float(np.mean(np.abs(corr_c) > 25.0))
            med_roi = float(np.median(core_fracs))
            p95_roi = float(np.percentile(core_fracs, 95))
            thr_roi = max(p95_roi * 1.8, med_roi * 3.0, med_roi + 0.035, 0.055)

            if cv2 is not None:
                gx_ref = np.abs(cv2.Sobel(bg_roi, cv2.CV_32F, 1, 0, ksize=3)).mean(axis=0)
            else:
                gx_ref = np.abs(np.diff(bg_roi, axis=1, prepend=bg_roi[:, :1])).mean(axis=0)
            gx_ref_n = gx_ref - float(gx_ref.mean())
            gx_ref_norm = float(np.linalg.norm(gx_ref_n)) + 1e-6

            def _roi_frame_steady(local_fi):
                roi_f = sub_stack[local_fi, y0:y1, roi_x0:roi_x1].astype(np.float32)
                raw_r = bg_roi - roi_f
                corr_r = raw_r - np.median(raw_r, axis=1, keepdims=True)
                if float(np.mean(np.abs(corr_r) > 25.0)) > thr_roi:
                    return False
                if cv2 is not None:
                    gx_f = np.abs(cv2.Sobel(roi_f, cv2.CV_32F, 1, 0, ksize=3)).mean(axis=0)
                else:
                    gx_f = np.abs(np.diff(roi_f, axis=1, prepend=roi_f[:, :1])).mean(axis=0)
                gx_fn = gx_f - float(gx_f.mean())
                edge_corr = float(np.dot(gx_ref_n, gx_fn) / (gx_ref_norm * (float(np.linalg.norm(gx_fn)) + 1e-6)))
                return edge_corr >= 0.72

            # Walk backward to the exact frame where vials landed & became stationary
            ref_s = seg_start
            while ref_s > 0 and _roi_frame_steady(ref_s - 1):
                ref_s -= 1
            if ref_s > 0:
                ref_s = min(seg_start, ref_s + 2)  # tiny 2-frame (~66ms) anti-rebound buffer

            # Walk forward while vials remain stationary and unobstructed
            ref_e = seg_end
            while ref_e < n_span - 1 and _roi_frame_steady(ref_e + 1):
                ref_e += 1

            seg_start = ref_s
            seg_end = ref_e
            has_pre_tap = seg_start > 2
            has_post_disturb = seg_end < (n_span - 3)

        vial_boxes_rel = [
            [int(b[0] - roi_x0), int(b[1] - roi_x0), int(b[2] - roi_x0), int(b[3] - roi_x0)]
            for b in trap_boxes
        ]
        return {
            'vials': len(trap_boxes),
            'x': int(roi_x0),
            'y': int(y0),
            'w': int(roi_w),
            'h': int(roi_h),
            'vial_boxes_abs': [(int(b[0]), int(b[1]), int(b[2]), int(b[3])) for b in trap_boxes],
            'vial_boxes_rel': vial_boxes_rel,
            'has_perspective': bool(has_perspective),
            'median_vial_w_px': round(med_w, 1),
            'pixel_to_cm': px_per_cm,
            'visible_height_cm': round(roi_h / px_per_cm, 2) if px_per_cm > 0 else 0.0,
            'experiment_start_frame': int(c0 + seg_start),
            'experiment_end_frame': int(min(n_total, c0 + seg_end + 1)),
            'has_pre_tap': bool(has_pre_tap),
            'has_post_disturb': bool(has_post_disturb),
        }

    def crop_and_grayscale(self, video_array,
                           x=0, x_max=None,
                           y=0, y_max=None,
                           first_frame=None,
                           last_frame=None,
                           grayscale=True):
        '''Crops imported video array to region of interest and converts it to grayscale
        ----
        Inputs:
          video_array (nd-array): image_stack generated from video_to_array function
          x (int): left-most x-position
          x_max (int): right-most x-position
          y (int): lowest y-position
          y_max (int): highest y-position
          first_frame (int): first frame to include
          last_frame (int): last frame to include
          grayscale (bool): True to convert to gray, False to leave in color.
                                NOTE: Must be in grayscale for FreeClimber, option is
                                available for functionality beyond FreeClimber
        ----
        Returns:
          clean_stack (nd-array): Cropped and grayscaled (if indicated) video as nd-array'''
        if self.debug:
            print('detector.crop_and_grayscale')

        ## Conditionals for cropping frames and video length
        if first_frame is None:
            first_frame = self.crop_0
        if last_frame is None:
            last_frame = self.crop_n
        if y_max is None:
            y_max = video_array.shape[1]
        if x_max is None:
            x_max = video_array.shape[2]

        first_frame = max(0, int(first_frame))
        last_frame = min(video_array.shape[0], int(last_frame))
        y = max(0, int(y))
        y_max = min(video_array.shape[1], int(y_max))
        x = max(0, int(x))
        x_max = min(video_array.shape[2], int(x_max))

        if y_max <= y or x_max <= x:
            self._fail('!! Invalid ROI dimensions: x=%s..%s, y=%s..%s' % (x, x_max, y, y_max))

        if self.debug:
            print('detector.crop_and_grayscale: Cropping from frame %s to %s' % (first_frame, last_frame))

        if video_array.ndim == 3:
            ## Already grayscale uint8 — zero-copy view until needed!
            clean_stack = video_array[first_frame:last_frame, y:y_max, x:x_max]
        elif grayscale:
            if self.debug:
                print('detector.crop_and_grayscale: Converting to grayscale & cropping ROI to (%s x %s)' % (x_max - x, y_max - y))
            roi = video_array[first_frame:last_frame, y:y_max, x:x_max, :]
            weights = np.array([0.2989, 0.5870, 0.1140], dtype=np.float32)
            clean_stack = np.tensordot(roi, weights, axes=([-1], [0]))
        else:
            clean_stack = video_array[first_frame:last_frame, y:y_max, x:x_max, :]

        if self.debug:
            print('detector.crop_and_grayscale: Final video array dimensions:', clean_stack.shape)
        return clean_stack

    ## Subtract background
    def subtract_background(self, video_array=None):
        '''Generate a null background image and subtract that from each frame, with:
          1. Fast median background estimation (subsampled up to ~200 frames for long clips),
          2. Automatic rolling-shutter 50/60 Hz fluorescent banding removal (only when detected),
          3. Shift-tolerant morphological edge margin (+/-2 px horiz, +/-1 px vert) that silences
             glass-wall / rack-edge ghosting from tiny 1-2 px tube wobble without hurting real flies.
        ----
        Inputs:
          video_array (nd-array): clean_stack generated from crop_and_grayscale
        ----
        Returns:
          spot_stack (nd-array): Background-subtracted image stack (float32)
          background (array): Array containing the median pixel intensities for each x,y-coordinate'''
        if self.debug:
            print('detector.subtract_background')

        ## Map blank_0 / blank_n relative to the cropped stack
        first_frame = max(0, int(self.blank_0 - self.crop_0))
        last_frame = min(video_array.shape[0], int(self.blank_n - self.crop_0))
        if last_frame <= first_frame:
            first_frame, last_frame = 0, video_array.shape[0]

        sub = video_array[first_frame:last_frame]
        ## Subsample evenly up to ~200 frames for long clips (5x faster median, <0.5 gray-level difference)
        if sub.shape[0] > 200:
            step = max(1, sub.shape[0] // 200)
            sub = sub[::step]
        n = sub.shape[0]
        mid = n // 2

        ## Fast exact median via np.partition (stays in uint8/float32 instead of float64)
        if sub.dtype == np.uint8:
            if n % 2 == 1:
                bg_f32 = np.partition(sub, mid, axis=0)[mid].astype(np.float32)
            else:
                part = np.partition(sub, (mid - 1, mid), axis=0)
                bg_f32 = (part[mid - 1].astype(np.float32) + part[mid].astype(np.float32)) * 0.5
        else:
            if n % 2 == 1:
                bg_f32 = np.partition(sub, mid, axis=0)[mid].astype(np.float32)
            else:
                part = np.partition(sub, (mid - 1, mid), axis=0)
                bg_f32 = (part[mid - 1].astype(np.float32) + part[mid].astype(np.float32)) * 0.5

        background = bg_f32.astype(np.int32)
        if self.debug:
            print('detector.subtract_background: dimensions:', background.shape)

        ## Subtracting the null background image from each frame in-place (float32 saves 50% RAM)
        spot_stack = video_array.astype(np.float32)
        spot_stack -= bg_f32

        T, H, W = spot_stack.shape
        ## Step A: Automatic rolling-shutter 50/60 Hz horizontal banding removal
        ## Activates ONLY when row-median banding exceeds 1.5 gray levels (zero change on clean DC lighting!)
        if T >= 1 and W >= 16:
            col_step = max(1, W // 128)
            sub_cols = spot_stack[:, :, ::col_step]
            k_mid = sub_cols.shape[2] // 2
            s_idx = np.linspace(0, T - 1, min(15, T)).astype(int)
            sample_rm = np.partition(sub_cols[s_idx], k_mid, axis=2)[:, :, k_mid]
            flicker_strength = float(np.median(np.std(sample_rm, axis=1)))
            if flicker_strength > 1.5:
                chunk = 64
                for s0 in range(0, T, chunk):
                    s1 = min(T, s0 + chunk)
                    rm = np.partition(spot_stack[s0:s1, :, ::col_step], k_mid, axis=2)[:, :, k_mid:k_mid + 1]
                    spot_stack[s0:s1] -= rm

        ## Step B: Shift-tolerant morphological background margin (+/-2 px horiz for vertical glass walls,
        ## +/-1 px vert): silences static-edge ghosting when tubes or rack shift by 1-2 px while leaving
        ## real flies inside the uniform vial interior completely intact!
        if cv2 is not None and H >= 5 and W >= 5:
            kern = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 3))
            bg_min = cv2.erode(bg_f32, kern)
            bg_max = cv2.dilate(bg_f32, kern)
            margin_dark = (bg_f32 - bg_min).astype(np.float32)
            margin_bright = (bg_max - bg_f32).astype(np.float32)
            chunk = 64
            for s0 in range(0, T, chunk):
                s1 = min(T, s0 + chunk)
                d = spot_stack[s0:s1]
                spot_stack[s0:s1] = np.minimum(0.0, d + margin_dark) + np.maximum(0.0, d - margin_bright)

        return spot_stack, background

    ## Plots and views
    def _get_divider_top_bot(self):
        """Return (lines_top, lines_bot) arrays for drawing vertical or perspective-slanted vial dividers."""
        lt = getattr(self, 'bin_lines_top', None)
        lb = getattr(self, 'bin_lines_bot', None)
        if lt is not None and lb is not None and len(lt) == len(lb) and len(lt) > 0:
            return np.asarray(lt, dtype=np.float64), np.asarray(lb, dtype=np.float64)
        bl = np.asarray(getattr(self, 'bin_lines', []), dtype=np.float64)
        return bl, bl

    def _draw_dividers_mpl(self, ax, x_off=0.0, y_top=0.0, y_bot=None, color='w', alpha=0.8, linewidth=1.0, label=None):
        """Draw vertical or perspective-slanted vial boundary lines onto a matplotlib axis."""
        if y_bot is None:
            y_bot = float(self.h)
        lt, lb = self._get_divider_top_bot()
        for idx_l, (xt, xb) in enumerate(zip(lt, lb)):
            kw = {'label': label} if (label and idx_l == len(lt) - 1) else {}
            ax.plot([x_off + xt, x_off + xb], [y_top, y_bot], color=color, alpha=alpha, linewidth=linewidth, **kw)

    def _straighten_dots_x(self, xs, ys, vials):
        """Map trapezoid-slanted fly x coordinates cleanly into upright Dots-Only vial columns."""
        lt, lb = self._get_divider_top_bot()
        bl = np.asarray(getattr(self, 'bin_lines', []), dtype=np.float64)
        if len(xs) == 0 or len(lt) < 2 or len(bl) != len(lt) or np.allclose(lt, lb):
            return xs
        h_roi = float(max(1, self.h))
        alpha = np.clip(ys / h_roi, 0.0, 1.0)
        out_x = xs.astype(np.float64, copy=True)
        n_bins = len(lt) - 1
        for vi in range(1, n_bins + 1):
            m = (vials == vi)
            if not m.any():
                continue
            xl_y = lt[vi - 1] + alpha[m] * (lb[vi - 1] - lt[vi - 1])
            xr_y = lt[vi] + alpha[m] * (lb[vi] - lt[vi])
            denom = np.maximum(1.0, xr_y - xl_y)
            u = np.clip((xs[m] - xl_y) / denom, 0.02, 0.98)
            out_x[m] = bl[vi - 1] + u * (bl[vi] - bl[vi - 1])
        return out_x

    def view_ROI(self, image=None, border=True, x0=0, x1=None, y0=0, y1=None,
                 color='r', bin_lines=None, ax=None, **kwargs):
        '''Generates image of the first frame w/a rectangle for the region of interest'''
        if self.debug:
            print('detector.view_ROI')

        if image is None:
            image = self.first_frame_rgb if self.first_frame_rgb is not None else self.image_stack[0]

        target = ax if ax is not None else plt.gca()
        if image.ndim == 2:
            target.imshow(image, cmap=cm.Greys_r, **kwargs)
        else:
            target.imshow(image, **kwargs)

        if border:
            if x1 is None:
                x1 = image.shape[1]
            if y1 is None:
                y1 = image.shape[0]
            target.hlines(y0, x0, x1, color=color, alpha=.7)
            target.hlines(y1, x0, x1, color=color, alpha=.7)
            target.vlines(x0, y0, y1, color=color, alpha=.7)
            target.vlines(x1, y0, y1, color=color, alpha=.7, label='ROI')

        if getattr(self, 'trim_outliers', False) and hasattr(self, 'left_crop'):
            lc, rc, tc, bc = self.left_crop, self.right_crop, self.top_crop, self.bottom_crop
            target.vlines(x0 + lc, y0 + bc, y0 + tc, color='c', alpha=.7, linewidth=.5)
            target.vlines(x0 + rc, y0 + bc, y0 + tc, color='c', alpha=.7, linewidth=.5)
            target.hlines(y0 + bc, x0 + lc, x0 + rc, color='c', alpha=.7, linewidth=.5)
            target.hlines(y0 + tc, x0 + lc, x0 + rc, color='c', alpha=.7, linewidth=.5, label='Outlier trim')

        if bin_lines:
            self._draw_dividers_mpl(target, x_off=float(self.x), y_top=float(y0), y_bot=float(y1),
                                    color='w', alpha=0.8, linewidth=1.0, label='Vial boundaries')
        target.legend()
        if ax is None:
            plt.tight_layout()
        return

    def display_images(self, cropped_converted, background, subtracted, frame=0, fig=None, **kwargs):
        '''Generates a three-part figure for manipulated video frames'''
        if self.debug:
            print('detector.displaying_images: ', end='')
        frame = max(0, min(int(frame), cropped_converted.shape[0] - 1))
        if fig is None:
            fig = Figure(figsize=(6, 8))
            FigureCanvasAgg(fig)

        ax1 = fig.add_subplot(311)
        ax1.set_title('Cropped and converted, frame: %s' % str(frame))
        ax1.imshow(cropped_converted[frame], cmap=cm.Greys_r, **kwargs)
        ax1.set_ylabel('Pixels')

        ax2 = fig.add_subplot(312)
        ax2.set_title('Background image')
        ax2.imshow(background, cmap=cm.Greys_r, **kwargs)
        ax2.set_ylabel('Pixels')

        ax3 = fig.add_subplot(313)
        ax3.set_title('Subtracted background')
        ax3.imshow(subtracted[frame], cmap=cm.Greys_r, **kwargs)
        ax3.set_xlabel('Pixels')
        ax3.set_ylabel('Pixels')

        fig.tight_layout()
        return fig

    def image_metrics(self, spots, image, metric, colorbar=False, ax=None, **kwargs):
        '''Creates a plot with spot metrics placed over the video image'''
        if self.debug:
            print('detector.image_metrics')

        target = ax if ax is not None else plt.gca()
        target.set_title(metric)
        target.imshow(image, cmap=cm.Greys_r)
        sc = target.scatter(spots.x, spots.y, c=spots[metric], cmap=cm.coolwarm, rasterized=True, **kwargs)

        if colorbar and target.figure is not None:
            target.figure.colorbar(sc, ax=target)

        target.set_ylim(self.h, 0)
        target.set_xlim(0, self.w)
        return

    def colored_hist(self, spots, metric, bins=40, predict_threshold=False, threshold=None, ax=None):
        '''Creates a colored histogram to go with image_metrics.'''
        if self.debug:
            print('detector.colored_hist')

        try:
            threshold = float(threshold)
        except Exception:
            pass

        target = ax if ax is not None else plt.gca()
        set_cm = _get_colormap('coolwarm')
        n, bin_assignments, patches = target.hist(spots[metric], bins=bins)
        bin_centers = 0.5 * (bin_assignments[:-1] + bin_assignments[1:])
        col = bin_centers - bin_centers.min()
        col_max = col.max()
        if col_max > 0:
            col = col / col_max

        for c, p in zip(col, patches):
            p.set_facecolor(set_cm(c))

        y_max = n.max() if len(n) else 1

        if metric == 'ecc':
            target.vlines([self.ecc_low, self.ecc_high], 0, y_max, color='gray')
        elif metric == 'mass':
            target.vlines([self.minmass], 0, y_max, color='gray')

        if predict_threshold:
            _threshold = self.find_threshold(spots[metric], bins=bins)
            target.vlines(_threshold, 0, y_max, color='gray', label='Auto')

        if isinstance(threshold, (int, float)):
            target.vlines(threshold, 0, y_max, color='k', label='User-defined')
            if predict_threshold:
                target.legend(frameon=False)

        target.set_ylabel("Counts")
        return

    def spot_checker(self, spots, metrics=['signal'], image=None, fig=None, **kwargs):
        '''Generates figure containing subplots for image_metrics and colored_hist'''
        if self.debug:
            print('detector.spot_checker')

        if image is None:
            image = self.clean_stack[0]
        if fig is None:
            fig = Figure(figsize=(4 + image.shape[1] / 150, len(metrics) * 2))
            FigureCanvasAgg(fig)

        count = 0
        for col in metrics:
            predict = (col == 'signal')

            count += 1
            ax_h = fig.add_subplot(len(metrics), 2, count)
            ax_h.set_title('Histogram for: %s' % col)
            ax_h.set_xlabel(col)
            self.colored_hist(spots, metric=col, bins=40, predict_threshold=predict, ax=ax_h)

            count += 1
            ax_i = fig.add_subplot(len(metrics), 2, count)
            ax_i.set_title('Spot overlay: %s' % col)
            self.image_metrics(spots, image, metric=col, ax=ax_i, **kwargs)
            ax_i.set_ylabel('Pixels')
            if col == 'signal':
                ax_i.set_xlabel('Pixels')

        fig.tight_layout()
        return fig

    def find_spots(self, stack, diameter=3, quiet=True, **kwargs):
        '''Locates the x,y-coordinates for all spots across frames using multithreaded trackpy.
        ----
        Inputs:
          stack (nd-array): cropped, grayscaled, and background subtracted nd-array
          diameter (int): Estimated diameter of a spot, odds only
          quiet (bool): True silences the output
          **kwargs: Keyword arguments to use with trackpy.locate
        ----
        Returns:
          spots (DataFrame): DataFrame containing all the spots from the TrackPy output
        '''
        if self.debug:
            print('detector.find_spots')
        diameter = int(diameter)
        if diameter % 2 == 0:
            diameter += 1

        if quiet:
            tp.quiet()

        # Remove batch-only kwargs before calling tp.locate
        locate_kwargs = dict(kwargs)
        locate_kwargs.pop('processes', None)

        n_frames = stack.shape[0]
        # Cap workers to 4-6 to maximize SciPy/NumPy C-extension parallelism without GIL contention
        n_workers = min(4, os.cpu_count() or 1, max(1, n_frames))

        def _locate_frame(idx):
            f = tp.locate(stack[idx], diameter=diameter, **locate_kwargs)
            f['frame'] = idx
            return f

        if n_workers <= 1 or n_frames <= 4:
            parts = [_locate_frame(i) for i in range(n_frames)]
        else:
            with ThreadPoolExecutor(max_workers=n_workers) as executor:
                parts = list(executor.map(_locate_frame, range(n_frames)))

        non_empty = [p for p in parts if len(p) > 0]
        if not non_empty:
            return pd.DataFrame(columns=['y', 'x', 'mass', 'size', 'ecc', 'signal', 'raw_mass', 'ep', 'frame'])

        spots = pd.concat(non_empty, ignore_index=True)
        spots = spots[spots['raw_mass'] > 0].sort_values(by='frame').reset_index(drop=True)
        return spots

    def particle_finder(self, invert=True, **kwargs):
        '''Finds spots and formats the resulting DataFrame. Output can be used with TrackPy.'''
        if self.debug:
            print('detector.particle_finder')

        df = self.find_spots(
            stack=self.spot_stack,
            quiet=True,
            invert=invert,
            diameter=self.diameter,
            minmass=self.minmass,
            maxsize=self.maxsize,
        )

        if df.shape[0] == 0:
            self._fail(
                '!! Skipping video: No spots detected. Try modifying diameter, maxsize, or minmass parameters'
            )

        ## Vectorized rounding of detector outputs
        df['x'] = df['x'].round(2)
        df['y'] = df['y'].round(2)
        df['t'] = (df['frame'] / float(self.frame_rate)).round(3)
        df['mass'] = df['mass'].astype(int)
        df['size'] = df['size'].round(3)
        df['ecc'] = df['ecc'].round(3)
        df['signal'] = df['signal'].round(2)
        df['raw_mass'] = df['mass'].astype(int)
        df['ep'] = df['ep'].round(1)
        df['True_particle'] = True
        return df

    def find_threshold(self, x_array, bins=40):
        '''Auto-generates a signal threshold (in actual signal units, not bin indices) by
        finding the valley between the noise peak and the main fly peak, with outlier clipping
        and safe unimodal fallback so high-signal edge artifacts can never wipe out real flies.'''
        if self.debug:
            print('detector.find_threshold')

        arr = np.asarray(x_array, dtype=np.float64)
        arr = arr[np.isfinite(arr)]
        if len(arr) < 10:
            return 0.0

        ## Clip top 1.5% extreme outliers (e.g. glove edge) so they never create a fake right peak
        lo_val = float(np.percentile(arr, 0.5))
        hi_val = float(np.percentile(arr, 98.5))
        if hi_val <= lo_val + 1e-6:
            return round(max(0.0, lo_val), 2)

        hist_counts, bin_edges = np.histogram(arr, bins=bins, range=(lo_val, hi_val))
        centers = 0.5 * (bin_edges[:-1] + bin_edges[1:])
        sm = np.convolve(hist_counts.astype(np.float64), [0.25, 0.5, 0.25], mode='same')

        peaks = find_peaks(sm)[0]
        p85 = float(np.percentile(arr, 85))
        threshold = None
        if len(peaks) >= 2:
            proms = peak_prominences(sm, peaks)[0]
            top_k = peaks[np.argsort(proms)[-min(3, len(peaks)):]]
            best_score = -1.0
            for i in range(len(top_k)):
                for j in range(i + 1, len(top_k)):
                    p_lo, p_hi = sorted((int(top_k[i]), int(top_k[j])))
                    if p_hi <= p_lo + 1:
                        continue
                    v_idx = p_lo + int(np.argmin(sm[p_lo:p_hi + 1]))
                    thr_cand = float(centers[v_idx])
                    keep_frac = float(np.mean(arr >= thr_cand))
                    min_peak_h = min(float(sm[p_lo]), float(sm[p_hi]))
                    if thr_cand <= 0.72 * p85 and keep_frac >= 0.25 and sm[v_idx] <= 0.85 * min_peak_h:
                        depth = (min_peak_h - float(sm[v_idx])) / max(1.0, min_peak_h)
                        score = depth * min_peak_h
                        if score > best_score:
                            best_score = score
                            threshold = thr_cand

        if threshold is None:
            ## Unimodal clean distribution: trim weak lower noise tail at ~38% of main fly peak,
            ## safely bounded between p2 and p25 so real flies are always preserved.
            mode_idx = int(np.argmax(sm))
            mode_val = float(centers[mode_idx])
            p2 = float(np.percentile(arr, 2))
            p25 = float(np.percentile(arr, 25))
            threshold = max(p2, min(p25, 0.38 * mode_val))

        threshold = round(max(0.0, float(threshold)), 2)
        if self.debug:
            print('                   Threshold =', threshold)
        return threshold

    def invert_y(self, spots):
        '''Inverts spots along the y-axis. Important for converting spots indexed for an image to a plot.'''
        if self.debug:
            print('detector.invert_y')
        return (spots['y'].max() - spots['y']).abs()

    def detect_half_to_top_frame(self, top_height_frac=0.80, min_flies=3):
        """Find the earliest relative frame when the fastest vial has >=50% of its flies
        (median height >= top_height_frac of ROI height, default 80%) reaching the top zone.

        Protections:
          - Requires >= min_flies detected in the vial so a 1-fly noise outlier cannot trigger it.
          - Ignores vials already sitting >= top_height_frac at tap start (frames 0..4).
          - Requires persistence (>= 3 of 5 consecutive frames) to reject single-frame jitter.
        Returns (stop_frame_rel, trigger_vial_or_None, reached_bool).
        """
        n_frames = int(self.clean_stack.shape[0]) if hasattr(self, 'clean_stack') and self.clean_stack is not None else max(1, int(self.crop_n - self.crop_0))
        max_f = max(0, n_frames - 1)
        if not hasattr(self, 'df_big') or self.df_big is None or self.df_big.empty or max_f < 2:
            return max_f, None, False

        spots = self.df_big[(self.df_big['True_particle']) & (self.df_big['vial'] != 0)]
        if spots.empty:
            return max_f, None, False

        n_vials = max(1, int(self.vials))
        h_roi = float(max(1, self.h))
        # Build per-(vial, frame) boolean matrix: median upward height >= top_height_frac with >= min_flies
        hit_mat = np.zeros((n_vials + 1, n_frames), dtype=bool)
        s_v = spots['vial'].to_numpy(dtype=np.int32)
        s_f = spots['frame'].to_numpy(dtype=np.int32)
        s_hf = 1.0 - (spots['y'].to_numpy(dtype=np.float64) / h_roi)
        valid = (s_v >= 1) & (s_v <= n_vials) & (s_f >= 0) & (s_f < n_frames)
        if not valid.any():
            return max_f, None, False

        tmp_df = pd.DataFrame({'v': s_v[valid], 'f': s_f[valid], 'hf': s_hf[valid]})
        agg = tmp_df.groupby(['v', 'f'], sort=False)['hf'].agg(['median', 'count'])
        qual = agg[(agg['count'] >= int(min_flies)) & (agg['median'] >= float(top_height_frac))]
        if qual.empty:
            return max_f, None, False
        for v_i, f_i in qual.index:
            hit_mat[int(v_i), int(f_i)] = True

        # Ignore vials whose median was ALREADY >= top_height_frac right at frames 0..4
        init_end = min(n_frames, 5)
        already_top = hit_mat[:, :init_end].any(axis=1) if init_end > 0 else np.zeros(n_vials + 1, dtype=bool)

        fps = max(1.0, float(getattr(self, 'frame_rate', 25.0) or 25.0))
        f_min = min(max_f, max(5, int(round(fps * 0.4))))
        min_reg_frame = min(max_f, max(10, int(round(fps * 0.8))))

        for f in range(f_min, n_frames):
            f_hi = min(n_frames, f + 5)
            req = 3 if (f_hi - f) >= 4 else max(1, f_hi - f)
            for v in range(1, n_vials + 1):
                if already_top[v]:
                    continue
                if hit_mat[v, f] and int(hit_mat[v, f:f_hi].sum()) >= req:
                    return max(min_reg_frame, int(f)), int(v), True

        return max_f, None, False

    def get_active_stop_frame(self):
        """Return the relative truncation stop frame (inclusive) for shared-window modes, or None for per_vial."""
        mode = getattr(self, 'timing_mode', 'per_vial')
        if mode in ('half_to_top', 'fixed_sec') and getattr(self, 'stop_frame_rel', None) is not None:
            return int(self.stop_frame_rel)
        return None

    def fixed_window_regression(self, df, start_frame, end_frame):
        """Linear regression of per-frame mean y over an identical shared window [start_frame, end_frame]."""
        llr_columns = ['first_frame', 'last_frame', 'slope', 'intercept', 'r', 'pval', 'err']
        s_f = int(start_frame)
        e_f = max(s_f + 1, int(end_frame))
        if df is None or df.empty:
            return pd.DataFrame([[s_f, e_f, 0.0, 0.0, 0.0, 1.0, 0.0]], columns=llr_columns)

        sub = df[(df['frame'] >= s_f) & (df['frame'] <= e_f)]
        if sub.empty:
            return pd.DataFrame([[s_f, e_f, 0.0, 0.0, 0.0, 1.0, 0.0]], columns=llr_columns)

        grouped = sub.groupby('frame', sort=True)['y'].mean()
        frames_arr = grouped.index.to_numpy(dtype=np.float64)
        means_arr = grouped.to_numpy(dtype=np.float64)
        if len(frames_arr) < 2:
            return pd.DataFrame([[s_f, e_f, 0.0, 0.0, 0.0, 1.0, 0.0]], columns=llr_columns)

        try:
            lr = linregress(frames_arr, means_arr)
            slope = 0.0 if (not np.isfinite(lr.pvalue) or lr.pvalue >= 0.05) else float(lr.slope)
            row = [s_f, e_f, slope, float(lr.intercept), float(lr.rvalue), float(lr.pvalue), float(lr.stderr)]
        except Exception:
            row = [s_f, e_f, 0.0, 0.0, 0.0, 1.0, 0.0]
        return pd.DataFrame([row], columns=llr_columns)

    def get_slopes(self):
        '''Creates a dictionary with keys for vials and values for the DataFrame sliced by
        vial, and calculates climbing velocity according to self.timing_mode:
          - 'per_vial' (default): legacy per-vial independent sliding-window regression.
          - 'half_to_top' (T50): shared window [0, stop_f] stopping when fastest vial reaches >=50% at >=80% height.
          - 'fixed_sec': shared window [0, round(fixed_duration_sec * fps)] from clip start.
        '''
        if self.debug:
            print('detector.get_slopes')

        self.vial, self.result = dict(), dict()
        mode = getattr(self, 'timing_mode', 'per_vial')
        self.stop_frame_rel = None
        self.stop_trigger_vial = None
        self.stop_reached = False

        n_frames = int(self.clean_stack.shape[0]) if hasattr(self, 'clean_stack') and self.clean_stack is not None else max(1, int(self.crop_n - self.crop_0))
        max_f = max(0, n_frames - 1)
        fps = max(1.0, float(getattr(self, 'frame_rate', 25.0) or 25.0))

        stop_f = None
        if mode == 'half_to_top':
            stop_f, stop_v, reached = self.detect_half_to_top_frame()
            self.stop_frame_rel = int(stop_f)
            self.stop_trigger_vial = stop_v
            self.stop_reached = bool(reached)
        elif mode == 'fixed_sec':
            dur_s = max(0.2, float(getattr(self, 'fixed_duration_sec', 5.0) or 5.0))
            target_f = max(2, int(round(dur_s * fps)))
            self.stop_reached = (target_f <= max_f)
            stop_f = min(max_f, target_f)
            self.stop_frame_rel = int(stop_f)
            self.stop_trigger_vial = None

        for i in range(1, self.vials + 2):
            try:
                if self.vials == 1 or i == self.vials + 1:
                    self.vial[i] = self.df_filtered
                else:
                    self.vial[i] = self.df_filtered[self.df_filtered['vial'] == i]

                if mode in ('half_to_top', 'fixed_sec') and stop_f is not None:
                    self.result[i] = self.fixed_window_regression(self.vial[i], 0, stop_f).iloc[0].tolist()
                else:
                    self.result[i] = self.local_linear_regression(self.vial[i]).iloc[0].tolist()

                v = 'all' if i == self.vials + 1 else i
                vial_ID = ['_'.join(self.vial_ID) + '_' + str(v)]
                self.result[i] = vial_ID + self.result[i]

                self.result[i][1:3] = [int(item) for item in self.result[i][1:3]]
                self.result[i][3:] = [round(float(item), 4) if np.isfinite(float(item)) else 0.0 for item in self.result[i][3:]]
            except Exception:
                print('Warning:: Could not process vial %s' % i)
        return

    def get_trim_lines(self, df, edge='top', sensitivity=1):
        '''Calculates spatial thresholds for cropping outlier points at the edge of window'''
        if self.debug:
            print('detector.get_trim_lines ::')

        axis = 'y' if edge in ('top', 'bottom') else 'x'
        quant = 0.0 if edge in ('left', 'bottom') else 0.96

        qs = [quant + i * 0.01 for i in range(5)]
        _list = df[axis].quantile(qs).tolist()
        diff_list = [abs(_list[i] - _list[i + 1]) for i in range(4)]

        if edge in ('right', 'top'):
            boundary = _list[-1]
            cutoff = np.median(diff_list[:-1]) * sensitivity
            threshold = boundary - cutoff
            crop = boundary - cutoff if cutoff < threshold else cutoff
            if self.debug:
                print('detector.get_trim_lines ::', edge, '@', crop)
            return crop

        if edge in ('left', 'bottom'):
            boundary = _list[0]
            cutoff = np.median(diff_list[1:]) * sensitivity
            threshold = boundary + cutoff
            crop = boundary + cutoff if cutoff > threshold else boundary
            if self.debug:
                print('detector.get_trim_lines ::', edge, '@', crop, '(no crop)')
            return crop

    def bin_vials(self, df, vials, percentage=1, top=False, bin_lines=None):
        '''Bin spots into vials along the x-axis.

        If exact per-vial boxes (self.vial_boxes) were detected via auto_detect_vials,
        assigns each spot strictly to its corresponding vial box (handling uneven spacing
        and empty slots cleanly). Otherwise falls back to equal-width binning.
        '''
        if self.debug:
            print('detector.bin_vials')

        # Exact per-vial box (rectangle or perspective trapezoid) assignment when available
        custom_boxes = getattr(self, 'vial_boxes', None)
        if (bin_lines is None and isinstance(custom_boxes, (list, tuple))
                and len(custom_boxes) == int(vials) and int(vials) >= 1):
            unpacked = [unpack_vial_box(b) for b in custom_boxes]
            boxes = sorted(unpacked, key=lambda t: 0.5 * (t[0] + t[2]))
            xs = df['x'].to_numpy(dtype=np.float64)
            ys = df['y'].to_numpy(dtype=np.float64)
            h_roi = float(max(1, getattr(self, 'h', 1)))
            alpha = np.clip(ys / h_roi, 0.0, 1.0)
            assigned = np.zeros(len(xs), dtype=int)
            tol = 4.0
            for idx_v, (xl_t, xr_t, xl_b, xr_b) in enumerate(boxes, start=1):
                xl_y = xl_t + alpha * (xl_b - xl_t)
                xr_y = xr_t + alpha * (xr_b - xr_t)
                in_box = (xs >= xl_y - tol) & (xs <= xr_y + tol) & (assigned == 0)
                assigned[in_box] = idx_v

            # Visual divider lines at top, bottom, and mid-height (supports perspective slant!)
            lines_t = [boxes[0][0]]
            lines_b = [boxes[0][2]]
            for i in range(len(boxes) - 1):
                lines_t.append(0.5 * (boxes[i][1] + boxes[i + 1][0]))
                lines_b.append(0.5 * (boxes[i][3] + boxes[i + 1][2]))
            lines_t.append(boxes[-1][1])
            lines_b.append(boxes[-1][3])
            self.bin_lines_top = np.asarray(lines_t, dtype=np.float64)
            self.bin_lines_bot = np.asarray(lines_b, dtype=np.float64)
            lines_mid = 0.5 * (self.bin_lines_top + self.bin_lines_bot)
            return lines_mid, pd.Series(assigned, index=df.index, dtype=int)

        if vials == 1:
            if bin_lines is None:
                bin_lines = [df['x'].min(), df['x'].max()]
            spot_assignments = np.repeat(1, df.shape[0])
        else:
            if bin_lines is None:
                bin_lines = pd.cut(df['x'], vials, include_lowest=True, retbins=True)[1]

            _labels = list(range(1, vials + 1))
            spot_assignments = pd.cut(df['x'], bins=bin_lines, labels=_labels, include_lowest=True)
            spot_assignments = pd.Series(spot_assignments, index=df.index).fillna(0).astype(int)

            counts = np.unique(spot_assignments, return_counts=True)
            for v, c in zip(counts[0], counts[1]):
                if c == 0:
                    print('Warning: vial', v, 'is empty and cannot be evaluated')

        self.bin_lines_top = np.asarray(bin_lines, dtype=np.float64)
        self.bin_lines_bot = np.asarray(bin_lines, dtype=np.float64)
        return bin_lines, spot_assignments

    def local_linear_regression(self, df, method='max_r'):
        '''Performs a local linear regression, using a user-defined sliding window (self.window).
        Pre-aggregates per-frame means once (O(N) instead of O(N * frames)).
        '''
        if self.debug:
            print('detector.local_linear_regression')

        llr_columns = ['first_frame', 'last_frame', 'slope', 'intercept', 'r', 'pval', 'err']
        if df is None or df.empty:
            return pd.DataFrame([[0, 0, np.nan, np.nan, np.nan, np.nan, np.nan]], columns=llr_columns)

        ## Pre-group by frame ONCE instead of 4x inside the sliding-window loop
        grouped = df.groupby('frame', sort=True)['y'].mean()
        frames_arr = grouped.index.to_numpy(dtype=np.float64)
        means_arr = grouped.to_numpy(dtype=np.float64)

        win = int(self.window)
        n_steps = max(1, int(self.crop_n - self.crop_0) - win)

        result_list = []
        for i in range(n_steps):
            start, stop = i, i + win
            lo = int(np.searchsorted(frames_arr, start, side='left'))
            hi = int(np.searchsorted(frames_arr, stop, side='right'))
            if hi - lo < 2:
                continue
            try:
                lr = linregress(frames_arr[lo:hi], means_arr[lo:hi])
                slope = 0.0 if lr.pvalue >= 0.05 else float(lr.slope)
                row = [start, stop, slope, float(lr.intercept), float(lr.rvalue), float(lr.pvalue), float(lr.stderr)]
            except Exception:
                row = [start, stop, np.nan, np.nan, np.nan, np.nan, np.nan]
            result_list.append(row)

        if not result_list:
            return pd.DataFrame([[0, win, np.nan, np.nan, np.nan, np.nan, np.nan]], columns=llr_columns)

        result = pd.DataFrame(data=result_list, columns=llr_columns)

        if method == 'max_r':
            result = result[result['r'] == result['r'].max()]
        elif method == 'min_err':
            result = result[result['err'] == result['err'].min()]
        else:
            print("Unrecognized method, chose either 'max_r' or 'min_err'")
        return result

    def step_1(self, gui=False, grayscale=True):
        '''Crops and formats the video, previously loaded during detector initialization.'''
        print('-- [ Step 1  ] Cleaning and format image stack')
        self.check_variable_formats()

        x, y = int(self.x), int(self.y)
        x_max, y_max = int(x + self.w), int(y + self.h)
        stack = self.image_stack

        ## Crop and grayscale ONCE (previously computed twice!)
        self.clean_stack = self.crop_and_grayscale(
            stack,
            y=y, y_max=y_max,
            x=x, x_max=x_max,
            first_frame=self.crop_0,
            last_frame=self.crop_n,
            grayscale=grayscale,
        )

        if self.debug:
            print('detector.step_1 cropped and grayscale dimensions: ', self.clean_stack.shape)

        ## Subtracts background to generate null background image and spot stack
        self.spot_stack, self.background = self.subtract_background(video_array=self.clean_stack)
        if self.debug:
            print('detector.step_1 spot_stack and null background created')
        return

    def step_2(self):
        '''Performs spot detection and manipulates the resulting DataFrames'''
        print('-- [ Step 2  ] Identifying spots')

        self.df_big = self.particle_finder(
            minmass=self.minmass,
            diameter=self.diameter,
            maxsize=self.maxsize,
            invert=True,
        )
        if self.debug:
            print('                   Identified %s spots' % self.df_big.shape[0])
        return

    def step_3(self, gui=False):
        '''Visualizes spot metrics'''
        print('-- [ Step 3  ] Visualize spot metrics ::', gui)
        if gui:
            fig_sc = self.spot_checker(self.df_big, metrics=['ecc', 'mass', 'signal'], alpha=.1)
            plot_spot_check = self.name_nosuffix + '.spot_check.png'
            fig_sc.savefig(plot_spot_check, dpi=150)
            fig_sc.clf()
            print('                --> Saved:', os.path.basename(plot_spot_check))

            check_idx = max(0, min(int(getattr(self, 'check_frame', 20)) - int(self.crop_0), self.clean_stack.shape[0] - 1))
            fig_pr = self.display_images(self.clean_stack, self.background, self.spot_stack, frame=check_idx)
            plot_name = self.name_nosuffix + '.processed.png'
            fig_pr.savefig(plot_name, dpi=100)
            fig_pr.clf()
            print('                --> Saved:', os.path.basename(plot_name))
        return

    def step_4(self, save_csv=True):
        '''Filters and processes data detected points'''
        print('-- [ Step 4a ]   - Setting spot threshold')
        if self.threshold == 'auto':
            self.threshold = self.find_threshold(self.df_big['signal'])
        else:
            self.threshold = float(self.threshold)

        print('-- [ Step 4b ]   - Filtering by signal threshold & eccentricity')
        ## Vectorized filtering (replaces slow Python list comprehension + Series.map)
        sig_ok = self.df_big['signal'] >= self.threshold
        ecc_ok = (self.df_big['ecc'] >= self.ecc_low) & (self.df_big['ecc'] <= self.ecc_high)
        self.df_big['True_particle'] = sig_ok & ecc_ok

        if not self.df_big['True_particle'].any():
            self._fail(
                '\n\n!! No spots post-filtering, check detector and background subtraction settings for proper optimization'
            )

        print('-- [ Step 4d ]   - Trimming outliers (if indicated)')
        if self.trim_outliers:
            self.left_crop = self.get_trim_lines(self.df_big, edge='left', sensitivity=self.outlier_LR)
            self.right_crop = self.get_trim_lines(self.df_big, edge='right', sensitivity=self.outlier_LR)
            self.top_crop = self.get_trim_lines(self.df_big, edge='top', sensitivity=self.outlier_TB)
            self.bottom_crop = self.get_trim_lines(self.df_big, edge='bottom', sensitivity=self.outlier_TB)

            self.df_big = self.df_big[
                (self.df_big['x'] >= self.left_crop) & (self.df_big['x'] <= self.right_crop) &
                (self.df_big['y'] <= self.top_crop) & (self.df_big['y'] >= self.bottom_crop)
            ].copy()

            if not self.df_big['True_particle'].any():
                self._fail('\n\n!! No spots remaining after outlier trimming.')

        print('-- [ Step 4e ]   - Assigning spots to vials')
        self.df_big['vial'] = 0
        true_mask = self.df_big['True_particle']
        self.bin_lines, vial_vals = self.bin_vials(self.df_big.loc[true_mask], vials=self.vials)
        self.df_big.loc[true_mask, 'vial'] = vial_vals

        if publication:
            df = self.df_big
            self.bin_lines = self.bin_vials(df[df.y > 120], vials=self.vials)[0]
            df['vial'] = 0
            vial_assignments = self.bin_vials(df, vials=self.vials, bin_lines=self.bin_lines)[1]
            in_range = (df.x >= self.bin_lines[0]) & (df.x <= self.bin_lines[-1])
            df.loc[in_range, 'vial'] = vial_assignments.loc[in_range]
            self.df_big = df

        self.df_big.loc[~self.df_big['True_particle'], 'vial'] = 0

        if save_csv:
            print('-- [ Step 4f ]   - Saving raw data file')
            self.df_big.to_csv(self.path_data, index=False)
            print('                --> Saved:', os.path.basename(self.path_data))
        return

    def step_5(self, save_csv=True):
        '''Prepares filtered DataFrame for local linear regression'''
        print('-- [ step 5  ] Setting up DataFrames for local linear regression')

        self.df_filtered = self.df_big[(self.df_big['True_particle']) & (self.df_big['vial'] != 0)].copy()
        if self.debug:
            print('self.df_filtered.shape:', self.df_filtered.shape)
        drop_cols = [c for c in ['ecc', 'signal', 'ep', 'raw_mass', 'mass', 'size', 'True_particle'] if c in self.df_filtered.columns]
        self.df_filtered = self.df_filtered.drop(drop_cols, axis=1)
        self.df_filtered = self.df_filtered.sort_values(by=['vial', 'frame', 'y', 'x'])

        ## Adding experimental details to DataFrame
        self.specify_paths_details(self.video_file)
        for item, val in self.file_details.items():
            self.df_filtered[item] = val

        ## Invert y-axis
        self.df_filtered['y'] = self.invert_y(self.df_filtered).round(2)
        self.df_filtered['vial'] = self.df_filtered['vial'].astype(int)

        if save_csv:
            self.df_filtered.to_csv(self.path_filtered, index=False)
            print('                --> Saved:', os.path.basename(self.path_filtered))
        return

    def step_6(self, gui=False, save_plots=True):
        '''Calculates local linear regressions and creates diagnostic plots'''
        print('-- [ step 6a ] Visualize spot metrics ::', gui)

        video_length = self.crop_n - self.crop_0
        if self.window > video_length:
            print('!! Issue with window size > video length: was %s, now %s' % (self.window, video_length - 1))
            self.window = max(2, video_length - 1)

        ## Always compute slopes here so both plots and step_7 reuse self.result (no redundant LLR!)
        print('-- [ step 6b2] Performing local linear regression')
        self.get_slopes()

        if not save_plots:
            return

        if gui:
            fig_roi = Figure()
            FigureCanvasAgg(fig_roi)
            ax_roi = fig_roi.add_subplot(111)
            self.view_ROI(
                border=True,
                x0=self.x, x1=self.x + self.w,
                y0=self.y, y1=self.y + self.h,
                bin_lines=True,
                ax=ax_roi,
            )
            fig_roi.tight_layout()
            plot_roi = self.name_nosuffix + '.ROI.png'
            fig_roi.savefig(plot_roi, dpi=100)
            fig_roi.clf()
            print('                --> Saved:', os.path.basename(plot_roi))

        print('-- [ step 6b ] Creating diagnostic plot file')
        fig = Figure(figsize=(10, 8))
        FigureCanvasAgg(fig)
        ax1 = fig.add_subplot(221)
        ax2 = fig.add_subplot(222)
        ax3 = fig.add_subplot(223)
        ax4 = fig.add_subplot(224)

        ## Reuse 'all' regression from self.result (vials + 1) instead of recomputing!
        all_key = self.vials + 1
        if all_key in self.result:
            begin = int(self.result[all_key][1])
            end = int(self.result[all_key][2])
        else:
            _result = self.local_linear_regression(self.df_filtered)
            begin = int(_result.iloc[0].first_frame)
            end = int(_result.iloc[0].last_frame)

        spots = self.df_big[self.df_big['True_particle']]

        print('-- [ step 6b1] Plotting image plots with overlaying points')
        self.image_plot(df=spots, frame=begin, ax=ax1)
        self.image_plot(df=spots, frame=end, ax=ax2)
        self.image_plot(df=spots, frame=None, ax=ax4)

        print('-- [ step 6b3] Plotting local linear regression results')
        self.loclin_plot(ax=ax3)

        fig.tight_layout()
        fig.savefig(self.path_diagnostic, dpi=200, transparent=True)
        fig.clf()
        print('                --> Saved:', os.path.basename(self.path_diagnostic))
        return

    def step_7(self, save_csv=True):
        '''Writing the video's slope file'''
        print('-- [ step 7  ] Setting up slopes file')
        slope_columns = ['vial_ID', 'first_frame', 'last_frame', 'slope', 'intercept', 'r_value', 'p_value', 'std_err']

        self.df_slopes = pd.DataFrame.from_dict(self.result, orient='index', columns=slope_columns)
        self.df_slopes['slope'] = (self.df_slopes['slope'] * self.conversion_factor).round(4)

        for item, val in self.file_details.items():
            self.df_slopes[item] = val

        ordered_cols = list(self.file_details.keys()) + slope_columns
        self.df_slopes = self.df_slopes[ordered_cols]

        if save_csv:
            self.df_slopes.to_csv(self.path_slope, index=False)
            print('                --> Saved: %s \n' % os.path.basename(self.path_slope))

        print(self.df_slopes[['vial_ID', 'slope', 'r_value']])
        print('\n')
        return

    def image_plot(self, df, frame=None, ax=None, ylim=[0, 1000]):
        '''Image subplot for the diagnostic plot'''
        if self.debug:
            print('detector.image_plot')

        try:
            frame = int(frame) if frame is not None else None
        except Exception:
            frame = None

        unique_frames = set(df['frame'].unique())
        if isinstance(frame, int) and frame in unique_frames:
            df = df[df['frame'] == frame]
            alpha = .25
            ax.set_title("Frame: %s" % frame)
        elif frame is None:
            frame = 0
            alpha = 0.02
            ax.set_title('All x,y-points throughout video')
        else:
            frame = min(max(0, int(frame) if isinstance(frame, int) else 0), self.clean_stack.shape[0] - 1)
            df = df[df['frame'] == frame]
            alpha = .25
            ax.set_title("Frame: %s" % frame)

        img_idx = min(max(0, frame), self.clean_stack.shape[0] - 1)
        image = self.clean_stack[img_idx]

        ax.imshow(image, cmap=cm.Greys_r, origin='upper')
        ax.set_ylim(self.h, 0)
        ax.set_xlim(0, self.w)
        self._draw_dividers_mpl(ax, x_off=0.0, y_top=0.0, y_bot=float(image.shape[0]), color='k', alpha=0.35, linewidth=1.0)

        df = df[df['vial'] != 0].sort_values(by='vial')
        if self.vials >= 1 and len(df) > 0:
            ax.scatter(
                df['x'], df['y'],
                s=30,
                alpha=alpha,
                c=df['vial'],
                cmap=self.vial_color_map,
                rasterized=True,
            )

        ax.xaxis.set_visible(False)
        ax.yaxis.set_visible(False)
        return ax

    def loclin_plot(self, ax=None):
        '''Local linear regression plot: mean y-position vs. frame or time.'''
        if self.debug:
            print('detector.loclin_plot')

        stop_f = self.get_active_stop_frame()

        def two_plot(df, vial, label, first, last, ax=None):
            g = df.groupby('frame', sort=True)['y'].mean()
            x = g.index.to_numpy(dtype=np.float64)
            y = g.to_numpy(dtype=np.float64)
            if stop_f is not None:
                keep = x <= stop_f
                x = x[keep]
                y = y[keep]
            if len(x) == 0:
                return

            if self.convert_to_cm_sec:
                x_plot = x / self.frame_rate
                y_plot = y / self.pixel_to_cm
            else:
                x_plot, y_plot = x, y

            ax.plot(x_plot, y_plot, alpha=.35, color=self.color_list[vial - 1], label='')

            seg = (x >= first) & (x <= last)
            ax.plot(x_plot[seg], y_plot[seg], color=self.color_list[vial - 1], label=label)

        if len(self.result) >= 1:
            for V in range(1, self.vials + 1):
                if V not in self.result or V not in self.vial:
                    continue
                _details = self.result[V]
                two_plot(
                    self.vial[V],
                    vial=V,
                    label='Vial ' + str(V),
                    first=_details[1],
                    last=_details[2],
                    ax=ax,
                )

        ax.legend(loc=2, frameon=False, fontsize='x-small')
        label_y, label_x = ('cm', 'Seconds') if self.convert_to_cm_sec else ('pixels', 'Frames')
        ax.set_ylim(0, ax.get_ylim()[1])
        ax.set(title='Cohort climbing kinematics', xlabel=label_x, ylabel='Mean y-position (%s)' % label_y)
        return ax

    def run_parameter_testing_compute(self, variables, save_outputs=False, progress_cb=None):
        """Run all heavy computation for GUI parameter testing (safe to call in a worker thread)."""
        def _progress(msg):
            if progress_cb is not None:
                progress_cb(msg)

        _progress("Loading parameters...")
        self.load_for_gui(variables)

        _progress("Step 1/4: Cropping & subtracting background...")
        self.step_1(gui=save_outputs)

        _progress("Step 2/4: Detecting particles across frames...")
        self.step_2()

        if save_outputs:
            _progress("Step 3/4: Filtering & saving optimization plots...")
            self.step_3(gui=True)
        else:
            _progress("Step 3/4: Filtering particles & computing slopes...")

        self.step_4(save_csv=save_outputs)
        self.step_5(save_csv=save_outputs)
        self.step_6(gui=save_outputs, save_plots=save_outputs)
        self.step_7(save_csv=save_outputs)
        _progress("Step 4/4: Rendering plots...")

    def render_parameter_testing_plots(self, axes, lang='en', check_frame_override=None):
        """Render the 6 diagnostic subplots into GUI axes and return live-scrubbing artist handles."""
        is_zh = (lang == 'zh')

        def _style_chart_ax(ax):
            ax.set_facecolor('#FFFFFF')
            ax.spines['top'].set_visible(False)
            ax.spines['right'].set_visible(False)
            ax.spines['left'].set_color('#CBD5E1')
            ax.spines['bottom'].set_color('#CBD5E1')
            ax.tick_params(colors='#475569', labelsize=8)
            ax.grid(True, linestyle='--', alpha=0.35, color='#CBD5E1')
            ax.set_axisbelow(True)

        def _style_img_ax(ax):
            for sp_item in ax.spines.values():
                sp_item.set_color('#CBD5E1')
            ax.tick_params(colors='#475569', labelsize=8)

        ## Subplot 0: Background image
        axes[0].set_title("中值背景图" if is_zh else "Background Image", fontsize=9.5, fontweight='bold', color='#0F172A', pad=6)
        axes[0].imshow(self.background, cmap=cm.Greys_r)
        axes[0].set_xlim(0, self.w)
        axes[0].set_ylim(self.h, 0)
        _style_img_ax(axes[0])

        ## Slice df_big into true vs. false spots & pre-index by relative frame for 60 FPS live scrubbing
        spots_false = self.df_big[~self.df_big['True_particle']]
        spots_true = self.df_big[self.df_big['True_particle']]

        spots_true_by_frame = {}
        if len(spots_true) > 0:
            for fr_i, grp in spots_true.groupby('frame'):
                spots_true_by_frame[int(fr_i)] = (
                    grp[['x', 'y']].to_numpy(dtype=np.float64),
                    grp['vial'].to_numpy(dtype=np.int32),
                )
        spots_false_by_frame = {}
        if len(spots_false) > 0:
            for fr_i, grp in spots_false.groupby('frame'):
                spots_false_by_frame[int(fr_i)] = grp[['x', 'y']].to_numpy(dtype=np.float64)

        bins = 40
        active_abs = int(check_frame_override) if check_frame_override is not None else int(self.check_frame)
        stop_cap = self.get_active_stop_frame()
        max_rel_idx = min(self.clean_stack.shape[0] - 1, int(stop_cap)) if stop_cap is not None else (self.clean_stack.shape[0] - 1)
        check_rel = max(0, min(active_abs - int(self.crop_0), max_rel_idx))
        display_abs = int(self.crop_0) + check_rel

        ## Subplot 1: Live-scrubbable check frame with candidate & true spots
        axes[1].set_title(
            ("检查帧 #%d（彩圈=有效目标 · 蓝+=过滤噪点）" % display_abs) if is_zh else ('Check Frame: %d' % display_abs),
            fontsize=9.5, fontweight='bold', color='#0F172A', pad=6,
        )
        check_im = axes[1].imshow(self.clean_stack[check_rel], cmap=cm.Greys_r)

        empty_xy = np.empty((0, 2), dtype=np.float64)
        f_xy = spots_false_by_frame.get(check_rel, empty_xy)
        false_sc = axes[1].scatter(f_xy[:, 0], f_xy[:, 1], color='#3B82F6', marker='+', alpha=.6, s=28)

        t_xy, t_vials = spots_true_by_frame.get(check_rel, (empty_xy, np.empty((0,), dtype=np.int32)))
        t_colors = [self.color_list[max(0, min(int(v) - 1, len(self.color_list) - 1))] for v in t_vials]
        true_sc = axes[1].scatter(
            t_xy[:, 0], t_xy[:, 1],
            facecolors='none',
            edgecolors=t_colors if len(t_colors) else 'none',
            marker='o',
            s=42,
            alpha=.9,
            linewidths=1.4,
        )
        self._draw_dividers_mpl(axes[1], x_off=0.0, y_top=0.0, y_bot=float(self.h), color='#FFFFFF', alpha=0.75, linewidth=1.0)
        axes[1].set_xlim(0, self.w)
        axes[1].set_ylim(self.h, 0)
        _style_img_ax(axes[1])

        ## Helper to extract (xy_disp, colors, mean_segments) for Dots-Only Coordinates subplot
        use_cm = bool(self.convert_to_cm_sec)
        h_roi = float(max(1, self.h))
        w_roi = float(max(1, self.w))
        px_cm_val = float(self.pixel_to_cm) if (use_cm and float(self.pixel_to_cm) > 0) else 1.0
        max_y_disp = (h_roi / px_cm_val) if use_cm else h_roi

        def _dots_frame_data(rel_f):
            # Current frame dots (upward y = (h_roi - y_img) / px_cm_val, x straightened into upright columns!)
            c_xy, c_v = spots_true_by_frame.get(rel_f, (empty_xy, np.empty((0,), dtype=np.int32)))
            if len(c_xy) > 0:
                cx_st = self._straighten_dots_x(c_xy[:, 0], c_xy[:, 1], c_v)
                cur_disp = np.column_stack([cx_st, np.clip(h_roi - c_xy[:, 1], 0.0, h_roi) / px_cm_val])
                cur_cols = [self.color_list[max(0, min(int(v) - 1, len(self.color_list) - 1))] for v in c_v]
            else:
                cur_disp = empty_xy
                cur_cols = []
            # Short 5-frame trail dots
            tr_pts = []
            tr_cols = []
            for lag in range(5, 0, -1):
                p_xy, p_v = spots_true_by_frame.get(rel_f - lag, (empty_xy, np.empty((0,), dtype=np.int32)))
                if len(p_xy) > 0:
                    px_st = self._straighten_dots_x(p_xy[:, 0], p_xy[:, 1], p_v)
                    tr_pts.append(np.column_stack([px_st, np.clip(h_roi - p_xy[:, 1], 0.0, h_roi) / px_cm_val]))
                    alpha_l = 0.42 * (1.0 - lag / 6.0)
                    for v in p_v:
                        rgba = self.color_list[max(0, min(int(v) - 1, len(self.color_list) - 1))]
                        tr_cols.append((rgba[0], rgba[1], rgba[2], alpha_l))
            trail_disp = np.vstack(tr_pts) if tr_pts else empty_xy
            # Per-vial mean height horizontal markers
            mean_segs = []
            mean_cols = []
            if len(cur_disp) > 0 and len(self.bin_lines) >= 2:
                for vi in range(1, min(int(self.vials), len(self.bin_lines) - 1) + 1):
                    m_v = (c_v == vi)
                    if m_v.any():
                        my = float(np.mean(cur_disp[m_v, 1]))
                        xa = float(self.bin_lines[vi - 1]) + 4.0
                        xb = float(self.bin_lines[vi]) - 4.0
                        if xb > xa:
                            mean_segs.append([(xa, my), (xb, my)])
                            rgba = self.color_list[max(0, min(vi - 1, len(self.color_list) - 1))]
                            mean_cols.append((rgba[0], rgba[1], rgba[2], 0.9))
            return cur_disp, cur_cols, trail_disp, tr_cols, mean_segs, mean_cols

        ## Subplot 3: Live-scrubbable Dots-Only Coordinates View (replaces Mass Distribution!)
        from matplotlib.collections import LineCollection
        axes[3].set_facecolor('#FFFFFF')
        if len(self.bin_lines) >= 2:
            for vi in range(len(self.bin_lines) - 1):
                if vi % 2 == 1:
                    axes[3].axvspan(self.bin_lines[vi], self.bin_lines[vi + 1], color='#F8FAFC', zorder=0)
            axes[3].vlines(self.bin_lines, 0, max_y_disp, color='#CBD5E1', linewidth=0.9, zorder=1)
            mids = [0.5 * (self.bin_lines[vi] + self.bin_lines[vi + 1]) for vi in range(len(self.bin_lines) - 1)]
            axes[3].set_xticks(mids)
            axes[3].set_xticklabels(['V%d' % (vi + 1) for vi in range(len(mids))], fontsize=7.5)
        cur_d, cur_c, tr_d, tr_c, m_segs, m_cols = _dots_frame_data(check_rel)
        dots_trail_sc = axes[3].scatter(
            tr_d[:, 0], tr_d[:, 1],
            c=tr_c if len(tr_c) else '#94A3B8',
            s=14, edgecolors='none', zorder=2,
        )
        dots_sc = axes[3].scatter(
            cur_d[:, 0], cur_d[:, 1],
            c=cur_c if len(cur_c) else '#2563EB',
            edgecolors='#FFFFFF', linewidths=0.7, s=36, zorder=4,
        )
        dots_mean_lc = LineCollection(m_segs, colors=m_cols, linewidths=1.8, zorder=3)
        axes[3].add_collection(dots_mean_lc)
        axes[3].set_xlim(0, w_roi)
        axes[3].set_ylim(0, max_y_disp)
        axes[3].set_title(
            ("纯坐标点视图（帧 #%d · 无背景）" % display_abs) if is_zh else ("Dots-Only Coordinates (Frame #%d)" % display_abs),
            fontsize=9.5, fontweight='bold', color='#0F172A', pad=6,
        )
        axes[3].set_ylabel(('高度 (cm)' if use_cm else '高度 (px)') if is_zh else ('Height (cm)' if use_cm else 'Height (px)'),
                           fontsize=8.5, color='#475569')
        _style_chart_ax(axes[3])
        axes[3].xaxis.grid(False)

        ## Subplot 4: Per-Vial Climbing Velocity Bar Chart (replaces Signal Distribution!)
        summary_bar = self.get_vial_speeds_summary()
        unit_bar = summary_bar['unit_zh'] if is_zh else summary_bar['unit_en']
        v_items_bar = [it for it in summary_bar['items'] if not it['is_all']]
        if v_items_bar:
            b_labels = ['V%d' % it['vial_idx'] for it in v_items_bar]
            b_vals = [float(it['slope']) for it in v_items_bar]
            b_cols = [tuple(c / 255.0 for c in it['rgb']) for it in v_items_bar]
            x_pos = np.arange(len(v_items_bar))
            bars = axes[4].bar(x_pos, b_vals, color=b_cols, width=0.62, edgecolor='#FFFFFF', linewidth=0.6, zorder=3)
            max_v = max(b_vals) if b_vals else 1.0
            min_v = min(0.0, min(b_vals)) if b_vals else 0.0
            pad_top = max(0.05, max_v * 0.24) if max_v > 0 else 0.5
            axes[4].set_ylim(min_v, max_v + pad_top)
            lbl_fs = 7.0 if len(v_items_bar) > 8 else 7.8
            for b, val in zip(bars, b_vals):
                y_txt = max(0.0, val) + max(0.015, max_v * 0.025)
                axes[4].text(
                    b.get_x() + b.get_width() / 2.0, y_txt,
                    '%.2f' % val,
                    ha='center', va='bottom', fontsize=lbl_fs, fontweight='bold', color='#1E293B',
                )
            finite_vals = [v for v in b_vals if np.isfinite(v)]
            if finite_vals:
                mean_bar = float(np.mean(finite_vals))
                mean_lbl = ('均值 %.2f' % mean_bar) if is_zh else ('Mean %.2f' % mean_bar)
                axes[4].axhline(mean_bar, color='#EF4444', linestyle='--', linewidth=1.3, alpha=0.85, zorder=4, label=mean_lbl)
                axes[4].legend(loc='upper right', frameon=False, fontsize=7.5)
            axes[4].set_xticks(x_pos)
            axes[4].set_xticklabels(b_labels, fontsize=7.5 if len(v_items_bar) > 8 else 8.2)
        axes[4].set_title(
            '每管攀爬速度柱状图' if is_zh else 'Climbing Velocity by Vial',
            fontsize=9.5, fontweight='bold', color='#0F172A', pad=6,
        )
        axes[4].set_ylabel(('速度 (%s)' if is_zh else 'Velocity (%s)') % unit_bar, fontsize=8.5, color='#475569')
        _style_chart_ax(axes[4])
        axes[4].xaxis.grid(False)

        ## Subplot 2 (Mean y-position) & Subplot 5 (Flies per frame) — reusing cached self.result!
        ## In Mode 2 (half_to_top) / Mode 3 (fixed_sec), truncate curves cleanly at stop_f!
        convert_x = self.frame_rate if self.convert_to_cm_sec else 1.0
        convert_y = self.pixel_to_cm if self.convert_to_cm_sec else 1.0
        t_mode = getattr(self, 'timing_mode', 'per_vial')
        stop_f = self.get_active_stop_frame()

        max_count = 1
        frame_min = float(self.df_filtered['frame'].min()) if len(self.df_filtered) else 0
        raw_f_max = float(self.df_filtered['frame'].max()) if len(self.df_filtered) else 1
        frame_max = float(min(raw_f_max, stop_f)) if stop_f is not None else raw_f_max

        for V in range(1, self.vials + 1):
            if V not in self.vial or self.vial[V].empty:
                continue
            color = self.color_list[V - 1]
            _df = self.vial[V]

            if V in self.result:
                begin = int(self.result[V][1])
                end = int(self.result[V][2])
            else:
                begin, end = 0, int(self.window)

            grouped = _df.groupby('frame', sort=True)['y'].agg(['mean', 'count'])
            fr = grouped.index.to_numpy(dtype=np.float64)
            ym = grouped['mean'].to_numpy(dtype=np.float64)
            cnt = grouped['count'].to_numpy(dtype=np.float64)
            if stop_f is not None:
                keep = fr <= stop_f
                fr = fr[keep]
                ym = ym[keep]
                cnt = cnt[keep]
            if len(fr) == 0:
                continue
            seg = (fr >= begin) & (fr <= end)

            if len(cnt) > 0:
                max_count = max(max_count, float(cnt.max()))

            ## Subplot 5: Flies detected per frame
            axes[5].plot(fr, cnt, alpha=.3, color=color, label='')
            if seg.any():
                axes[5].plot(fr[seg], cnt[seg], color=color, alpha=.85, linewidth=1.6)
                axes[5].hlines(np.median(cnt[seg]), frame_min, frame_max,
                               linestyle='--', alpha=.7, color=color)

            ## Subplot 2: Mean vertical position over time
            vial_lbl = ('管 %d' % V) if is_zh else ('Vial %d' % V)
            axes[2].plot(fr / convert_x, ym / convert_y, alpha=.3, color=color, label='')
            if seg.any():
                axes[2].plot(fr[seg] / convert_x, ym[seg] / convert_y,
                             color=color, linewidth=1.8, label=vial_lbl)

        ncol = 3 if self.vials > 10 else (2 if self.vials > 5 else 1)

        axes[5].set_title('每帧检测果蝇数' if is_zh else 'Flies detected per frame', fontsize=9.5, fontweight='bold', color='#0F172A', pad=6)
        axes[5].set_ylabel('检测数量' if is_zh else 'Flies detected', fontsize=8.5, color='#475569')
        axes[5].set_xlabel('帧号（相对剪切起点）' if is_zh else 'Frame (from clip start)', fontsize=8.5, color='#475569')
        axes[5].set_ylim(bottom=0, top=max_count * 1.2)
        if stop_f is not None:
            axes[5].set_xlim(left=0, right=max(1, stop_f))
        custom_lines = [
            Line2D([0], [0], color='#334155', linestyle='--', alpha=.9),
            Line2D([0], [0], color='#334155', linestyle='-', alpha=.5),
        ]
        axes[5].legend(
            custom_lines,
            ['中位数', '全部帧'] if is_zh else ['Median', 'All frames'],
            frameon=False, fontsize='x-small', ncol=ncol,
        )
        _style_chart_ax(axes[5])

        if is_zh:
            label_x, label_y = ('时间 (秒)', '(cm)') if self.convert_to_cm_sec else ('帧号', '(像素)')
            if t_mode == 'half_to_top' and stop_f is not None:
                v_tr = getattr(self, 'stop_trigger_vial', None)
                if getattr(self, 'stop_reached', False) and v_tr:
                    curve_title = '平均攀爬高度（T50 止 @ %.2fs · V%d）' % (stop_f / convert_x, v_tr) if self.convert_to_cm_sec else ('平均攀爬高度（T50 止 @ #%d · V%d）' % (stop_f, v_tr))
                else:
                    curve_title = '平均攀爬高度（同时间窗 %.2fs）' % (stop_f / convert_x) if self.convert_to_cm_sec else ('平均攀爬高度（同时间窗 #%d）' % stop_f)
            elif t_mode == 'fixed_sec' and stop_f is not None:
                curve_title = '平均攀爬高度（固定前 %.1fs）' % (stop_f / float(self.frame_rate))
            else:
                curve_title = '平均攀爬高度变化（加粗=最佳线性段）'
            axes[2].set_title(curve_title, fontsize=9.5, fontweight='bold', color='#0F172A', pad=6)
            axes[2].set_ylabel('平均高度 %s' % label_y, fontsize=8.5, color='#475569')
            axes[2].set_xlabel(label_x, fontsize=8.5, color='#475569')
        else:
            label_x, label_y = ('Seconds', '(cm)') if self.convert_to_cm_sec else ('Frames', '(pixels)')
            if t_mode == 'half_to_top' and stop_f is not None:
                v_tr = getattr(self, 'stop_trigger_vial', None)
                if getattr(self, 'stop_reached', False) and v_tr:
                    curve_title = ('Mean y-position (T50 @ %.2fs · V%d)' % (stop_f / convert_x, v_tr)) if self.convert_to_cm_sec else ('Mean y-position (T50 @ #%d · V%d)' % (stop_f, v_tr))
                else:
                    curve_title = ('Mean y-position (Same window %.2fs)' % (stop_f / convert_x)) if self.convert_to_cm_sec else ('Mean y-position (Same window #%d)' % stop_f)
            elif t_mode == 'fixed_sec' and stop_f is not None:
                curve_title = 'Mean y-position (Fixed %.1fs)' % (stop_f / float(self.frame_rate))
            else:
                curve_title = 'Mean vertical position over time'
            axes[2].set_title(curve_title, fontsize=9.5, fontweight='bold', color='#0F172A', pad=6)
            axes[2].set_ylabel('Mean y-position %s' % label_y, fontsize=8.5, color='#475569')
            axes[2].set_xlabel(label_x, fontsize=8.5, color='#475569')
        if stop_f is not None:
            axes[2].set_xlim(left=0, right=max(1.0, stop_f) / convert_x)
        axes[2].legend(frameon=False, fontsize='x-small', ncol=ncol)
        _style_chart_ax(axes[2])

        ## Live playhead cursor lines on Subplot 2 & Subplot 5
        cursor_curve = axes[2].axvline(check_rel / convert_x, color='#0F172A', linestyle=':', linewidth=1.2, alpha=0.7)
        cursor_count = axes[5].axvline(check_rel, color='#0F172A', linestyle=':', linewidth=1.2, alpha=0.7)

        return {
            'check_ax': axes[1],
            'check_im': check_im,
            'true_sc': true_sc,
            'false_sc': false_sc,
            'dots_ax': axes[3],
            'dots_sc': dots_sc,
            'dots_trail_sc': dots_trail_sc,
            'dots_mean_lc': dots_mean_lc,
            'dots_h_roi': h_roi,
            'dots_px_cm': px_cm_val,
            'cursor_curve': cursor_curve,
            'cursor_count': cursor_count,
            'spots_true_by_frame': spots_true_by_frame,
            'spots_false_by_frame': spots_false_by_frame,
            'convert_x': convert_x,
        }

    def update_results_check_frame(self, artists, abs_frame, lang='en'):
        """Fast in-place update of Subplot 1 (Check Frame), Subplot 3 (Dots-Only) & curve cursors while scrubbing."""
        if not artists or not hasattr(self, 'clean_stack'):
            return None
        is_zh = (lang == 'zh')
        stop_cap = self.get_active_stop_frame()
        max_rel_idx = min(self.clean_stack.shape[0] - 1, int(stop_cap)) if stop_cap is not None else (self.clean_stack.shape[0] - 1)
        rel = max(0, min(int(abs_frame) - int(self.crop_0), max_rel_idx))
        display_abs = int(self.crop_0) + rel

        artists['check_im'].set_data(self.clean_stack[rel])
        artists['check_ax'].set_title(
            ("检查帧 #%d（彩圈=有效目标 · 蓝+=过滤噪点）" % display_abs) if is_zh else ('Check Frame: %d' % display_abs),
            fontsize=9.5, fontweight='bold', color='#0F172A', pad=6,
        )

        empty_xy = np.empty((0, 2), dtype=np.float64)
        f_xy = artists['spots_false_by_frame'].get(rel, empty_xy)
        artists['false_sc'].set_offsets(f_xy)

        t_xy, t_vials = artists['spots_true_by_frame'].get(rel, (empty_xy, np.empty((0,), dtype=np.int32)))
        artists['true_sc'].set_offsets(t_xy)
        if len(t_vials) > 0:
            t_colors = [self.color_list[max(0, min(int(v) - 1, len(self.color_list) - 1))] for v in t_vials]
            artists['true_sc'].set_edgecolors(t_colors)
        else:
            t_colors = []
            artists['true_sc'].set_edgecolors('none')

        # Update Subplot 3: Dots-Only Coordinates View in-place!
        if 'dots_sc' in artists:
            h_roi = artists['dots_h_roi']
            px_cm_val = artists['dots_px_cm']
            if len(t_xy) > 0:
                tx_st = self._straighten_dots_x(t_xy[:, 0], t_xy[:, 1], t_vials)
                cur_disp = np.column_stack([tx_st, np.clip(h_roi - t_xy[:, 1], 0.0, h_roi) / px_cm_val])
                artists['dots_sc'].set_offsets(cur_disp)
                artists['dots_sc'].set_facecolors(t_colors)
            else:
                cur_disp = empty_xy
                artists['dots_sc'].set_offsets(empty_xy)

            tr_pts, tr_cols = [], []
            for lag in range(5, 0, -1):
                p_xy, p_v = artists['spots_true_by_frame'].get(rel - lag, (empty_xy, np.empty((0,), dtype=np.int32)))
                if len(p_xy) > 0:
                    px_st = self._straighten_dots_x(p_xy[:, 0], p_xy[:, 1], p_v)
                    tr_pts.append(np.column_stack([px_st, np.clip(h_roi - p_xy[:, 1], 0.0, h_roi) / px_cm_val]))
                    alpha_l = 0.42 * (1.0 - lag / 6.0)
                    for v in p_v:
                        rgba = self.color_list[max(0, min(int(v) - 1, len(self.color_list) - 1))]
                        tr_cols.append((rgba[0], rgba[1], rgba[2], alpha_l))
            if tr_pts:
                artists['dots_trail_sc'].set_offsets(np.vstack(tr_pts))
                artists['dots_trail_sc'].set_facecolors(tr_cols)
            else:
                artists['dots_trail_sc'].set_offsets(empty_xy)

            mean_segs, mean_cols = [], []
            if len(cur_disp) > 0 and len(self.bin_lines) >= 2:
                for vi in range(1, min(int(self.vials), len(self.bin_lines) - 1) + 1):
                    m_v = (t_vials == vi)
                    if m_v.any():
                        my = float(np.mean(cur_disp[m_v, 1]))
                        xa = float(self.bin_lines[vi - 1]) + 4.0
                        xb = float(self.bin_lines[vi]) - 4.0
                        if xb > xa:
                            mean_segs.append([(xa, my), (xb, my)])
                            rgba = self.color_list[max(0, min(vi - 1, len(self.color_list) - 1))]
                            mean_cols.append((rgba[0], rgba[1], rgba[2], 0.9))
            artists['dots_mean_lc'].set_segments(mean_segs)
            artists['dots_mean_lc'].set_color(mean_cols)
            artists['dots_ax'].set_title(
                ("纯坐标点视图（帧 #%d · 无背景）" % display_abs) if is_zh else ("Dots-Only Coordinates (Frame #%d)" % display_abs),
                fontsize=9.5, fontweight='bold', color='#0F172A', pad=6,
            )

        x_cur = rel / artists['convert_x']
        artists['cursor_curve'].set_xdata([x_cur, x_cur])
        artists['cursor_count'].set_xdata([rel, rel])
        return display_abs

    def get_vial_speeds_summary(self):
        """Return structured per-vial climbing speeds & timing metadata for the Results UI & exports."""
        unit_zh = 'cm/s' if self.convert_to_cm_sec else '像素/帧'
        unit_en = 'cm/s' if self.convert_to_cm_sec else 'px/frame'
        t_mode = getattr(self, 'timing_mode', 'per_vial')
        stop_rel = self.get_active_stop_frame()
        fps = max(1.0, float(getattr(self, 'frame_rate', 25.0) or 25.0))
        fixed_s = float(getattr(self, 'fixed_duration_sec', 5.0) or 5.0)
        meta = {
            'timing_mode': t_mode,
            'fixed_duration_sec': round(fixed_s, 2),
            'stop_frame_rel': stop_rel,
            'stop_abs_frame': (int(self.crop_0) + int(stop_rel)) if stop_rel is not None else None,
            'stop_sec': round(float(stop_rel) / fps, 2) if stop_rel is not None else None,
            'stop_trigger_vial': getattr(self, 'stop_trigger_vial', None),
            'stop_reached': bool(getattr(self, 'stop_reached', False)),
        }
        items = []
        if not hasattr(self, 'result') or not self.result:
            return {'unit_zh': unit_zh, 'unit_en': unit_en, 'items': items, **meta}

        for idx in sorted(self.result.keys()):
            row = self.result[idx]
            is_all = (idx == self.vials + 1)
            raw_slope = float(row[3]) if row[3] is not None else 0.0
            conv_slope = round(raw_slope * float(self.conversion_factor), 4)
            r_val = round(float(row[5]), 4) if row[5] is not None else 0.0
            f0, f1 = int(row[1]), int(row[2])
            if is_all:
                rgb = (0.15, 0.20, 0.28)
            else:
                rgba = self.color_list[max(0, min(idx - 1, len(self.color_list) - 1))]
                rgb = (rgba[0], rgba[1], rgba[2])
            items.append({
                'vial_idx': idx,
                'vial_id': str(row[0]),
                'is_all': is_all,
                'slope': conv_slope,
                'r_value': r_val,
                'first_frame': f0,
                'last_frame': f1,
                'rgb': tuple(int(round(c * 255)) for c in rgb),
            })
        return {'unit_zh': unit_zh, 'unit_en': unit_en, 'items': items, **meta}

    def export_coordinates_excel(self, output_path, lang='en'):
        """Export full per-time-point fly coordinates & per-frame means to a multi-sheet Excel workbook (.xlsx).

        Sheets:
          1. Filtered_Coords: Legacy FreeClimber every-spot (x, y) coordinates at every frame/time point
             (plus calibrated x_cm / y_cm and in_analysis_window flag).
          2. Per_Frame_Mean: Pivot table of each vial's mean vertical height & fly count per frame.
          3. Slopes: Per-vial and pooled velocity regression summary.
        """
        if not hasattr(self, 'df_filtered') or self.df_filtered is None:
            raise RuntimeError("Please run parameter testing before exporting coordinates.")

        try:
            import openpyxl
        except ImportError:
            # Graceful CSV fallback if openpyxl unavailable
            csv_path = os.path.splitext(output_path)[0] + '.filtered.csv'
            self.df_filtered.to_csv(csv_path, index=False, encoding='utf-8-sig')
            return csv_path

        is_zh = (lang == 'zh')
        use_cm = bool(self.convert_to_cm_sec)
        px_cm = float(self.pixel_to_cm) if float(getattr(self, 'pixel_to_cm', 1.0) or 1.0) > 0 else 1.0
        fps = max(1.0, float(getattr(self, 'frame_rate', 25.0) or 25.0))
        c0 = int(getattr(self, 'crop_0', 0))
        t_mode = getattr(self, 'timing_mode', 'per_vial')
        stop_f = self.get_active_stop_frame()

        df_f = self.df_filtered.copy()
        df_f['abs_frame'] = df_f['frame'].astype(int) + c0
        df_f['t_sec'] = (df_f['frame'].astype(float) / fps).round(4)
        df_f['x_px'] = df_f['x'].astype(float).round(2)
        df_f['y_px'] = df_f['y'].astype(float).round(2)
        df_f['x_cm'] = (df_f['x_px'] / px_cm).round(3)
        df_f['y_cm'] = (df_f['y_px'] / px_cm).round(3)
        if stop_f is not None:
            df_f['in_window'] = (df_f['frame'].astype(int) <= int(stop_f)).astype(int)
        else:
            df_f['in_window'] = 1

        # Use write_only=True so even 50,000+ coordinate rows export in < 1s with minimal RAM!
        wb = openpyxl.Workbook(write_only=True)

        # ---- Sheet 1: All time-point individual fly coordinates ----
        ws1 = wb.create_sheet(title='有效坐标明细' if is_zh else 'Filtered_Coords')
        meta_cols = [k for k in getattr(self, 'file_details', {}).keys() if k in df_f.columns]
        if is_zh:
            hdr1 = ['管号', '相对帧', '视频帧号', '时间(s)', 'X(px)', 'Y高度(px)', 'X(cm)', 'Y高度(cm)', '在分析窗内'] + meta_cols
        else:
            hdr1 = ['vial', 'frame', 'abs_frame', 't_sec', 'x_px', 'y_px', 'x_cm', 'y_cm', 'in_window'] + meta_cols
        ws1.append(hdr1)

        out_cols = ['vial', 'frame', 'abs_frame', 't_sec', 'x_px', 'y_px', 'x_cm', 'y_cm', 'in_window'] + meta_cols
        for row_t in df_f[out_cols].itertuples(index=False, name=None):
            ws1.append(list(row_t))

        # ---- Sheet 2: Per-frame mean vertical height per vial (ready for Prism / Excel line charts!) ----
        ws2 = wb.create_sheet(title='各帧均值高度' if is_zh else 'Per_Frame_Mean')
        n_v = max(1, int(self.vials))
        y_col = 'y_cm' if use_cm else 'y_px'
        y_unit = 'cm' if use_cm else 'px'
        if is_zh:
            hdr2 = ['相对帧', '视频帧号', '时间(s)', '在分析窗内'] + [
                '管%d_均高(%s)' % (v, y_unit) for v in range(1, n_v + 1)
            ] + ['管%d_果蝇数' % v for v in range(1, n_v + 1)]
        else:
            hdr2 = ['frame', 'abs_frame', 't_sec', 'in_window'] + [
                'Vial_%d_mean_%s' % (v, y_unit) for v in range(1, n_v + 1)
            ] + ['Vial_%d_count' % v for v in range(1, n_v + 1)]
        ws2.append(hdr2)

        if not df_f.empty:
            piv_mean = df_f.pivot_table(index='frame', columns='vial', values=y_col, aggfunc='mean')
            piv_cnt = df_f.pivot_table(index='frame', columns='vial', values=y_col, aggfunc='count')
            for fr in sorted(piv_mean.index.tolist()):
                fr_i = int(fr)
                in_w = 1 if (stop_f is None or fr_i <= int(stop_f)) else 0
                means_row = []
                cnts_row = []
                for v in range(1, n_v + 1):
                    mv = piv_mean.at[fr, v] if v in piv_mean.columns else np.nan
                    cv = piv_cnt.at[fr, v] if v in piv_cnt.columns else np.nan
                    means_row.append(round(float(mv), 4) if pd.notna(mv) else None)
                    cnts_row.append(int(cv) if pd.notna(cv) else 0)
                ws2.append([fr_i, fr_i + c0, round(fr_i / fps, 4), in_w] + means_row + cnts_row)

        # ---- Sheet 3: Slopes summary ----
        ws3 = wb.create_sheet(title='速度拟合' if is_zh else 'Slopes')
        if hasattr(self, 'df_slopes') and self.df_slopes is not None and not self.df_slopes.empty:
            slp_df = self.df_slopes.copy()
            slp_df['timing_mode'] = t_mode
            slp_df['unit'] = 'cm/s' if use_cm else 'px/frame'
            slp_df['px_per_cm'] = round(px_cm, 2)
            slp_df['fps'] = round(fps, 2)
            ws3.append(list(slp_df.columns))
            for row_t in slp_df.itertuples(index=False, name=None):
                ws3.append(list(row_t))

        tmp_p = output_path + '.tmp.xlsx'
        wb.save(tmp_p)
        os.replace(tmp_p, output_path)
        return output_path

    def export_tracking_overlay_video(self, output_path, fps=None, trail_len=6, progress_cb=None):
        """Export an MP4 video showing the original video ROI with colored tracking circles on every fly."""
        if cv2 is None:
            raise RuntimeError("OpenCV (cv2) is required to export tracking videos.")
        if not hasattr(self, 'df_big') or not hasattr(self, 'clean_stack'):
            raise RuntimeError("Please run parameter testing before exporting tracking videos.")

        n_frames = self.clean_stack.shape[0]
        stop_f = self.get_active_stop_frame()
        if stop_f is not None:
            n_frames = min(n_frames, int(stop_f) + 1)
        h, w = int(self.h), int(self.w)
        out_fps = float(fps) if (fps and float(fps) > 0) else float(getattr(self, 'frame_rate', 25) or 25)

        # Scale up small ROIs cleanly so overlays and labels stay crisp HD
        scale = max(1.0, min(2.0, 1280.0 / max(1, w)))
        out_w = max(2, int(round(w * scale)) // 2 * 2)
        hud_h = 44
        out_h = max(2, (int(round(h * scale)) + hud_h) // 2 * 2)
        roi_out_h = out_h - hud_h

        # Pre-index true spots by relative frame (keep exact video x,y on original slanted frame!)
        spots_true = self.df_big[self.df_big['True_particle']]
        by_frame = {}
        if len(spots_true) > 0:
            for fr_i, grp in spots_true.groupby('frame'):
                by_frame[int(fr_i)] = list(zip(
                    grp['x'].to_numpy(dtype=np.float64),
                    grp['y'].to_numpy(dtype=np.float64),
                    grp['vial'].to_numpy(dtype=np.int32),
                ))

        # Vial colors in BGR for OpenCV
        bgr_colors = []
        for rgba in self.color_list:
            bgr_colors.append((int(rgba[2] * 255), int(rgba[1] * 255), int(rgba[0] * 255)))

        # Stream original color frames for crisp RGB background
        cap = cv2.VideoCapture(self.video_file)
        use_color = cap.isOpened()
        if use_color and self.crop_0 > 0:
            for _ in range(int(self.crop_0)):
                if not cap.read()[0]:
                    use_color = False
                    break

        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        writer = cv2.VideoWriter(output_path, fourcc, out_fps, (out_w, out_h))
        if not writer.isOpened():
            if cap.isOpened():
                cap.release()
            raise RuntimeError("Could not create video file: %s" % output_path)

        try:
            x0, y0 = int(self.x), int(self.y)
            sx = out_w / float(max(1, w))
            sy = roi_out_h / float(max(1, h))
            lt_d, lb_d = self._get_divider_top_bot()
            bin_xs_t = [int(round(bx * sx)) for bx in lt_d]
            bin_xs_b = [int(round(bx * sx)) for bx in lb_d]

            for i in range(n_frames):
                roi_bgr = None
                if use_color:
                    ret, raw_f = cap.read()
                    if ret:
                        roi_bgr = raw_f[y0:y0 + h, x0:x0 + w]
                    else:
                        use_color = False
                if roi_bgr is None or roi_bgr.size == 0:
                    gray_u8 = np.clip(self.clean_stack[i], 0, 255).astype(np.uint8)
                    roi_bgr = cv2.cvtColor(gray_u8, cv2.COLOR_GRAY2BGR)

                resized = cv2.resize(roi_bgr, (out_w, roi_out_h), interpolation=cv2.INTER_LINEAR)

                # Vial divider lines (vertical or perspective-slanted)
                for bxt, bxb in zip(bin_xs_t, bin_xs_b):
                    cv2.line(resized, (bxt, 0), (bxb, roi_out_h), (255, 255, 255), 1, cv2.LINE_AA)

                # Faint trailing dots from recent frames
                if trail_len > 0:
                    for lag in range(trail_len, 0, -1):
                        prev_pts = by_frame.get(i - lag)
                        if not prev_pts:
                            continue
                        r_trail = max(2, int(round(3.0 * (1.0 - lag / float(trail_len + 2)))))
                        for px, py, v in prev_pts:
                            col = bgr_colors[max(0, min(v - 1, len(bgr_colors) - 1))]
                            cv2.circle(resized, (int(round(px * sx)), int(round(py * sy))), r_trail, col, -1, cv2.LINE_AA)

                # Current frame tracked spots (crisp colored ring + center dot)
                cur_pts = by_frame.get(i, [])
                r_ring = max(6, int(round(max(4, self.diameter) * 0.85 * sx)))
                for px, py, v in cur_pts:
                    cx, cy = int(round(px * sx)), int(round(py * sy))
                    col = bgr_colors[max(0, min(v - 1, len(bgr_colors) - 1))]
                    cv2.circle(resized, (cx, cy), r_ring, col, 2, cv2.LINE_AA)
                    cv2.circle(resized, (cx, cy), 2, (255, 255, 255), -1, cv2.LINE_AA)

                # Compose clean HUD bar on top + ROI below
                canvas = np.full((out_h, out_w, 3), 24, dtype=np.uint8)
                canvas[hud_h:, :] = resized
                abs_f = int(self.crop_0) + i
                t_sec = i / out_fps
                hud_txt = "FreeClimber Tracking  |  Frame %d (%.2fs)  |  Detected: %d" % (abs_f, t_sec, len(cur_pts))
                cv2.putText(canvas, hud_txt, (16, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (240, 245, 250), 1, cv2.LINE_AA)

                writer.write(canvas)
                if progress_cb is not None and (i % 8 == 0 or i == n_frames - 1):
                    progress_cb(i + 1, n_frames)
            return n_frames
        finally:
            writer.release()
            if cap.isOpened():
                cap.release()

    def export_dots_only_video(self, output_path, fps=None, trail_len=8, lang='zh', progress_cb=None):
        """Export a clean background-free MP4 showing ONLY tracked fly dots climbing on coordinate axes."""
        if cv2 is None:
            raise RuntimeError("OpenCV (cv2) is required to export coordinate videos.")
        if not hasattr(self, 'df_big') or not hasattr(self, 'clean_stack'):
            raise RuntimeError("Please run parameter testing before exporting coordinate videos.")

        n_frames = self.clean_stack.shape[0]
        stop_f = self.get_active_stop_frame()
        if stop_f is not None:
            n_frames = min(n_frames, int(stop_f) + 1)
        w_roi, h_roi = float(max(1, self.w)), float(max(1, self.h))
        out_fps = float(fps) if (fps and float(fps) > 0) else float(getattr(self, 'frame_rate', 25) or 25)

        out_w, out_h = 1280, 720
        pad_l, pad_r, pad_t, pad_b = 88, 40, 62, 58
        plot_w = out_w - pad_l - pad_r
        plot_h = out_h - pad_t - pad_b

        spots_true = self.df_big[self.df_big['True_particle']]
        by_frame = {}
        if len(spots_true) > 0:
            for fr_i, grp in spots_true.groupby('frame'):
                gx = grp['x'].to_numpy(dtype=np.float64)
                gy = grp['y'].to_numpy(dtype=np.float64)
                gv = grp['vial'].to_numpy(dtype=np.int32)
                gx_st = self._straighten_dots_x(gx, gy, gv)
                by_frame[int(fr_i)] = list(zip(gx_st, gy, gv))

        bgr_colors = []
        for rgba in self.color_list:
            bgr_colors.append((int(rgba[2] * 255), int(rgba[1] * 255), int(rgba[0] * 255)))

        # Pre-render static minimalist white coordinate grid template once!
        base = np.full((out_h, out_w, 3), 255, dtype=np.uint8)
        # Subtle header bar
        cv2.rectangle(base, (0, 0), (out_w, 48), (248, 250, 252), -1)
        cv2.line(base, (0, 48), (out_w, 48), (226, 232, 240), 1)

        # Alternating subtle vial bands
        bin_px = [pad_l + int(round((bx / w_roi) * plot_w)) for bx in self.bin_lines]
        for vi in range(len(bin_px) - 1):
            x_a, x_b = bin_px[vi], bin_px[vi + 1]
            if vi % 2 == 1:
                cv2.rectangle(base, (x_a, pad_t), (x_b, pad_t + plot_h), (248, 250, 252), -1)
            mid_x = (x_a + x_b) // 2
            lbl = "Vial %d" % (vi + 1)
            cv2.putText(base, lbl, (mid_x - 24, out_h - 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (71, 85, 105), 1, cv2.LINE_AA)
        for bx in bin_px:
            cv2.line(base, (bx, pad_t), (bx, pad_t + plot_h), (203, 213, 225), 1, cv2.LINE_AA)

        # Horizontal gridlines & Y-axis labels (0 at bottom -> max height at top)
        use_cm = bool(self.convert_to_cm_sec)
        max_y_val = (h_roi / float(self.pixel_to_cm)) if use_cm else h_roi
        y_unit = 'cm' if use_cm else 'px'
        n_yticks = 5
        for k in range(n_yticks + 1):
            frac = k / float(n_yticks)
            py = pad_t + plot_h - int(round(frac * plot_h))
            cv2.line(base, (pad_l, py), (pad_l + plot_w, py), (226, 232, 240), 1, cv2.LINE_AA)
            val = frac * max_y_val
            ytxt = ("%.1f %s" % (val, y_unit)) if use_cm else ("%d" % int(round(val)))
            cv2.putText(base, ytxt, (14, py + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (100, 116, 139), 1, cv2.LINE_AA)

        # Crisp plot border axes
        cv2.line(base, (pad_l, pad_t), (pad_l, pad_t + plot_h), (100, 116, 139), 2)
        cv2.line(base, (pad_l, pad_t + plot_h), (pad_l + plot_w, pad_t + plot_h), (100, 116, 139), 2)

        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        writer = cv2.VideoWriter(output_path, fourcc, out_fps, (out_w, out_h))
        if not writer.isOpened():
            raise RuntimeError("Could not create video file: %s" % output_path)

        try:
            for i in range(n_frames):
                canvas = base.copy()

                # Trailing dots (faded toward white background)
                for lag in range(trail_len, 0, -1):
                    prev_pts = by_frame.get(i - lag)
                    if not prev_pts:
                        continue
                    alpha = 0.55 * (1.0 - lag / float(trail_len + 1))
                    r_tr = max(2, int(round(4.5 * (1.0 - lag / float(trail_len + 2)))))
                    for px, py, v in prev_pts:
                        # Image y=0 is top, y=h_roi is bottom -> directly maps to plot top..bottom!
                        cx = pad_l + int(round((px / w_roi) * plot_w))
                        cy = pad_t + int(round((py / h_roi) * plot_h))
                        col = bgr_colors[max(0, min(v - 1, len(bgr_colors) - 1))]
                        faded = tuple(int(round(c * alpha + 255 * (1.0 - alpha))) for c in col)
                        cv2.circle(canvas, (cx, cy), r_tr, faded, -1, cv2.LINE_AA)

                # Current frame dots + per-vial mean height marker bar
                cur_pts = by_frame.get(i, [])
                vial_ys = {}
                for px, py, v in cur_pts:
                    cx = pad_l + int(round((px / w_roi) * plot_w))
                    cy = pad_t + int(round((py / h_roi) * plot_h))
                    col = bgr_colors[max(0, min(v - 1, len(bgr_colors) - 1))]
                    cv2.circle(canvas, (cx, cy), 7, (255, 255, 255), -1, cv2.LINE_AA)
                    cv2.circle(canvas, (cx, cy), 5, col, -1, cv2.LINE_AA)
                    vial_ys.setdefault(v, []).append(cy)

                for v, ys in vial_ys.items():
                    if 1 <= v <= len(bin_px) - 1 and ys:
                        mean_cy = int(round(float(np.mean(ys))))
                        col = bgr_colors[max(0, min(v - 1, len(bgr_colors) - 1))]
                        cv2.line(canvas, (bin_px[v - 1] + 6, mean_cy), (bin_px[v] - 6, mean_cy), col, 2, cv2.LINE_AA)

                # Header status text
                abs_f = int(self.crop_0) + i
                t_sec = i / out_fps
                title = "FreeClimber Coordinates View (Dots Only)  |  Frame %d (%.2fs)  |  Flies: %d" % (
                    abs_f, t_sec, len(cur_pts)
                )
                cv2.putText(canvas, title, (18, 31), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (15, 23, 42), 1, cv2.LINE_AA)

                writer.write(canvas)
                if progress_cb is not None and (i % 8 == 0 or i == n_frames - 1):
                    progress_cb(i + 1, n_frames)
            return n_frames
        finally:
            writer.release()

    def export_hd_images(self, out_dir, selected_keys, dpi=300, check_frame=None,
                         lang='zh', save_csvs=False, save_coords_xlsx=False, progress_cb=None):
        """Export user-selected high-resolution PNG photos (and optionally Excel/CSV coordinates) in a thread-safe manner."""
        if not hasattr(self, 'df_big') or not hasattr(self, 'clean_stack'):
            raise RuntimeError("Please run parameter testing before exporting HD images.")
        os.makedirs(out_dir, exist_ok=True)
        is_zh = (lang == 'zh')
        prefix = os.path.join(out_dir, self.name)
        saved_files = []

        tasks = list(selected_keys)
        if save_coords_xlsx:
            tasks.append('_coords_xlsx')
        if save_csvs:
            tasks.append('_csvs')
        total = max(1, len(tasks))

        for step_idx, key in enumerate(tasks, start=1):
            if progress_cb is not None:
                progress_cb(step_idx - 1, total, key)

            if key == 'summary_6panel':
                fig = Figure(figsize=(15, 9), facecolor='#FFFFFF')
                FigureCanvasAgg(fig)
                axes = [fig.add_subplot(2, 3, k) for k in range(1, 7)]
                self.render_parameter_testing_plots(axes, lang=lang, check_frame_override=check_frame)
                # Add cleanly wrapped per-vial speed summary banner on top (never clips even for 10+ vials!)
                summary = self.get_vial_speeds_summary()
                unit = summary['unit_zh'] if is_zh else summary['unit_en']
                v_its = [it for it in summary['items'] if not it['is_all']]
                v_slopes = [float(it['slope']) for it in v_its if np.isfinite(float(it['slope']))]
                hdr_line = ''
                if v_slopes:
                    mv = float(np.mean(v_slopes))
                    sdv = float(np.std(v_slopes, ddof=1)) if len(v_slopes) >= 2 else 0.0
                    t_m = summary.get('timing_mode', 'per_vial')
                    st_s = summary.get('stop_sec')
                    st_v = summary.get('stop_trigger_vial')
                    if is_zh:
                        if t_m == 'half_to_top' and st_s is not None:
                            m_txt = ('T50 半数达顶止 @ %.2fs (V%d)' % (st_s, st_v)) if (summary.get('stop_reached') and st_v) else ('同时间窗 %.2fs' % st_s)
                        elif t_m == 'fixed_sec' and st_s is not None:
                            m_txt = '固定前 %.1fs' % st_s
                        else:
                            m_txt = '全程各管独立窗'
                        hdr_line = '各管平均: %.3f ± %.3f %s  |  %s' % (mv, sdv, unit, m_txt)
                    else:
                        if t_m == 'half_to_top' and st_s is not None:
                            m_txt = ('T50 half-to-top @ %.2fs (V%d)' % (st_s, st_v)) if (summary.get('stop_reached') and st_v) else ('Same window %.2fs' % st_s)
                        elif t_m == 'fixed_sec' and st_s is not None:
                            m_txt = 'Fixed %.1fs' % st_s
                        else:
                            m_txt = 'Full clip (per-vial)'
                        hdr_line = 'Mean: %.3f ± %.3f %s  |  %s' % (mv, sdv, unit, m_txt)
                parts = [
                    ("%s: %.2f (R=%.2f)" % (('V%d' % it['vial_idx']), it['slope'], it['r_value']))
                    for it in v_its
                ]
                lines_sup = [hdr_line] if hdr_line else []
                chunk = 6 if len(parts) > 6 else max(1, len(parts))
                for ci in range(0, len(parts), chunk):
                    lines_sup.append('  |  '.join(parts[ci:ci + chunk]))
                if lines_sup:
                    fig.suptitle('\n'.join(lines_sup), fontsize=9.5, fontweight='bold', color='#0F172A', y=0.988)
                top_rect = 0.90 if len(lines_sup) >= 3 else 0.925
                fig.tight_layout(rect=[0, 0, 1, top_rect])
                out_p = prefix + '.summary_6panel_HD.png'
                fig.savefig(out_p, dpi=dpi, facecolor='#FFFFFF')
                fig.clf()
                saved_files.append(out_p)

            elif key == 'diagnostic':
                fig = Figure(figsize=(11, 8.5), facecolor='#FFFFFF')
                FigureCanvasAgg(fig)
                ax1 = fig.add_subplot(221)
                ax2 = fig.add_subplot(222)
                ax3 = fig.add_subplot(223)
                ax4 = fig.add_subplot(224)
                all_key = self.vials + 1
                if all_key in self.result:
                    begin, end = int(self.result[all_key][1]), int(self.result[all_key][2])
                else:
                    begin, end = 0, min(self.window, self.clean_stack.shape[0] - 1)
                spots = self.df_big[self.df_big['True_particle']]
                self.image_plot(df=spots, frame=begin, ax=ax1)
                self.image_plot(df=spots, frame=end, ax=ax2)
                self.image_plot(df=spots, frame=None, ax=ax4)
                self.loclin_plot(ax=ax3)
                fig.tight_layout()
                out_p = prefix + '.diagnostic_HD.png'
                fig.savefig(out_p, dpi=dpi, facecolor='#FFFFFF')
                fig.clf()
                saved_files.append(out_p)

            elif key == 'velocity_curve':
                fig = Figure(figsize=(11, 5.2), facecolor='#FFFFFF')
                FigureCanvasAgg(fig)
                ax_curve = fig.add_subplot(121)
                ax_bar = fig.add_subplot(122)
                self.loclin_plot(ax=ax_curve)
                if is_zh:
                    ax_curve.set_title('各管平均攀爬曲线（加粗=回归区间）', fontsize=11, fontweight='bold')
                summary = self.get_vial_speeds_summary()
                unit = summary['unit_zh'] if is_zh else summary['unit_en']
                v_items = [it for it in summary['items'] if not it['is_all']]
                if v_items:
                    labels = [(('管 %d' if is_zh else 'Vial %d') % it['vial_idx']) for it in v_items]
                    vals = [it['slope'] for it in v_items]
                    cols = [tuple(c / 255.0 for c in it['rgb']) for it in v_items]
                    bars = ax_bar.bar(labels, vals, color=cols, width=0.55, edgecolor='#FFFFFF')
                    for b, it in zip(bars, v_items):
                        ax_bar.text(
                            b.get_x() + b.get_width() / 2.0,
                            b.get_height() + max(0.02, max(vals) * 0.02),
                            "%.3f\n(R=%.3f)" % (it['slope'], it['r_value']),
                            ha='center', va='bottom', fontsize=8.5, color='#0F172A',
                        )
                    ax_bar.set_ylim(0, max(vals) * 1.25 if max(vals) > 0 else 1)
                ax_bar.set_title('每组果蝇攀爬速度' if is_zh else 'Climbing Velocity by Vial', fontsize=11, fontweight='bold')
                ax_bar.set_ylabel(('速度 (%s)' if is_zh else 'Velocity (%s)') % unit)
                ax_bar.spines['top'].set_visible(False)
                ax_bar.spines['right'].set_visible(False)
                ax_bar.grid(axis='y', linestyle='--', alpha=0.35)
                fig.tight_layout()
                out_p = prefix + '.velocity_HD.png'
                fig.savefig(out_p, dpi=dpi, facecolor='#FFFFFF')
                fig.clf()
                saved_files.append(out_p)

            elif key == 'check_frame':
                active_abs = int(check_frame) if check_frame is not None else int(self.check_frame)
                rel = max(0, min(active_abs - int(self.crop_0), self.clean_stack.shape[0] - 1))
                disp_abs = int(self.crop_0) + rel
                fig = Figure(figsize=(10, 6), facecolor='#FFFFFF')
                FigureCanvasAgg(fig)
                ax = fig.add_subplot(111)
                ax.imshow(self.clean_stack[rel], cmap=cm.Greys_r)
                sf = self.df_big[(~self.df_big['True_particle']) & (self.df_big['frame'] == rel)]
                st = self.df_big[(self.df_big['True_particle']) & (self.df_big['frame'] == rel)]
                if len(sf) > 0:
                    ax.scatter(sf['x'], sf['y'], color='#3B82F6', marker='+', s=45, alpha=0.7, label=('过滤噪点' if is_zh else 'Filtered'))
                if len(st) > 0:
                    cols = [self.color_list[max(0, min(int(v) - 1, len(self.color_list) - 1))] for v in st['vial']]
                    ax.scatter(st['x'], st['y'], facecolors='none', edgecolors=cols, marker='o', s=80, linewidths=1.8, label=('有效目标' if is_zh else 'Tracked'))
                self._draw_dividers_mpl(ax, x_off=0.0, y_top=0.0, y_bot=float(self.h), color='#FFFFFF', alpha=0.8, linewidth=1.2)
                ax.set_xlim(0, self.w)
                ax.set_ylim(self.h, 0)
                ax.set_title(
                    ("检查帧 #%d 粒子识别结果（有效 %d 只）" % (disp_abs, len(st))) if is_zh
                    else ("Check Frame #%d Detections (%d flies)" % (disp_abs, len(st))),
                    fontsize=12, fontweight='bold',
                )
                ax.legend(loc='upper right', framealpha=0.85)
                fig.tight_layout()
                out_p = prefix + '.frame_%d_HD.png' % disp_abs
                fig.savefig(out_p, dpi=dpi, facecolor='#FFFFFF')
                fig.clf()
                saved_files.append(out_p)

            elif key == 'roi':
                fig = Figure(figsize=(10, 7), facecolor='#FFFFFF')
                FigureCanvasAgg(fig)
                ax = fig.add_subplot(111)
                self.view_ROI(border=True, x0=self.x, x1=self.x + self.w, y0=self.y, y1=self.y + self.h, bin_lines=True, ax=ax)
                fig.tight_layout()
                out_p = prefix + '.ROI_HD.png'
                fig.savefig(out_p, dpi=dpi, facecolor='#FFFFFF')
                fig.clf()
                saved_files.append(out_p)

            elif key == 'processed':
                active_abs = int(check_frame) if check_frame is not None else int(self.check_frame)
                rel = max(0, min(active_abs - int(self.crop_0), self.clean_stack.shape[0] - 1))
                fig = self.display_images(self.clean_stack, self.background, self.spot_stack, frame=rel)
                out_p = prefix + '.processed_HD.png'
                fig.savefig(out_p, dpi=dpi, facecolor='#FFFFFF')
                fig.clf()
                saved_files.append(out_p)

            elif key == 'mass_signal':
                fig = Figure(figsize=(10.5, 4.4), facecolor='#FFFFFF')
                FigureCanvasAgg(fig)
                ax_m = fig.add_subplot(121)
                ax_s = fig.add_subplot(122)
                bins = 40
                counts_m, _, _ = ax_m.hist(self.df_big['mass'], bins=bins, color='#60A5FA', edgecolor='#FFFFFF', linewidth=0.4)
                ax_m.vlines(self.minmass, 0, counts_m.max() if len(counts_m) else 1, color='#EF4444', linewidth=1.8, linestyle='--',
                            label=('MinMass = %g' % self.minmass))
                ax_m.set_title('粒子质量分布 (Mass)' if is_zh else 'Mass Distribution', fontsize=11, fontweight='bold')
                ax_m.set_ylabel('数量' if is_zh else 'Counts')
                ax_m.legend(frameon=False, fontsize=9)
                ax_m.spines['top'].set_visible(False)
                ax_m.spines['right'].set_visible(False)
                ax_m.grid(True, linestyle='--', alpha=0.35)

                counts_s, _, _ = ax_s.hist(self.df_big['signal'], bins=bins, color='#34D399', edgecolor='#FFFFFF', linewidth=0.4)
                ax_s.vlines(self.threshold, 0, counts_s.max() if len(counts_s) else 1, color='#EF4444', linewidth=1.8, linestyle='--',
                            label=('Threshold = %g' % self.threshold))
                ax_s.set_title('信号强度分布 (Signal)' if is_zh else 'Signal Distribution', fontsize=11, fontweight='bold')
                ax_s.set_ylabel('数量' if is_zh else 'Counts')
                ax_s.legend(frameon=False, fontsize=9)
                ax_s.spines['top'].set_visible(False)
                ax_s.spines['right'].set_visible(False)
                ax_s.grid(True, linestyle='--', alpha=0.35)

                fig.tight_layout()
                out_p = prefix + '.mass_signal_HD.png'
                fig.savefig(out_p, dpi=dpi, facecolor='#FFFFFF')
                fig.clf()
                saved_files.append(out_p)

            elif key == 'spot_check':
                fig = self.spot_checker(self.df_big, metrics=['ecc', 'mass', 'signal'], alpha=0.15)
                out_p = prefix + '.spot_check_HD.png'
                fig.savefig(out_p, dpi=dpi, facecolor='#FFFFFF')
                fig.clf()
                saved_files.append(out_p)

            elif key == '_coords_xlsx':
                p_xlsx = prefix + '.coordinates.xlsx'
                actual_p = self.export_coordinates_excel(p_xlsx, lang=lang)
                saved_files.append(actual_p)

            elif key == '_csvs':
                p_raw = prefix + '.raw.csv'
                p_flt = prefix + '.filtered.csv'
                p_slp = prefix + '.slopes.csv'
                self.df_big.to_csv(p_raw, index=False)
                self.df_filtered.to_csv(p_flt, index=False)
                self.df_slopes.to_csv(p_slp, index=False)
                saved_files.extend([p_raw, p_flt, p_slp])

            if progress_cb is not None:
                progress_cb(step_idx, total, key)

        return saved_files

    ## Parameter testing is only used in the GUI
    def parameter_testing(self, variables, axes, save_outputs=False, progress_cb=None, lang='en'):
        '''Parameter testing in the GUI and done separately to account for plots with wx'''
        if self.debug:
            print('detector.parameter_testing')
        self.run_parameter_testing_compute(variables, save_outputs=save_outputs, progress_cb=progress_cb)
        self.render_parameter_testing_plots(axes, lang=lang)
        return
