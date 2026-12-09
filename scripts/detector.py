#!/usr/bin/env python
# -*- coding: utf-8 -*-

## File name : detector.py
## Created by: Adam N. Spierer
## Date      : December 2020
## Purpose   : Script contains main functions used in FreeClimber package, as well as added functionality

version = '0.6.0'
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
        '''Generate a null background image and subtract that from each frame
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
        n = sub.shape[0]
        mid = n // 2

        ## Fast exact median via np.partition (stays in uint8/float32 instead of float64)
        if sub.dtype == np.uint8:
            if n % 2 == 1:
                background = np.partition(sub, mid, axis=0)[mid].astype(np.int32)
            else:
                part = np.partition(sub, (mid - 1, mid), axis=0)
                background = (part[mid - 1].astype(np.int32) + part[mid].astype(np.int32)) // 2
        else:
            if n % 2 == 1:
                background = np.partition(sub, mid, axis=0)[mid].astype(np.int32)
            else:
                part = np.partition(sub, (mid - 1, mid), axis=0)
                background = ((part[mid - 1] + part[mid]) * 0.5).astype(np.int32)

        if self.debug:
            print('detector.subtract_background: dimensions:', background.shape)

        ## Subtracting the null background image from each individual frame (float32 saves 50% RAM)
        spot_stack = video_array.astype(np.float32) - background.astype(np.float32)
        return spot_stack, background

    ## Plots and views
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
            for item in self.bin_lines[:-1]:
                target.vlines(self.x + item, y0, y1, color='w', alpha=.8, linewidth=1)
            target.vlines(self.x + self.bin_lines[-1], y0, y1, color='w', alpha=.8,
                          linewidth=1, label='Vial boundaries')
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
        '''Auto-generates a signal threshold by finding the local minimum between two local
        maxima, or takes the average between 0 and the global maximum'''
        if self.debug:
            print('detector.find_threshold')

        hist_counts = np.histogram(x_array, bins=bins)[0]
        peaks = find_peaks(hist_counts)[0]
        if len(peaks) == 0:
            threshold = int(np.argmax(hist_counts))
        else:
            prominences = peak_prominences(hist_counts, peaks)
            found = find_peaks(hist_counts, prominence=np.max(prominences))[0]
            threshold = int(found[0]) if len(found) > 0 else int(peaks[0])
        if self.debug:
            print('                   Threshold =', threshold)
        return threshold

    def invert_y(self, spots):
        '''Inverts spots along the y-axis. Important for converting spots indexed for an image to a plot.'''
        if self.debug:
            print('detector.invert_y')
        return (spots['y'].max() - spots['y']).abs()

    def get_slopes(self):
        '''Creates a dictionary with keys for vials and values for the DataFrame sliced by
        vial, and calculates the local linear regression for each vial.'''
        if self.debug:
            print('detector.get_slopes')

        self.vial, self.result = dict(), dict()

        for i in range(1, self.vials + 2):
            try:
                if self.vials == 1 or i == self.vials + 1:
                    self.vial[i] = self.df_filtered
                else:
                    self.vial[i] = self.df_filtered[self.df_filtered['vial'] == i]

                self.result[i] = self.local_linear_regression(self.vial[i]).iloc[0].tolist()

                v = 'all' if i == self.vials + 1 else i
                vial_ID = ['_'.join(self.vial_ID) + '_' + str(v)]
                self.result[i] = vial_ID + self.result[i]

                self.result[i][1:3] = [int(item) for item in self.result[i][1:3]]
                self.result[i][3:] = [round(float(item), 4) for item in self.result[i][3:]]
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
        '''Bin spots into vials along the x-axis.'''
        if self.debug:
            print('detector.bin_vials')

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
        ax.vlines(self.bin_lines, 0, image.shape[0], alpha=.3)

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

        def two_plot(df, vial, label, first, last, ax=None):
            g = df.groupby('frame', sort=True)['y'].mean()
            x = g.index.to_numpy(dtype=np.float64)
            y = g.to_numpy(dtype=np.float64)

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
        check_rel = max(0, min(active_abs - int(self.crop_0), self.clean_stack.shape[0] - 1))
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
        axes[1].vlines(self.bin_lines, 0, self.h, color='#FFFFFF', alpha=.75, linewidth=1.0)
        axes[1].set_xlim(0, self.w)
        axes[1].set_ylim(self.h, 0)
        _style_img_ax(axes[1])

        ## Subplot 3: Mass histogram
        axes[3].set_title('粒子质量分布 (Mass)' if is_zh else 'Mass Distribution', fontsize=9.5, fontweight='bold', color='#0F172A', pad=6)
        counts_m, _, _ = axes[3].hist(self.df_big['mass'], bins=bins, color='#60A5FA', edgecolor='#FFFFFF', linewidth=0.4)
        axes[3].vlines(self.minmass, 0, counts_m.max() if len(counts_m) else 1, color='#EF4444', linewidth=1.6, linestyle='--')
        axes[3].set_ylabel('数量' if is_zh else 'Counts', fontsize=8.5, color='#475569')
        _style_chart_ax(axes[3])

        ## Subplot 4: Signal histogram
        axes[4].set_title('信号强度分布 (Signal)' if is_zh else 'Signal Distribution', fontsize=9.5, fontweight='bold', color='#0F172A', pad=6)
        counts_s, _, _ = axes[4].hist(self.df_big['signal'], bins=bins, color='#34D399', edgecolor='#FFFFFF', linewidth=0.4)
        axes[4].vlines(self.threshold, 0, counts_s.max() if len(counts_s) else 1, color='#EF4444', linewidth=1.6, linestyle='--')
        axes[4].set_ylabel('数量' if is_zh else 'Counts', fontsize=8.5, color='#475569')
        _style_chart_ax(axes[4])

        ## Subplot 2 (Mean y-position) & Subplot 5 (Flies per frame) — reusing cached self.result!
        convert_x = self.frame_rate if self.convert_to_cm_sec else 1.0
        convert_y = self.pixel_to_cm if self.convert_to_cm_sec else 1.0

        max_count = 1
        frame_min = float(self.df_filtered['frame'].min()) if len(self.df_filtered) else 0
        frame_max = float(self.df_filtered['frame'].max()) if len(self.df_filtered) else 1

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
            axes[2].set_title('平均攀爬高度变化（加粗=最佳线性段）', fontsize=9.5, fontweight='bold', color='#0F172A', pad=6)
            axes[2].set_ylabel('平均高度 %s' % label_y, fontsize=8.5, color='#475569')
            axes[2].set_xlabel(label_x, fontsize=8.5, color='#475569')
        else:
            label_x, label_y = ('Seconds', '(cm)') if self.convert_to_cm_sec else ('Frames', '(pixels)')
            axes[2].set_title('Mean vertical position over time', fontsize=9.5, fontweight='bold', color='#0F172A', pad=6)
            axes[2].set_ylabel('Mean y-position %s' % label_y, fontsize=8.5, color='#475569')
            axes[2].set_xlabel(label_x, fontsize=8.5, color='#475569')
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
            'cursor_curve': cursor_curve,
            'cursor_count': cursor_count,
            'spots_true_by_frame': spots_true_by_frame,
            'spots_false_by_frame': spots_false_by_frame,
            'convert_x': convert_x,
        }

    def update_results_check_frame(self, artists, abs_frame, lang='en'):
        """Fast in-place update of Subplot 1 + curve playhead lines while scrubbing timeline in Results view."""
        if not artists or not hasattr(self, 'clean_stack'):
            return None
        is_zh = (lang == 'zh')
        rel = max(0, min(int(abs_frame) - int(self.crop_0), self.clean_stack.shape[0] - 1))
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
            artists['true_sc'].set_edgecolors('none')

        x_cur = rel / artists['convert_x']
        artists['cursor_curve'].set_xdata([x_cur, x_cur])
        artists['cursor_count'].set_xdata([rel, rel])
        return display_abs

    def get_vial_speeds_summary(self):
        """Return structured per-vial climbing speeds for the Results UI banner & clipboard copy."""
        unit_zh = 'cm/s' if self.convert_to_cm_sec else '像素/帧'
        unit_en = 'cm/s' if self.convert_to_cm_sec else 'px/frame'
        items = []
        if not hasattr(self, 'result') or not self.result:
            return {'unit_zh': unit_zh, 'unit_en': unit_en, 'items': items}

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
        return {'unit_zh': unit_zh, 'unit_en': unit_en, 'items': items}

    def export_tracking_overlay_video(self, output_path, fps=None, trail_len=6, progress_cb=None):
        """Export an MP4 video showing the original video ROI with colored tracking circles on every fly."""
        if cv2 is None:
            raise RuntimeError("OpenCV (cv2) is required to export tracking videos.")
        if not hasattr(self, 'df_big') or not hasattr(self, 'clean_stack'):
            raise RuntimeError("Please run parameter testing before exporting tracking videos.")

        n_frames = self.clean_stack.shape[0]
        h, w = int(self.h), int(self.w)
        out_fps = float(fps) if (fps and float(fps) > 0) else float(getattr(self, 'frame_rate', 25) or 25)

        # Scale up small ROIs cleanly so overlays and labels stay crisp HD
        scale = max(1.0, min(2.0, 1280.0 / max(1, w)))
        out_w = max(2, int(round(w * scale)) // 2 * 2)
        hud_h = 44
        out_h = max(2, (int(round(h * scale)) + hud_h) // 2 * 2)
        roi_out_h = out_h - hud_h

        # Pre-index true spots by relative frame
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
            bin_xs = [int(round(bx * sx)) for bx in self.bin_lines]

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

                # Vial vertical divider lines
                for bx in bin_xs:
                    cv2.line(resized, (bx, 0), (bx, roi_out_h), (255, 255, 255), 1, cv2.LINE_AA)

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
                by_frame[int(fr_i)] = list(zip(
                    grp['x'].to_numpy(dtype=np.float64),
                    grp['y'].to_numpy(dtype=np.float64),
                    grp['vial'].to_numpy(dtype=np.int32),
                ))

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
                         lang='zh', save_csvs=False, progress_cb=None):
        """Export user-selected high-resolution PNG photos (and optionally CSVs) in a thread-safe manner."""
        if not hasattr(self, 'df_big') or not hasattr(self, 'clean_stack'):
            raise RuntimeError("Please run parameter testing before exporting HD images.")
        os.makedirs(out_dir, exist_ok=True)
        is_zh = (lang == 'zh')
        prefix = os.path.join(out_dir, self.name)
        saved_files = []

        tasks = list(selected_keys)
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
                # Add per-vial speed summary banner on top
                summary = self.get_vial_speeds_summary()
                unit = summary['unit_zh'] if is_zh else summary['unit_en']
                parts = []
                for it in summary['items']:
                    lbl = ('整体' if is_zh else 'All') if it['is_all'] else (('管%d' if is_zh else 'Vial %d') % it['vial_idx'])
                    parts.append("%s: %.3f %s (R=%.3f)" % (lbl, it['slope'], unit, it['r_value']))
                if parts:
                    fig.suptitle('  |  '.join(parts), fontsize=11, fontweight='bold', color='#0F172A', y=0.985)
                fig.tight_layout(rect=[0, 0, 1, 0.94])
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
                ax.vlines(self.bin_lines, 0, self.h, color='#FFFFFF', alpha=0.8, linewidth=1.2)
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

            elif key == 'spot_check':
                fig = self.spot_checker(self.df_big, metrics=['ecc', 'mass', 'signal'], alpha=0.15)
                out_p = prefix + '.spot_check_HD.png'
                fig.savefig(out_p, dpi=dpi, facecolor='#FFFFFF')
                fig.clf()
                saved_files.append(out_p)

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
