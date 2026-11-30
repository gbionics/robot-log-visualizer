# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Context menu of the signals tree."""


from helpers import load_log


def test_signal_menu(visualizer, sample_log, wait_until):
    from qtpy.QtCore import Qt
    from robot_log_visualizer.ui.signal_tree import SIGNAL_COLOR_ROLE

    window, _ = visualizer
    load_log(window, sample_log[0], wait_until)
    menu = window.signal_menu
    root = window.ui.variableTreeWidget.topLevelItem(0)
    signal = next(root.child(i) for i in range(root.childCount()) if root.child(i).text(0) == "signal")

    # the actions are only available for the signals, not for their elements
    assert menu.actions(signal.child(0)) == []
    texts = [action[0] for action in menu.actions(signal)]
    assert texts == ["Show as a 3D point", "Show as a 3D trajectory"]

    dict(menu.actions(signal))["Show as a 3D point"]()
    assert menu.shown["point"] == {"signal"}
    assert "signal" in window.signal_provider._3d_points_path
    assert signal.data(0, SIGNAL_COLOR_ROLE)
    assert [action[0] for action in menu.actions(signal)] == ["Remove the 3D point"]
    dict(menu.actions(signal))["Remove the 3D point"]()
    assert not menu.shown["point"] and "signal" not in window.signal_provider._3d_points_path
    assert signal.data(0, SIGNAL_COLOR_ROLE) is None

    menu.use_as_base_position(signal)
    assert window.signal_provider.robot_state_path.base_position_path == ["signal"]
    menu.use_as_base_orientation(signal, "xyzw")
    assert window.signal_provider.robot_state_path.base_orientation_type == "xyzw"
    menu.use_as_base_position(signal, False)
    # the signal is still used as base orientation, so it stays highlighted
    assert signal.background(0).style() != Qt.NoBrush
    menu.use_as_base_orientation(signal, None)
    assert window.signal_provider.robot_state_path.base_orientation_path == []
    assert signal.background(0).style() == Qt.NoBrush
