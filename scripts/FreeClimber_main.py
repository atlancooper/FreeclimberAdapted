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
import sys
import argparse
import traceback
from time import time, ctime
from datetime import datetime
from types import SimpleNamespace
from pandas import read_csv, concat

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
            for name in files:
                if dot_suffix_lower and name.lower().endswith(dot_suffix_lower):
                    _list1.append(os.path.join(root, name))
                elif not dot_suffix_lower and name.endswith(str(endswith)):
                    _list1.append(os.path.join(root, name))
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
