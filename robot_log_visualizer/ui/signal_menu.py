# Copyright (C) 2022 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Context menu of the signals tree: show signals in the 3D view or use them as the robot base."""

import re

from qtpy.QtGui import QBrush, QColor
from qtpy.QtWidgets import QApplication, QMenu

from robot_log_visualizer.signal_provider.realtime_signal_provider import ROBOT_REALTIME_KEY
from robot_log_visualizer.signal_provider.signal_provider import ProviderType
from robot_log_visualizer.ui.image_item import ImageLayout
from robot_log_visualizer.ui.signal_tree import SIGNAL_COLOR_ROLE, item_from_path, item_path
from robot_log_visualizer.ui.theme import is_dark, readable_color
from robot_log_visualizer.utils.utils import ColorPalette, RobotStatePath

# names of the 3D shapes used to show the signals
SHAPES = {"point": "3D point", "trajectory": "3D trajectory", "arrow": "3D arrow"}
BASE_COLOR = QColor(255, 0, 0, 127)
ORIENTATIONS = {"rpy": "Roll-Pitch-Yaw", "xyzw": "xyzw Quaternion", "wxyz": "wxyz Quaternion"}


class SignalMenu:
    """Actions on the signals of the tree that are shown when the user right clicks on them.

    signal_provider() returns the provider of the open log. The images rendered from the signals
    are managed by the main window, through the callbacks has_image(key),
    add_image(item, path, layout) and remove_image(item, key); base_changed() is called when
    the signals used as the base of the robot change.
    """

    def __init__(self, tree, meshcat_provider, signal_provider, *, open_log, has_image,
                 add_image, remove_image, base_changed=lambda: None):
        self._tree = tree
        self._meshcat_provider = meshcat_provider
        self._signal_provider = signal_provider
        self._open_log = open_log
        self._has_image = has_image
        self._add_image = add_image
        self._remove_image = remove_image
        self._base_changed = base_changed
        self.robot_state_path = RobotStatePath()
        # keys ("group/.../signal") of the signals shown in the 3D view, for each shape
        self.shown = {shape: set() for shape in SHAPES}
        self._colors = ColorPalette()

    # ----------------------------------------------------------------------------------------
    # Menu

    def actions(self, item):
        """(text, callback) of the actions available for the signal item, None is a separator."""
        if item is None or item.childCount() == 0 or item.child(0).childCount() != 0:
            return []
        size = item.childCount()
        path = item_path(item)
        key = "/".join(path)
        actions = []

        def point_and_trajectory():
            shown = [shape for shape in ("point", "trajectory") if key in self.shown[shape]]
            for shape in shown:
                actions.append((f"Remove the {SHAPES[shape]}", lambda s=shape: self.hide(item, s)))
            if not shown:
                for shape in ("point", "trajectory"):
                    actions.append((f"Show as a {SHAPES[shape]}", lambda s=shape: self.show(item, s)))

        # a 2D point is shown with the z coordinate set to 0
        if size == 2:
            point_and_trajectory()
        if size == 3:
            if path == self.robot_state_path.base_position_path:
                actions.append(("Don't use as base position", lambda: self.use_as_base_position(item, False)))
            else:
                actions.append(("Use as base position", lambda: self.use_as_base_position(item)))
            if path == self.robot_state_path.base_orientation_path:
                actions.append(("Don't use as base orientation", lambda: self.use_as_base_orientation(item, None)))
            else:
                actions.append(self._orientation_action(item, "rpy"))
            actions.append(None)
            point_and_trajectory()
        if size == 4:
            if path == self.robot_state_path.base_orientation_path:
                actions.append(("Don't use as base orientation", lambda: self.use_as_base_orientation(item, None)))
            else:
                actions.append(self._orientation_action(item, "xyzw"))
                actions.append(self._orientation_action(item, "wxyz"))
        if size == 6:
            if key in self.shown["arrow"]:
                actions.append(("Remove the 3D arrow", lambda: self.hide(item, "arrow")))
            else:
                actions.append(("Show as a 3D arrow", lambda: self.show(item, "arrow")))

        # signals named image (e.g. the depth seen by a policy) can be rendered as a video
        if self._has_image(key):
            actions += [None, ("Remove the image", lambda: self._remove_image(item, key))]
        elif re.search(r"image|img", item.text(0), re.IGNORECASE):
            layout = ImageLayout.from_signal(size, [item.child(i).text(0) for i in range(size)])
            if layout is not None:
                actions += [None, (
                    f"Render as image ({layout.height}x{layout.width})",
                    lambda: self._add_image(item, path, layout),
                )]
        return actions

    def _orientation_action(self, item, orientation_type):
        return (
            f"Use as base orientation ({ORIENTATIONS[orientation_type]})",
            lambda: self.use_as_base_orientation(item, orientation_type),
        )

    def exec_at(self, position):
        """Show the menu of the item at the position of the tree, and run the chosen action."""
        menu = QMenu(self._tree)
        if self._tree.topLevelItemCount() == 0:
            actions = [("Open a mat file", self._open_log)]
        else:
            actions = self.actions(self._tree.itemAt(position))
        for action in actions:
            if action is None:
                menu.addSeparator()
            else:
                menu.addAction(*action)
        if not menu.isEmpty():
            menu.exec_(self._tree.mapToGlobal(position))

    # ----------------------------------------------------------------------------------------
    # Actions

    def show(self, item, shape):
        """Show the signal as a 3D point, trajectory or arrow."""
        path = item_path(item)
        key = "/".join(path)
        color = next(self._colors)
        item.setData(0, SIGNAL_COLOR_ROLE, color.as_hex())
        item.setForeground(
            0, QBrush(readable_color(color.as_hex(), is_dark(QApplication.palette())))
        )
        rgb = list(color.as_normalized_rgb())
        getattr(self._meshcat_provider, f"register_3d_{shape}")(key, rgb)
        getattr(self._signal_provider(), f"register_3d_{shape}")(key, path)
        self.shown[shape].add(key)

    def hide(self, item, shape):
        key = "/".join(item_path(item))
        getattr(self._meshcat_provider, f"unregister_3d_{shape}")(key)
        getattr(self._signal_provider(), f"unregister_3d_{shape}")(key)
        self.shown[shape].discard(key)
        item.setData(0, SIGNAL_COLOR_ROLE, None)
        item.setForeground(0, QBrush())

    def use_as_base_position(self, item, use=True):
        path = item_path(item)
        state = self.robot_state_path
        if use:
            if state.base_position_path:
                self._set_base_highlight(state.base_position_path, False)
            state.base_position_path = path
            item.setBackground(0, QBrush(BASE_COLOR))
            self._buffer_realtime_signal(path)
        else:
            state.base_position_path = []
            # the item may still be used as base orientation
            if path != state.base_orientation_path:
                item.setBackground(0, QBrush())
        self._update_provider()

    def use_as_base_orientation(self, item, orientation_type):
        """Use the signal as base orientation of type "rpy", "xyzw" or "wxyz", or stop if None."""
        path = item_path(item)
        state = self.robot_state_path
        if orientation_type is not None:
            if state.base_orientation_path:
                self._set_base_highlight(state.base_orientation_path, False)
            state.base_orientation_path = path
            state.base_orientation_type = orientation_type
            item.setBackground(0, QBrush(BASE_COLOR))
            self._buffer_realtime_signal(path)
        else:
            state.base_orientation_path = []
            state.base_orientation_type = "rpy"
            # the item may still be used as base position
            if path != state.base_position_path:
                item.setBackground(0, QBrush())
        self._update_provider()

    def _set_base_highlight(self, path, highlighted):
        item_from_path(self._tree, path).setBackground(
            0, QBrush(BASE_COLOR) if highlighted else QBrush()
        )

    def _buffer_realtime_signal(self, path):
        provider = self._signal_provider()
        if provider is not None and provider.provider_type == ProviderType.REALTIME:
            provider.add_signals_to_buffer([f"{ROBOT_REALTIME_KEY}::" + "::".join(path)])

    def _update_provider(self):
        provider = self._signal_provider()
        if provider is not None:
            provider.robot_state_path = self.robot_state_path
        self._base_changed()
