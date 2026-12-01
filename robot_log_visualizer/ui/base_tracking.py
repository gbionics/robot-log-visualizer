# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Keep the robot in the 3D view while its base moves."""

import numpy as np

# moves of the base shorter than this (m) do not move the camera
MIN_STEP = 1e-3


class BaseTracking:
    """Move the camera of the Meshcat view with the base of the robot.

    The camera and the point it orbits around are translated by the horizontal motion of the base,
    hence the point of view chosen by the user is kept and the camera does not bounce with the steps.
    The base is at the origin when its position is not logged, as in the 3D view.
    """

    def __init__(self, web_view):
        self._web_view = web_view
        self._last = np.zeros(3)

    def follow(self, base_position):
        """Move the camera by the motion of the base since the previous call, return the motion."""
        position = np.zeros(3) if base_position is None else np.asarray(base_position, dtype=float)
        if position.shape != (3,):
            position = np.zeros(3)
        position = np.array([position[0], position[1], 0.0])
        delta = position - self._last
        if np.linalg.norm(delta) < MIN_STEP:
            return np.zeros(3)
        self._last = position
        # three.js has the y axis up: (x, y, z) of the robot are (x, z, -y) in the scene
        dx, dy, dz = (float(v) for v in delta)
        self._web_view.page().runJavaScript(
            "if (typeof viewer !== 'undefined') {"
            f"const d = [{dx}, {dz}, {-dy}];"
            "viewer.camera.position.x += d[0]; viewer.camera.position.y += d[1];"
            " viewer.camera.position.z += d[2];"
            "viewer.controls.target.x += d[0]; viewer.controls.target.y += d[1];"
            " viewer.controls.target.z += d[2];"
            "viewer.controls.update(); viewer.set_dirty();}"
        )
        return delta
