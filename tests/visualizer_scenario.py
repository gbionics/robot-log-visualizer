# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""GUI scenario run in a separate pytest process by test_visualizer.py.

The child process isolates native Qt crashes and allows a hard timeout.
3D rendering and real-time streaming require manual testing.
"""

import gc
import os
import sys
import time

import h5py
import numpy as np
import pytest


def contrast_ratio(foreground, background):
    def luminance(color):
        channels = (color.redF(), color.greenF(), color.blueF())
        values = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return sum(a * b for a, b in zip(values, (0.2126, 0.7152, 0.0722)))

    a, b = luminance(foreground), luminance(background)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


@pytest.fixture
def sample_log(tmp_path):
    model = tmp_path / "robot.urdf"
    model.write_text(
        '<robot name="test_robot"><link name="base">'
        '<visual><geometry><box size="0.1 0.1 0.1"/></geometry></visual>'
        '</link></robot>',
        encoding="utf-8",
    )
    log = tmp_path / "log.mat"
    timestamps = 100.0 + np.arange(101) * 0.05
    values = np.column_stack((np.sin(timestamps), np.cos(timestamps)))
    with h5py.File(log, "w") as file:
        file.create_dataset("version", data=np.array([ord(c) for c in "0.1.0"]))
        root = file.create_group("robot_logger_device")
        root.create_dataset(
            "yarp_robot_name",
            data=np.array([[ord(c)] for c in str(model)]),
        )
        signal = root.create_group("signal")
        signal.create_dataset("data", data=values[:, None, :])
        signal.create_dataset("timestamps", data=timestamps[:, None])
        joints = root.create_group("joints_state").create_group("positions")
        joints.create_dataset("data", data=np.zeros((len(timestamps), 1, 2)))
        joints.create_dataset("timestamps", data=timestamps[:, None])
    return log, timestamps, values


@pytest.fixture(scope="session")
def application():
    with pytest.MonkeyPatch.context() as monkeypatch:
        # Set these before importing Qt, including when running on a desktop.
        qt_api = os.environ.get("QT_API", "pyside6")
        monkeypatch.setenv("QT_API", qt_api)
        # Use the runner's Windows desktop for WebEngine's native surfaces.
        # The offscreen plugin cannot provide the same Windows graphics setup.
        platform = "windows" if sys.platform == "win32" else "offscreen"
        monkeypatch.setenv("QT_QPA_PLATFORM", platform)
        monkeypatch.setenv("QT_QUICK_BACKEND", "software")
        monkeypatch.setenv("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")
        if sys.platform == "win32":
            # The sandboxed renderer cannot reliably load the conda DLLs on
            # Windows CI. These tests only visit the local Meshcat server.
            monkeypatch.setenv("QTWEBENGINE_DISABLE_SANDBOX", "1")

        from qtpy import API_NAME, QT_VERSION
        from qtpy.QtCore import Qt
        from qtpy.QtWidgets import QApplication
        # Import WebEngine before constructing QApplication, as in the entry point.
        from robot_log_visualizer import __main__  # noqa: F401
        import pyqtgraph as pg

        pg.setConfigOption("useOpenGL", False)
        expected_api, expected_version = {
            "pyside6": ("PySide6", "6."),
            "pyqt5": ("PyQt5", "5."),
        }[qt_api]
        assert API_NAME == expected_api
        assert QT_VERSION.startswith(expected_version)
        QApplication.setAttribute(Qt.AA_UseSoftwareOpenGL)
        app = QApplication([])
        yield app
        # Dispose Python/Qt reference cycles while QApplication is still alive.
        gc.collect()
        app.processEvents()


@pytest.fixture
def wait_until(application):
    from qtpy.QtTest import QTest

    def wait(predicate, message):
        deadline = time.monotonic() + 10
        while not predicate() and time.monotonic() < deadline:
            QTest.qWait(20)
        assert predicate(), message

    return wait


@pytest.fixture
def visualizer(application, wait_until, tmp_path, monkeypatch):
    from robot_log_visualizer.__main__ import MeshcatProvider, RobotViewerMainWindow
    from qtpy.QtCore import QSettings
    import robot_log_visualizer.ui.theme as theme

    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    monkeypatch.setattr(theme, "QSettings", lambda *args: settings)

    provider = MeshcatProvider(period=0.05)
    window = RobotViewerMainWindow(0.03, provider, 0.03)
    try:
        loaded = []
        load_errors = []

        def record_load(info):
            if info.errorCode():
                load_errors.append(
                    f"{info.url().toString()}: {info.errorDomain().name} "
                    f"({info.errorCode()}): {info.errorString()}"
                )

        page = window.ui.meshcatView.page()
        if hasattr(page, "loadingChanged"):  # Qt 6 only
            page.loadingChanged.connect(record_load)
        page.renderProcessTerminated.connect(
            lambda status, code: load_errors.append(
                f"Renderer terminated: {status!r} "
                f"(exit code {code}, 0x{code & 0xFFFFFFFF:08X})"
            )
        )
        window.ui.meshcatView.loadFinished.connect(loaded.append)
        window.show()
        wait_until(lambda: bool(loaded), "Meshcat page did not finish loading")
        assert loaded[-1], f"Meshcat page failed to load: {load_errors}"
        yield window, provider
    finally:
        window.close()
        if window.signal_provider is not None:
            assert not window.signal_provider.isRunning()
        assert not provider.isRunning()
        application.processEvents()


def test_log_loading_plotting_and_playback(visualizer, sample_log, wait_until, monkeypatch):
    from qtpy.QtTest import QTest
    from robot_log_visualizer.utils.utils import PeriodicThreadState

    window, provider = visualizer
    log, timestamps, values = sample_log
    # Replace only the native file picker; use the GUI's normal load path.
    monkeypatch.setattr(
        "robot_log_visualizer.ui.gui.QFileDialog.getOpenFileName",
        lambda *args, **kwargs: (str(log), "*.mat"),
    )
    assert window.open_mat_file()
    assert window.dataset_loaded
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

    window.text_logger.clean()
    window.text_logger.add_entry("error", 0.0, "#d62728")
    window.text_logger.add_entry("normal", 1.0, "black")
    window.text_logger.highlight_cell(0)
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
    assert window.ui.yarpTextLogTableWidget.item(0, 0).background().color().lightness() < 128
    selected_cell = window.ui.yarpTextLogTableWidget.item(0, 0)
    assert contrast_ratio(selected_cell.foreground().color(), selected_cell.background().color()) >= 4.5
    assert window.theme.settings.value("appearance/theme") == "dark"
    window.plot_layout_button._actions[(2, 1)].trigger()
    assert is_dark(window.plot_tabs[0].visible_plot_items[1].canvas.palette())
    window.plot_layout_button._actions[(1, 1)].trigger()

    window.text_logger.highlight_cell(1)
    assert window.ui.yarpTextLogTableWidget.item(0, 0).background().style() == Qt.NoBrush
    window.theme_actions["light"].trigger()
    application.processEvents()
    assert not is_dark(application.palette())
    assert canvas._plot.backgroundBrush().color() == canvas.palette().color(QPalette.Base)
    assert legend_label.item.document().find(legend_label.text).charFormat().foreground().color() == canvas.palette().color(QPalette.Text)
    assert window.ui.variableTreeWidget.palette().color(QPalette.Base) == application.palette().color(QPalette.Base)
    assert leaf.isSelected()
    assert window.ui.yarpTextLogTableWidget.item(1, 0).background().color().lightness() > 128
    assert contrast_ratio(
        window.ui.yarpTextLogTableWidget.item(0, 0).foreground().color(),
        canvas._plot.backgroundBrush().color(),
    ) >= 4.5
    assert canvas._markers[(float(x[0]), float(y[0]))].opts["brush"].color() == curves[0].opts["pen"].color()
    canvas.clear_selections()
    window.theme_actions["system"].trigger()
    window.text_logger.clean()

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
    assert window.ui.timeLabel.text() == "2.50"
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
    from robot_log_visualizer.ui.gui import SetRobotModelDialog, build_plot_title_box_dialog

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


def test_system_theme_and_saved_preference(application, tmp_path, monkeypatch):
    from qtpy.QtCore import QSettings, Qt
    from qtpy.QtGui import QPalette
    from robot_log_visualizer.ui import theme

    class Hints:
        def colorScheme(self):
            return Qt.ColorScheme.Unknown if hasattr(Qt, "ColorScheme") else None

    class App:
        def __init__(self):
            self.current = QPalette(application.palette())

        def palette(self):
            return self.current

        def setPalette(self, palette):
            self.current = QPalette(palette)

        def styleHints(self):
            return Hints()

    monkeypatch.setattr(theme.ThemeController, "_setup_portal", lambda self: None)
    settings = QSettings(str(tmp_path / "theme.ini"), QSettings.IniFormat)
    app = App()
    controller = theme.ThemeController(app, settings=settings)
    if theme.QDBusConnection is not None:
        controller._portal_changed("org.freedesktop.appearance", "color-scheme", theme.QDBusVariant(1))
    else:
        controller.portal_scheme = 1
        controller._system_changed()
    assert theme.is_dark(app.palette())
    controller.portal_scheme = 2
    controller._system_changed()
    assert not theme.is_dark(app.palette())
    controller.set_mode("dark")
    controller.portal_scheme = 2
    controller._system_changed()
    assert theme.is_dark(app.palette())
    settings.sync()
    reloaded_settings = QSettings(str(tmp_path / "theme.ini"), QSettings.IniFormat)
    restored = theme.ThemeController(App(), settings=reloaded_settings)
    assert restored.mode == "dark"
    assert theme.is_dark(restored.app.palette())
    restored.portal_scheme = 2
    restored.set_mode("system")
    assert not theme.is_dark(restored.app.palette())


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


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
def test_plot_grid_and_legend(application, dark):
    from robot_log_visualizer.plotter.pyqtgraph_viewer_canvas import PyQtGraphViewerCanvas
    from robot_log_visualizer.ui.theme import dark_palette, light_palette

    canvas = PyQtGraphViewerCanvas(None, 0.03)
    canvas.resize(780, 450)
    canvas.setPalette(dark_palette() if dark else light_palette())
    canvas._plot.plot([0, 5, 10, 15, 20], [0, 1, 0, -1, 0], name="Signal")
    canvas._plot.setXRange(0, 20, padding=0)
    canvas.show()
    application.processEvents()

    try:
        view = canvas._plot.plotItem.vb
        legend = canvas._plot.plotItem.legend
        assert legend.parentItem() is view
        assert view.sceneBoundingRect().contains(legend.sceneBoundingRect())
        for name in ("bottom", "left"):
            axis = canvas._plot.getAxis(name)
            assert 0 < axis.grid <= 0.3 * 255
            levels = axis.tickValues(0, 20, 600)
            zoomed = axis.tickValues(0, 2, 600)
            assert len(levels) == len(zoomed) == 1
            assert 2 <= len(levels[0][1]) <= 8
            assert zoomed[0][0] < levels[0][0]

        canvas._plot.setXRange(5, 7, padding=0)
        canvas.resize(500, 300)
        application.processEvents()
        assert view.sceneBoundingRect().contains(legend.sceneBoundingRect())
    finally:
        canvas.close()


@pytest.mark.parametrize("background,dark", [
    ("#ffffff", False), ("#202020", True),
    ("#ffeba8", False), ("#51481f", True),
])
def test_signal_colors_have_contrast(application, background, dark):
    from qtpy.QtGui import QColor
    from robot_log_visualizer.ui.theme import readable_color
    from robot_log_visualizer.utils.utils import DEFAULT_COLOR_CYCLE

    background = QColor(background)
    for color in DEFAULT_COLOR_CYCLE:
        assert contrast_ratio(readable_color(color, dark, background), background) >= 4.5


@pytest.mark.parametrize("depth", [False, True], ids=["rgb", "depth"])
def test_video_frames(application, wait_until, tmp_path, depth):
    """Check decoding, QImage buffers, frame painting, and the depth colorbar."""
    import av
    from robot_log_visualizer.ui.video_item import VideoItem

    video_path = tmp_path / "video.mkv"
    if depth:
        pixels = np.full((16, 16), 1000, dtype=np.uint16)
        pixels[0, 0] = 0
        pixel_format = "gray16le"
    else:
        pixels = np.zeros((16, 16, 3), dtype=np.uint8)
        pixels[:, :, 0] = 255
        pixel_format = "rgb24"
    with av.open(str(video_path), "w") as container:
        stream = container.add_stream("ffv1", rate=10)
        stream.width = stream.height = 16
        stream.pix_fmt = "gray16le" if depth else "bgr0"
        for _ in range(2):
            frame = av.VideoFrame.from_ndarray(pixels, format=pixel_format)
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)

    item = VideoItem(str(video_path))
    try:
        assert item.media_loaded
        item.show()
        received = []
        item._decoder.frame_ready.connect(received.append)
        item.set_time(0)
        wait_until(lambda: bool(received), "Video decoder did not deliver a QImage")
        image = received[-1]
        assert (image.width(), image.height()) == (16, 16)
        if depth:
            assert image.pixelColor(0, 0).getRgb()[:3] == (0, 0, 0)
            assert image.pixelColor(1, 1).getRgb()[:3] != (0, 0, 0)
            assert item.depth_lut is not None
        else:
            assert image.pixelColor(0, 0).getRgb()[:3] == (255, 0, 0)
        assert not item.grab().isNull()
    finally:
        decoder = item._decoder
        item.release()
        item.close()
        assert not decoder.isRunning()


def test_signal_image(application):
    from qtpy.QtWidgets import QWidget
    from robot_log_visualizer.signal_provider.matfile_signal_provider import MatfileSignalProvider
    from robot_log_visualizer.ui.image_item import ImageItem, ImageLayout

    provider = MatfileSignalProvider(0.03, "test")
    item = ImageItem(provider, [], ImageLayout(2, 2))
    try:
        image = item._to_qimage(np.array([0.0, 0.25, 0.5, 1.0]))
        assert (image.width(), image.height()) == (2, 2)
        assert image.pixelColor(0, 0).getRgb()[:3] == (0, 0, 0)
        assert image.pixelColor(1, 1).getRgb()[:3] != (0, 0, 0)
        item.show()
        item._views[0].set_image(image)
        assert not item.grab().isNull()
        assert isinstance(item.colorbar(), QWidget)
    finally:
        item.release()
        item.close()
