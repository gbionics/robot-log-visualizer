# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Read a log in a worker thread, so that the window stays responsive."""

import threading

from qtpy.QtCore import QThread, Signal

from robot_log_visualizer.signal_provider.matfile_signal_provider import LoadCancelled


class LogLoader(QThread):
    # percentage of the log that has been read
    progress = Signal(int)
    loaded = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, signal_provider, file_name, parent=None):
        super().__init__(parent)
        self._signal_provider = signal_provider
        self._file_name = file_name
        self._cancel = threading.Event()
        self._percentage = -1

    def cancel(self):
        self._cancel.set()

    def _on_progress(self, done, total):
        if self._cancel.is_set():
            raise LoadCancelled()
        percentage = int(100 * done / total) if total else 0
        if percentage != self._percentage:
            self._percentage = percentage
            self.progress.emit(percentage)

    def run(self):
        try:
            self._signal_provider.open(self._file_name, progress=self._on_progress)
        except LoadCancelled:
            self.cancelled.emit()
        except Exception as error:
            self.failed.emit(f"{type(error).__name__}: {error}")
        else:
            self.loaded.emit(self._signal_provider)
