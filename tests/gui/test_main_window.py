# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Opening logs, plotting, playback and the controls of the main window."""

import numpy as np
import pytest

from helpers import contrast_ratio, load_log


def test_log_loading_plotting_and_playback(visualizer, sample_log, wait_until, monkeypatch):
    from qtpy.QtTest import QTest
    from robot_log_visualizer.utils.utils import PeriodicThreadState

    window, provider = visualizer
    log, timestamps, values = sample_log
    # Replace only the native file picker; use the GUI's normal load path.
    monkeypatch.setattr(
        "robot_log_visualizer.ui.main_window.QFileDialog.getOpenFileName",
        lambda *args, **kwargs: (str(log), "*.mat"),
    )
    assert window.open_mat_file()
    assert window.is_loading and not window.ui.actionOpen.isEnabled()
    wait_until(lambda: window.dataset_loaded, "The log was not loaded")
    wait_until(lambda: not window.is_loading, "The loader did not finish")
    assert window.ui.actionOpen.isEnabled()
    assert "base" in provider.robot_frames(), "Robot model was not loaded"
    assert len(window.signal_provider) == len(timestamps)
    assert window.ui.startButton.isEnabled()

    tree = window.ui.variableTreeWidget
    root_item = tree.topLevelItem(0)
    signal_item = next(
        root_item.child(i) for i in range(root_item.childCount())
        if root_item.child(i).text(0) == "signal"
    )
    leaf = signal_item.child(0)
    assert leaf.text(0) == "Element 0"
    leaf.setSelected(True)
    tree.itemClicked.emit(leaf, 0)
    canvas = window.plot_tabs[0].active_plot.canvas
    curves = canvas._plot.listDataItems()
    assert len(curves) == 1, "Selecting a signal did not create a curve"
    assert canvas._plot.plotItem.legend.isVisible()
    assert not canvas._plot.getAxis("bottom").autoSIPrefix
    x, y = curves[0].getData()
    np.testing.assert_allclose(x, timestamps - timestamps[0])
    np.testing.assert_allclose(y, values[:, 0])

    from qtpy.QtCore import Qt
    from qtpy.QtGui import QPalette
    from robot_log_visualizer.ui.theme import is_dark

    window.text_log_view.set_entries([(0.0, "ERROR", "error"), (1.0, "INFO", "normal")])
    window.text_log_view.set_current(0)
    canvas._select((float(x[0]), float(y[0])), curves[0].opts["pen"], "#1f77b4")
    window.theme_actions["dark"].trigger()
    application = window.theme.app
    application.processEvents()
    assert is_dark(application.palette())
    assert is_dark(window.palette())
    assert is_dark(canvas.palette())
    assert canvas._plot.backgroundBrush().color() == canvas.palette().color(QPalette.Base)
    assert canvas._plot.getAxis("bottom").textPen().color() == canvas.palette().color(QPalette.Text)
    assert canvas._plot.plotItem.legend.opts["labelTextColor"] == canvas.palette().color(QPalette.Text)
    legend_label = canvas._plot.plotItem.legend.items[0][1]
    assert legend_label.item.document().find(legend_label.text).charFormat().foreground().color() == canvas.palette().color(QPalette.Text)
    assert window.ui.variableTreeWidget.palette().color(QPalette.Base) == application.palette().color(QPalette.Base)
    assert leaf.isSelected()
    assert not window.ui.refreshButton.icon().isNull()
    assert window.ui.startButton.accessibleName() == "Play"
    icon_image = window.ui.actionOpen.icon().pixmap(48, 48).toImage()
    assert any(
        icon_image.pixelColor(x, y).alpha() > 200 and icon_image.pixelColor(x, y).red() > 200
        for x in range(icon_image.width()) for y in range(icon_image.height())
    )
    assert curves[0] in canvas._curves.values()
    assert contrast_ratio(curves[0].opts["pen"].color(), canvas._plot.backgroundBrush().color()) >= 4.5
    assert canvas._markers[(float(x[0]), float(y[0]))].opts["brush"].color() == curves[0].opts["pen"].color()
    from robot_log_visualizer.ui.log_view import level_color
    assert window.text_log_view.model.current == 0
    for level in ("ERROR", "WARNING", "INFO", "DEBUG"):
        assert contrast_ratio(
            level_color(level, application.palette()), application.palette().color(QPalette.Base)
        ) >= 4.5
    assert window.theme.settings.value("appearance/theme") == "dark"
    window.plot_layout_button._actions[(2, 1)].trigger()
    assert is_dark(window.plot_tabs[0].visible_plot_items[1].canvas.palette())
    window.plot_layout_button._actions[(1, 1)].trigger()

    window.text_log_view.set_current(1)
    assert window.text_log_view.model.current == 1
    window.theme_actions["light"].trigger()
    application.processEvents()
    assert not is_dark(application.palette())
    assert canvas._plot.backgroundBrush().color() == canvas.palette().color(QPalette.Base)
    assert legend_label.item.document().find(legend_label.text).charFormat().foreground().color() == canvas.palette().color(QPalette.Text)
    assert window.ui.variableTreeWidget.palette().color(QPalette.Base) == application.palette().color(QPalette.Base)
    assert leaf.isSelected()
    for level in ("ERROR", "WARNING", "INFO", "DEBUG"):
        assert contrast_ratio(
            level_color(level, application.palette()), application.palette().color(QPalette.Base)
        ) >= 4.5
    assert canvas._markers[(float(x[0]), float(y[0]))].opts["brush"].color() == curves[0].opts["pen"].color()
    canvas.clear_selections()
    window.theme_actions["system"].trigger()
    window.text_log_view.clear()

    from qtpy.QtCore import QEvent, QPoint, QPointF, QTimer
    from qtpy.QtGui import QMouseEvent
    from qtpy.QtWidgets import QStyle, QStyleOptionSlider

    slider = window.ui.timeSlider
    option = QStyleOptionSlider()
    slider.initStyleOption(option)
    handle = slider.style().subControlRect(
        QStyle.CC_Slider, option, QStyle.SC_SliderHandle, slider
    )
    center = handle.center()
    destination = center + QPoint(40, 0)
    QTest.mousePress(slider, Qt.LeftButton, pos=center)
    move = QMouseEvent(
        QEvent.MouseMove, QPointF(destination), QPointF(slider.mapToGlobal(destination)),
        Qt.NoButton, Qt.LeftButton, Qt.NoModifier,
    )
    application.sendEvent(slider, move)
    QTest.mouseRelease(slider, Qt.LeftButton, pos=destination)
    assert slider.value() > 0

    opened = []
    menu = window.plot_layout_button.menu()
    menu.aboutToShow.connect(lambda: opened.append(True))
    QTimer.singleShot(100, menu.close)
    QTest.mouseClick(window.plot_layout_button, Qt.LeftButton)
    assert opened

    window.ui.timeSlider.sliderPressed.emit()
    window.ui.timeSlider.setValue(50)
    window.ui.timeSlider.sliderMoved.emit(50)
    window.ui.timeSlider.sliderReleased.emit()
    assert window.signal_provider.index == 50
    assert window.signal_provider.current_time == pytest.approx(2.5)
    assert window.ui.timeLabel.text() == "00:02.50 / 00:05.00"
    window.update_index()
    assert canvas._vline.value() == pytest.approx(2.5)

    QTest.mouseClick(window.ui.startButton, Qt.LeftButton)
    wait_until(
        lambda: window.signal_provider.index > 50,
        "Playback did not advance the log",
    )
    QTest.mouseClick(window.ui.pauseButton, Qt.LeftButton)
    assert window.signal_provider.state == PeriodicThreadState.pause
    assert window.ui.startButton.isEnabled()
    # Allow any in-flight iteration to finish before checking it stays paused.
    QTest.qWait(100)
    paused_index = window.signal_provider.index
    QTest.qWait(100)
    assert window.signal_provider.index == paused_index

    # Exercise the QActionGroup menu and the named layouts loaded from Designer.
    window.plot_layout_button._actions[(2, 2)].trigger()
    assert len(window.plot_tabs[0].visible_plot_items) == 4
    window.plot_layout_button._actions[(1, 1)].trigger()
    assert len(window.plot_tabs[0].visible_plot_items) == 1

    from qtpy.QtCore import QTimer
    from qtpy.QtWidgets import QDialog, QDialogButtonBox
    from robot_log_visualizer.ui.dialogs import SetRobotModelDialog, build_plot_title_box_dialog

    from robot_log_visualizer.ui.theme import theme_colors

    window.plot_layout_button._actions[(2, 1)].trigger()
    empty_plot = window.plot_tabs[0].visible_plot_items[1]
    assert not empty_plot.canvas._plot.plotItem.legend.isVisible()
    for mode in ("dark", "light"):
        window.theme_actions[mode].trigger()
        application.processEvents()
        surface = theme_colors(application.palette())["surface"].name()
        assert surface in empty_plot.styleSheet()
    window.plot_layout_button._actions[(1, 1)].trigger()

    window.ui.actionAbout.trigger()
    assert window.about.isVisible()
    assert window.about.ui.aboutVersion.text().startswith("Version ")
    assert window.about.ui.buttonBox.button(QDialogButtonBox.Close).icon().isNull()
    window.about.ui.buttonBox.button(QDialogButtonBox.Close).click()
    assert not window.about.isVisible()

    dialog = SetRobotModelDialog(provider, window, dataset_loaded=True)
    assert dialog.ui.frameNameComboBox.findText("base") >= 0
    QTimer.singleShot(0, dialog.reject)
    assert dialog.exec() == QDialog.DialogCode.Rejected
    dialog.deleteLater()

    dialog, title = build_plot_title_box_dialog()
    title.setText("Qt 6 plot")
    buttons = dialog.findChild(QDialogButtonBox)
    QTimer.singleShot(0, buttons.button(QDialogButtonBox.StandardButton.Ok).click)
    assert dialog.exec() == QDialog.DialogCode.Accepted
    assert title.text() == "Qt 6 plot"
    dialog.deleteLater()


def test_log_loading_errors(visualizer, sample_log, tmp_path, wait_until):
    from qtpy.QtWidgets import QMessageBox
    from robot_log_visualizer.signal_provider.matfile_signal_provider import (
        LoadCancelled, MatfileSignalProvider)

    def cancel(done, total):
        assert 0 <= done <= total
        raise LoadCancelled()

    with pytest.raises(LoadCancelled):
        MatfileSignalProvider(0.03, "robot_logger_device").open(str(sample_log[0]), progress=cancel)

    progress = []
    provider = MatfileSignalProvider(0.03, "robot_logger_device")
    provider.open(str(sample_log[0]), progress=lambda done, total: progress.append((done, total)))
    assert progress[0][0] == 0 and progress[-1][0] == progress[-1][1] > 0

    window, _ = visualizer
    broken = tmp_path / "broken.mat"
    broken.write_text("not a mat file", encoding="utf-8")
    assert window.open_file(str(broken))
    wait_until(lambda: not window.is_loading, "The loader did not finish")
    assert not window.dataset_loaded
    assert window.ui.actionOpen.isEnabled()
    last = window.application_log.model.entries[-1]
    assert last.level == "ERROR" and "Unable to open" in last.message
    for box in window.findChildren(QMessageBox):
        box.close()


def test_variable_search(visualizer, sample_log, wait_until):
    window, _ = visualizer
    load_log(window, sample_log[0], wait_until)
    root = window.ui.variableTreeWidget.topLevelItem(0)
    groups = {root.child(i).text(0): root.child(i) for i in range(root.childCount())}
    signal, joints = groups["signal"], groups["joints_state"]
    positions = joints.child(0)
    signal.child(0).setSelected(True)

    window.variable_filter.setText("joints_state/pos")
    window.apply_variable_filter()
    assert signal.isHidden() and not joints.isHidden() and not positions.isHidden()
    assert joints.isExpanded()
    # the children of a matching group are shown, also if their name does not match
    assert not positions.child(0).isHidden()
    # hidden signals stay selected, so that their plots are not removed
    assert signal.child(0).isSelected()

    window.variable_filter.setText("ELEMENT 1")
    window.apply_variable_filter()
    assert not signal.child(1).isHidden() and signal.child(0).isHidden()

    window.variable_filter.setText("does not exist")
    window.apply_variable_filter()
    assert root.isHidden()

    window.variable_filter.clear()
    window.apply_variable_filter()
    items = [root, signal, joints, positions, signal.child(0), signal.child(1)]
    assert not any(item.isHidden() for item in items)


def test_linked_time_axis(visualizer, sample_log, wait_until):
    window, _ = visualizer
    load_log(window, sample_log[0], wait_until)
    window.plot_layout_button._actions[(2, 1)].trigger()
    first, second = (item.canvas for item in window.plot_tabs[0].visible_plot_items)

    first.set_time_range(1.0, 2.0)
    assert second._plot.viewRange()[0] == pytest.approx([1.0, 2.0])
    # a new tab shows the same time range
    window.tool_button.click()
    third = window.plot_tabs[-1].active_plot.canvas
    assert third._plot.viewRange()[0] == pytest.approx([1.0, 2.0])
    # adding a signal does not reset the time range chosen by the user
    third.update_plots([["robot_logger_device", "signal", "0"]], [["robot_logger_device", "signal", "Element 0"]])
    assert first._plot.viewRange()[0] == pytest.approx([1.0, 2.0])

    third.set_time_range(3.0, 4.0)
    assert first._plot.viewRange()[0] == pytest.approx([3.0, 4.0])
    assert second._plot.viewRange()[0] == pytest.approx([3.0, 4.0])
    # the plots of a closed tab are not updated anymore
    window.plotTabCloseButton_on_click(1)
    assert third not in list(window.time_axis_link._canvases)


def test_playback_shortcuts(visualizer, sample_log, wait_until):
    from qtpy.QtCore import Qt
    from qtpy.QtTest import QTest
    from qtpy.QtWidgets import QAbstractSlider

    window, _ = visualizer
    actions = window.playback_actions
    assert not any(action.isEnabled() for action in actions.values())
    log, timestamps, _ = sample_log
    load_log(window, log, wait_until)
    assert all(action.isEnabled() for action in actions.values())
    assert window.ui.timeLabel.text() == "00:00.00 / 00:05.00"

    actions["forward_1s"].trigger()
    assert window.signal_provider.current_time == pytest.approx(1.0)
    assert window.ui.timeSlider.value() == window.signal_provider.index == 20
    actions["next_sample"].trigger()
    assert window.signal_provider.index == 21
    actions["back_10s"].trigger()
    assert window.signal_provider.index == 0
    actions["previous_sample"].trigger()
    assert window.signal_provider.index == 0
    actions["end"].trigger()
    assert window.signal_provider.index == len(timestamps) - 1
    assert window.ui.timeLabel.text() == "00:05.00 / 00:05.00"
    actions["start"].trigger()
    assert window.signal_provider.index == 0

    # the shortcuts also work when the variables tree has the keyboard focus
    window.activateWindow()
    assert QTest.qWaitForWindowActive(window)
    window.ui.variableTreeWidget.setFocus()
    QTest.keyClick(window.ui.variableTreeWidget, Qt.Key_Right, Qt.ShiftModifier)
    assert window.signal_provider.current_time == pytest.approx(1.0)
    # the keyboard of the slider moves the log as well
    window.ui.timeSlider.triggerAction(QAbstractSlider.SliderSingleStepAdd)
    assert window.signal_provider.index == 21
    assert window.format_time(3725.5) == "1:02:05.50"
    # the seconds are rounded before being split in minutes and hours
    assert window.format_time(59.996) == "01:00.00"
    assert window.format_time(3599.999) == "1:00:00.00"


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_side_tab_icon_alignment_and_interaction(visualizer, mode):
    from qtpy.QtCore import Qt
    from qtpy.QtGui import QColor, QIcon, QPixmap
    from qtpy.QtTest import QTest
    from qtpy.QtWidgets import QWidget

    window, _ = visualizer
    for theme_mode in ("light", "dark", mode):
        window.theme_actions[theme_mode].trigger()
    app = window.theme.app
    marker = QPixmap(20, 20)
    marker.fill(QColor("red"))

    for tabs in (window.ui.tabWidget, window.ui.meshcatAndVideoTab):
        bar = tabs.tabBar()
        assert tabs.tabToolTip(0)
        assert bar.accessibleTabName(0)
        text_index = tabs.addTab(QWidget(), QIcon(marker), "Camera")
        try:
            tabs.setTabIcon(0, QIcon(marker))
            for selected in (0, text_index):
                tabs.setCurrentIndex(selected)
                app.processEvents()
                rect = bar.tabRect(0)
                image = bar.grab().toImage()
                ratio = image.devicePixelRatio()
                pixels = [
                    (x, y)
                    for y in range(round(rect.top() * ratio), round((rect.bottom() + 1) * ratio))
                    for x in range(round(rect.left() * ratio), round((rect.right() + 1) * ratio))
                    if image.pixelColor(x, y).red() > 200
                    and image.pixelColor(x, y).green() < 80
                    and image.pixelColor(x, y).blue() < 80
                ]
                assert pixels
                center_x = (min(x for x, _ in pixels) + max(x for x, _ in pixels) + 1) / (2 * ratio)
                center_y = (min(y for _, y in pixels) + max(y for _, y in pixels) + 1) / (2 * ratio)
                assert abs(center_x - (rect.left() + rect.width() / 2)) <= 1
                assert abs(center_y - (rect.top() + rect.height() / 2)) <= 1
            QTest.mouseClick(bar, Qt.LeftButton, pos=bar.tabRect(0).center())
            assert tabs.currentIndex() == 0
            QTest.mouseClick(bar, Qt.LeftButton, pos=bar.tabRect(text_index).center())
            assert tabs.currentIndex() == text_index
            assert tabs.tabText(text_index) == "Camera"
        finally:
            tabs.removeTab(text_index)


def test_plot_tab_close_buttons_and_slider_handle(visualizer):
    from qtpy.QtCore import Qt
    from qtpy.QtTest import QTest
    from qtpy.QtWidgets import QStyle, QStyleOptionSlider, QTabBar, QToolButton

    window, _ = visualizer
    tabs = window.ui.tabPlotWidget
    bar = tabs.tabBar()

    def close_button(index):
        container = bar.tabButton(index, QTabBar.RightSide)
        return container and container.findChild(QToolButton, "plotTabCloseButton")

    assert close_button(0) is None
    window.tool_button.click()
    window.tool_button.click()
    assert tabs.count() == 3 and len(window.plot_tabs) == 3
    for index in range(tabs.count()):
        button = close_button(index)
        assert button is not None
        right = button.mapTo(bar, button.rect().topRight()).x()
        assert bar.tabRect(index).right() - right >= 6, "Close button touches the tab border"
    second = window.plot_tabs[1]
    QTest.mouseClick(close_button(1), Qt.LeftButton)
    assert tabs.count() == 2 and second not in window.plot_tabs
    QTest.mouseClick(close_button(1), Qt.LeftButton)
    assert tabs.count() == 1 and len(window.plot_tabs) == 1
    window.theme.app.processEvents()
    assert close_button(0) is None

    slider = window.ui.timeSlider
    slider.setEnabled(True)
    option = QStyleOptionSlider()
    slider.initStyleOption(option)
    handle = slider.style().subControlRect(QStyle.CC_Slider, option, QStyle.SC_SliderHandle, slider)
    assert slider.rect().contains(handle), "The slider handle is clipped"
