# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Light and dark themes, plot styling and signal colors."""

import pytest

from helpers import contrast_ratio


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


def test_3d_view_background_follows_the_theme(visualizer):
    from robot_log_visualizer.ui.theme import scene_background

    window, provider = visualizer
    sent = []
    provider.set_background = lambda top, bottom: sent.append((top, bottom))
    for mode in ("light", "dark"):
        window.theme_actions[mode].trigger()
        top, bottom = sent[-1]
        assert (top, bottom) == scene_background(window.theme.app.palette())
        brightness = [sum(color) / 3 for color in (top, bottom)]
        if mode == "light":
            assert min(brightness) > 0.75
        else:
            # lighter than black, so that the dark parts of the robot are visible
            assert 0.1 < max(brightness) < 0.35
