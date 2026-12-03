# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

import os

# the GUI tests run in a child process started by test_visualizer.py, see there
if not os.environ.get("ROBOT_LOG_VISUALIZER_GUI_TESTS"):
    collect_ignore = ["gui"]
