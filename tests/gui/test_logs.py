# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Text logs of the robot and application log."""

import pytest

from helpers import load_log


def test_log_views(visualizer, sample_log, wait_until):
    from qtpy.QtCore import Qt
    from qtpy.QtTest import QTest
    from qtpy.QtWidgets import QApplication

    window, _ = visualizer
    view = window.text_log_view
    assert view.stack.currentWidget() is view.placeholder
    load_log(window, sample_log[0], wait_until)
    window.text_log_view.set_entries([
        (0.5, "INFO", "walking started"),
        (1.0, "WARNING", "imu delayed\nby 12 ms"),
        (2.0, "ERROR", "knee overcurrent"),
        (3.0, "FATAL", "ankle encoder lost"),
        (4.0, "DEBUG", "4 steps planned"),
    ])
    assert view.stack.currentWidget() is view.table
    assert view.model.counts == {"ERROR": 2, "WARNING": 1, "INFO": 1, "DEBUG": 1}
    assert view.level_buttons["ERROR"].text() == "Errors 2"
    model = view.filter_model
    # a multi-line message stays on one row, the full text is in the tooltip
    assert model.index(1, 2).data() == "imu delayed by 12 ms"
    assert model.index(1, 2).data(Qt.ToolTipRole) == "imu delayed\nby 12 ms"

    view.search.setText("KNEE")
    assert model.rowCount() == 1 and model.index(0, 2).data() == "knee overcurrent"
    view.search.setText("nothing like this")
    assert view.stack.currentWidget() is view.placeholder
    view.search.clear()
    view.level_buttons["INFO"].setChecked(False)
    view.level_buttons["DEBUG"].setChecked(False)
    assert [model.index(row, 1).data() for row in range(model.rowCount())] == [
        "WARNING", "ERROR", "FATAL",
    ]

    from qtpy.QtCore import QItemSelectionModel
    # select without the keyboard modifiers that may be left by the previous tests
    view.table.selectionModel().select(
        model.index(1, 0), QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows
    )
    assert [entry.message for entry in view.selected_entries()] == ["knee overcurrent"]
    view.copy()
    assert QApplication.clipboard().text() == "00:02.00\tERROR\tknee overcurrent"
    view.table.clearSelection()
    view.copy(message_only=True)
    assert QApplication.clipboard().text().splitlines() == [
        "imu delayed\nby 12 ms".splitlines()[0], "by 12 ms", "knee overcurrent", "ankle encoder lost",
    ]

    # double clicking a message moves the log to its time
    index = model.index(1, 2)
    position = view.table.visualRect(index).center()
    # a double click starts with a press, as done by the user
    QTest.mouseClick(view.table.viewport(), Qt.LeftButton, pos=position)
    QTest.mouseDClick(view.table.viewport(), Qt.LeftButton, pos=position)
    assert window.signal_provider.current_time == pytest.approx(2.0)
    assert window.ui.timeSlider.value() == 40

    app_log = window.application_log
    count = len(app_log.model.entries)
    window.logger.write_to_log("selection details", "DEBUG")
    # the debug messages of the viewer are hidden by default
    assert app_log.filter_model.rowCount() == count - sum(
        entry.level == "DEBUG" for entry in app_log.model.entries[:count]
    )
    app_log.clear_button.click()
    assert app_log.model.rowCount() == 0
