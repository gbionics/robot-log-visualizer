# Copyright (C) 2022 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# This software may be modified and distributed under the terms of the
# Released under the terms of the BSD 3-Clause License

import re
import time

import h5py
import numpy as np
from robot_log_visualizer.signal_provider.signal_provider import (
    SignalProvider,
    ProviderType,
    TextLoggingMsg,
)
from robot_log_visualizer.utils.utils import PeriodicThreadState

# format version of the logs that do not store the version
LEGACY_LOG_FORMAT_VERSION = "0.0.1"

# first log format storing the robot model as a resolve-robotics-uri, see
# https://github.com/gbionics/bipedal-locomotion-framework/blob/master/devices/YarpRobotLoggerDevice/docs/log-format/README.md
MIN_ROBOT_MODEL_URI_VERSION = (0, 1, 0)


def parse_version(version):
    """Return the (major, minor, patch) tuple of a log format version, None if not valid."""
    match = re.match(r"^v?(\d+)\.(\d+)\.(\d+)", version)
    return tuple(int(v) for v in match.groups()) if match else None


def _matlab_string(dataset):
    """Text of a MATLAB char array, stored as a column of character codes.

    The dataset is read at once: iterating over its rows reads one character at a time, which is
    slow, especially in a worker thread that has to wait for the GUI thread at every read.
    """
    return "".join(map(chr, dataset[()][:, 0]))


class LoadCancelled(Exception):
    """Raised by the progress callback of MatfileSignalProvider.open to stop loading."""


class MatfileSignalProvider(SignalProvider):
    def __init__(self, period: float, signal_root_name: str):
        super().__init__(period, signal_root_name, ProviderType.OFFLINE)
        self._progress = None
        self._progress_done = 0
        self._progress_total = 0

    def __len__(self):
        return len(self.timestamps)

    def __populate_text_logging_data(self, file_object):
        data = {}
        for key, value in file_object.items():
            if not isinstance(value, h5py._hl.group.Group):
                continue
            if key in ("#refs#", "#subsystem#"):
                continue
            if "data" in value.keys():
                data[key] = {}
                level_ref = value["data"]["level"]
                text_ref = value["data"]["text"]

                data[key]["timestamps"] = np.squeeze(np.array(value["timestamps"]))

                # New way to store the struct array in robometry https://github.com/robotology/robometry/pull/175
                if text_ref.shape[0] == len(data[key]["timestamps"]):
                    # If len(value[text[0]].shape) == 2 then the text contains a string, otherwise it is empty
                    # We need to manually check the shape to handle the case in which the text is empty
                    data[key]["data"] = [
                        (
                            TextLoggingMsg(
                                text=_matlab_string(value[text[0]]),
                                level=_matlab_string(value[level[0]]),
                            )
                            if len(value[text[0]].shape) == 2
                            else TextLoggingMsg(
                                text="",
                                level=_matlab_string(value[level[0]]),
                            )
                        )
                        for text, level in zip(text_ref, level_ref)
                    ]

                # Old approach (before https://github.com/robotology/robometry/pull/175)
                else:
                    data[key]["data"] = [
                        TextLoggingMsg(
                            text=_matlab_string(value[text]),
                            level=_matlab_string(value[level]),
                        )
                        for text, level in zip(text_ref[0], level_ref[0])
                    ]

            else:
                data[key] = self.__populate_text_logging_data(file_object=value)

        return data

    def __populate_numerical_data(self, file_object):
        data = {}
        # Cache for timestamp deduplication: share identical arrays
        ts_cache = getattr(self, '_ts_cache', {})
        self._ts_cache = ts_cache

        for key, value in file_object.items():
            if not isinstance(value, h5py._hl.group.Group):
                continue
            if key in ("#refs#", "#subsystem#", "log"):
                continue
            if "data" in value.keys():
                self._report_progress()
                data[key] = {}
                # a signal with one sample is squeezed to a scalar
                data[key]["data"] = np.atleast_1d(np.squeeze(np.array(value["data"])))
                raw_ts = np.atleast_1d(np.squeeze(np.array(value["timestamps"])))

                # Deduplicate: reuse an existing identical timestamp array
                ts_key = (len(raw_ts), raw_ts[0], raw_ts[-1])
                if ts_key in ts_cache and np.array_equal(ts_cache[ts_key], raw_ts):
                    data[key]["timestamps"] = ts_cache[ts_key]
                else:
                    ts_cache[ts_key] = raw_ts
                    data[key]["timestamps"] = raw_ts

                # if the initial or end time has been updated we can also update the entire timestamps dataset
                if data[key]["timestamps"][0] < self.initial_time:
                    self.timestamps = data[key]["timestamps"]
                    self.initial_time = self.timestamps[0]

                if data[key]["timestamps"][-1] > self.end_time:
                    self.timestamps = data[key]["timestamps"]
                    self.end_time = self.timestamps[-1]

                # In yarp telemetry v0.4.0 the elements_names was saved.
                if "elements_names" in value.keys():
                    elements_names_ref = value["elements_names"]
                    data[key]["elements_names"] = [
                        _matlab_string(value[ref]) for ref in elements_names_ref[0]
                    ]

            else:
                data[key] = self.__populate_numerical_data(file_object=value)

        return data

    @classmethod
    def _count_signals(cls, file_object):
        count = 0
        for key, value in file_object.items():
            if not isinstance(value, h5py._hl.group.Group) or key in ("#refs#", "#subsystem#", "log"):
                continue
            count += 1 if "data" in value.keys() else cls._count_signals(value)
        return count

    def _report_progress(self, steps=1):
        self._progress_done += steps
        if self._progress is not None:
            self._progress(self._progress_done, self._progress_total)

    def open(self, source: str, progress=None) -> bool:
        """Read the log.

        progress(done, total) is called while reading, it can raise LoadCancelled to stop.
        """
        self._progress = progress
        try:
            return self._open(source)
        finally:
            self._progress = None

    def _open(self, source: str) -> bool:
        with h5py.File(source, "r") as file:
            self._progress_done = 0
            # one more step for the text logs
            self._progress_total = self._count_signals(file) + 1
            self._report_progress(0)
            self.data = self.__populate_numerical_data(file)

            # Find the root variable: try the configured name first, then
            # search for any top-level group that contains description_list.
            root_variable = file.get(self.root_name)
            if root_variable is None:
                for name in file.keys():
                    item = file[name]
                    if isinstance(item, h5py._hl.group.Group) and "description_list" in item.keys():
                        self.root_name = name
                        root_variable = item
                        break

            if root_variable is not None:
                if "log" in root_variable.keys():
                    self.text_logging_data["log"] = self.__populate_text_logging_data(
                        root_variable["log"]
                    )

                if "description_list" in root_variable.keys():
                    joint_ref = root_variable["description_list"]
                    self.joints_name = [_matlab_string(file[ref]) for ref in joint_ref[0]]
                if "yarp_robot_name" in root_variable.keys():
                    robot_name_ref = root_variable["yarp_robot_name"]
                    try:
                        self.robot_name = _matlab_string(robot_name_ref)
                    except:
                        pass

            self._report_progress()

            # the files without version follow the format v0.0.1, see
            # https://github.com/gbionics/bipedal-locomotion-framework/blob/master/devices/YarpRobotLoggerDevice/docs/log-format/README.md
            self.version = LEGACY_LOG_FORMAT_VERSION
            version_ref = file.get("version")
            if isinstance(version_ref, h5py.Dataset):
                try:
                    self.version = "".join(chr(c) for c in np.ravel(version_ref[()]))
                except (TypeError, ValueError):
                    pass
            self.index = 0

        # Pre-compute relative timestamps for binary search in run()
        self._relative_timestamps = self.timestamps - self.initial_time

        return True

    def run(self):
        prev_wall = time.time()
        was_running = False
        while True:
            start = time.time()
            if self.state == PeriodicThreadState.running:
                now = time.time()
                if not was_running:
                    # Just resumed — ignore stale elapsed time
                    prev_wall = now
                wall_elapsed = now - prev_wall
                prev_wall = now
                was_running = True
                self.index_lock.lock()
                self._current_time += wall_elapsed * self.playback_speed
                self._current_time = min(
                    self._current_time, self._relative_timestamps[-1]
                )

                # Binary search (O(log n)) instead of linear scan
                self._index = int(
                    np.searchsorted(self._relative_timestamps, self._current_time)
                )

                self.index_lock.unlock()

                self.update_index_signal.emit()
            else:
                was_running = False

            sleep_time = self.period - (time.time() - start)
            if sleep_time > 0:
                time.sleep(sleep_time)

            if self.state == PeriodicThreadState.closed:
                return
