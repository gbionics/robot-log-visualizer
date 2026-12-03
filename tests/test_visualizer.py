# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Run the GUI tests in tests/gui in a child process.

The child process keeps native Qt crashes and hangs isolated from the main pytest process.
"""

import os
from pathlib import Path
import signal
import subprocess
import sys

import pytest

TIMEOUT = 120


def test_visualizer():
    gui_tests = Path(__file__).with_name("gui")
    with subprocess.Popen(
        [sys.executable, "-m", "pytest", str(gui_tests), "-v", "--capture=no", "-p", "no:cacheprovider"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env={**os.environ, "ROBOT_LOG_VISUALIZER_GUI_TESTS": "1"},
        start_new_session=(os.name == "posix"),
    ) as worker:
        try:
            output, _ = worker.communicate(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            # Include Chromium and Meshcat children when stopping a hung test.
            if os.name == "posix":
                os.killpg(worker.pid, signal.SIGKILL)
            else:
                worker.kill()
            output, _ = worker.communicate()
            pytest.fail(f"Visualizer timed out after {TIMEOUT} seconds.\n{output}")

    assert worker.returncode == 0, f"Visualizer subprocess failed:\n{output}"
