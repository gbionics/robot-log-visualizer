# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Application theme selection and system color-scheme detection."""

import logging
import pathlib
import sys

from qtpy import API_NAME
from qtpy.QtCore import QObject, QSettings, Qt, Signal, Slot
from qtpy.QtGui import QColor, QPalette
from qtpy.QtWidgets import QStyleFactory

if sys.platform.startswith("linux"):
    try:
        from qtpy.QtDBus import QDBusConnection, QDBusInterface, QDBusVariant
    except ImportError:
        QDBusConnection = None
else:
    QDBusConnection = None


def is_dark(palette):
    return palette.color(QPalette.Base).lightness() < 128


def _luminance(color):
    channels = (color.redF(), color.greenF(), color.blueF())
    linear = [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        for c in channels
    ]
    return sum(
        weight * channel for weight, channel in zip((0.2126, 0.7152, 0.0722), linear)
    )


def readable_color(color, dark, background=None):
    """Keep signal colors distinguishable from the background."""
    color = QColor(color)
    background = QColor(background or ("#202020" if dark else "#ffffff"))
    background_luminance = _luminance(background)

    def contrast(candidate):
        foreground_luminance = _luminance(candidate)
        return (max(foreground_luminance, background_luminance) + 0.05) / (
            min(foreground_luminance, background_luminance) + 0.05
        )

    if contrast(color) >= 4.5:
        return color
    target = 255 if dark else 0
    low, high = 0.0, 1.0
    for _ in range(12):
        factor = (low + high) / 2
        candidate = QColor(
            *(round(channel + (target - channel) * factor)
              for channel in (color.red(), color.green(), color.blue()))
        )
        if contrast(candidate) >= 4.5:
            high = factor
        else:
            low = factor
    return QColor(
        *(round(channel + (target - channel) * high)
          for channel in (color.red(), color.green(), color.blue()))
    )


def _palette(colors, disabled):
    palette = QStyleFactory.create("Fusion").standardPalette()
    for role, color in colors.items():
        palette.setColor(role, QColor(color))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, QColor(disabled))
    palette.setColor(QPalette.PlaceholderText, QColor(disabled))
    return palette


def dark_palette():
    return _palette({
        QPalette.Window: "#1f2023",
        QPalette.WindowText: "#e4e6e9",
        QPalette.Base: "#17181a",
        QPalette.AlternateBase: "#202124",
        QPalette.Text: "#e4e6e9",
        QPalette.Button: "#2a2c30",
        QPalette.ButtonText: "#e4e6e9",
        QPalette.ToolTipBase: "#2f3136",
        QPalette.ToolTipText: "#e4e6e9",
        QPalette.Highlight: "#2f6bd1",
        QPalette.HighlightedText: "#ffffff",
        QPalette.Link: "#7aa7ff",
    }, "#7c828b")


def light_palette():
    return _palette({
        QPalette.Window: "#f3f4f6",
        QPalette.WindowText: "#1f2328",
        QPalette.Base: "#ffffff",
        QPalette.AlternateBase: "#f7f8fa",
        QPalette.Text: "#1f2328",
        QPalette.Button: "#ffffff",
        QPalette.ButtonText: "#1f2328",
        QPalette.ToolTipBase: "#1f2328",
        QPalette.ToolTipText: "#ffffff",
        QPalette.Highlight: "#2563eb",
        QPalette.HighlightedText: "#ffffff",
        QPalette.Link: "#1d4ed8",
    }, "#8a9099")


def theme_colors(palette):
    """Derived colors shared by the stylesheet and custom-painted widgets."""
    window = palette.color(QPalette.Window)
    surface = palette.color(QPalette.Base)
    text = palette.color(QPalette.WindowText)

    def blend(base, amount):
        return QColor(
            *(round(a * (1 - amount) + b * amount)
              for a, b in zip(base.getRgb()[:3], text.getRgb()[:3]))
        )

    return {
        "window": window,
        "surface": surface,
        "text": text,
        "border": blend(surface, 0.14),
        "strong_border": blend(surface, 0.3),
        "hover": blend(window, 0.07),
        "pressed": blend(window, 0.14),
        "muted": palette.color(QPalette.Disabled, QPalette.WindowText),
        "accent": palette.color(QPalette.Highlight),
        "accent_text": palette.color(QPalette.HighlightedText),
    }


def scene_background(palette):
    """Top and bottom colors (RGB in [0, 1]) of the background of the 3D view."""
    colors = theme_colors(palette)
    window = colors["window"]

    def mix(color, other, amount):
        return [(a * (1 - amount) + b * amount) / 255
                for a, b in zip(color.getRgb()[:3], other.getRgb()[:3])]

    if is_dark(palette):
        # a slate lighter than the window, so that the dark parts of the robot stay visible
        return mix(window, colors["text"], 0.2), mix(window, colors["accent"], 0.08)
    return mix(window, colors["surface"], 0.6), mix(window, colors["accent"], 0.18)


def window_stylesheet(palette):
    """Style the application windows using colors from the active Qt palette."""
    c = {k: v.name() for k, v in theme_colors(palette).items()}
    window, surface, text = c["window"], c["surface"], c["text"]
    border, strong_border = c["border"], c["strong_border"]
    hover, pressed, muted = c["hover"], c["pressed"], c["muted"]
    accent, accent_text = c["accent"], c["accent_text"]
    variant = "dark" if is_dark(palette) else "light"
    misc = pathlib.Path(__file__).parent / "misc"
    chevron = (misc / f"chevron-down-{variant}.svg").as_posix()
    return f"""
        QMenuBar {{ background: {window}; border-bottom: 1px solid {border}; padding: 2px 4px; }}
        QMenuBar::item {{ padding: 5px 10px; border-radius: 6px; background: transparent; }}
        QMenuBar::item:selected, QMenuBar::item:pressed {{ background: {hover}; }}
        QMenu {{
            background: {surface};
            border: 1px solid {border};
            border-radius: 8px;
            padding: 4px;
        }}
        QMenu::item {{ padding: 6px 28px 6px 12px; border-radius: 5px; }}
        QMenu::item:selected {{ background: {accent}; color: {accent_text}; }}
        QMenu::item:disabled {{ color: {muted}; }}
        QMenu::icon {{ padding-left: 8px; }}
        QMenu::separator {{ height: 1px; background: {border}; margin: 4px 8px; }}
        QToolTip {{
            background: {palette.color(QPalette.ToolTipBase).name()};
            color: {palette.color(QPalette.ToolTipText).name()};
            border: none;
            border-radius: 6px;
            padding: 5px 8px;
        }}

        QSplitter::handle {{ background: transparent; }}
        QSplitter::handle:hover {{ background: {border}; }}

        QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
        QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
        QScrollBar::handle:vertical {{ background: {strong_border}; border-radius: 3px; min-height: 32px; margin: 0 1px; }}
        QScrollBar::handle:horizontal {{ background: {strong_border}; border-radius: 3px; min-width: 32px; margin: 1px 0; }}
        QScrollBar::handle:hover {{ background: {muted}; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; background: none; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

        QTreeWidget#variableTreeWidget, QTreeWidget#yarpTextLogTreeWidget,
        QTableView#logTable, QLabel#logPlaceholder {{
            background: {surface};
            border: 1px solid {border};
            border-radius: 8px;
            padding: 4px;
        }}
        QTreeWidget#variableTreeWidget:focus, QTreeWidget#yarpTextLogTreeWidget:focus,
        QTableView#logTable:focus {{
            border-color: {accent};
        }}
        QTableView#logTable {{
            gridline-color: transparent;
            outline: none;
            selection-background-color: {accent};
            selection-color: {accent_text};
        }}
        QTableView#logTable::item {{ padding: 0 6px; border: none; }}
        QLabel#logPlaceholder {{ color: {muted}; padding: 24px; }}
        QToolButton#logLevelButton, QToolButton#logActionButton {{
            background: transparent;
            border: 1px solid {border};
            border-radius: 6px;
            min-height: 24px;
            padding: 0 9px;
            color: {muted};
        }}
        QToolButton#logActionButton {{ color: {text}; }}
        QToolButton#logLevelButton:hover, QToolButton#logActionButton:hover {{
            background: {hover};
        }}
        QToolButton#logLevelButton:checked, QToolButton#logActionButton:checked {{
            background: {surface};
            border-color: {strong_border};
            color: {text};
        }}
        QToolButton#logActionButton:disabled {{ color: {muted}; }}
        QTreeWidget::item {{ padding: 3px 2px; border-radius: 5px; }}
        QTreeWidget::item:hover:!selected {{ background: {hover}; }}
        QTreeWidget::item:selected {{ background: {accent}; color: {accent_text}; }}
        QHeaderView::section {{
            background: {surface};
            color: {muted};
            border: none;
            border-bottom: 1px solid {border};
            padding: 4px 6px;
        }}

        QTabWidget::pane {{
            background: {window};
            border: 1px solid {border};
            border-radius: 8px;
        }}
        QDialogButtonBox {{ dialogbuttonbox-buttons-have-icons: 0; }}
        QTabWidget#tabPlotWidget QTabBar::tab, QDialog QTabBar::tab {{
            background: transparent;
            border: 1px solid transparent;
            border-radius: 6px;
            padding: 6px 12px;
            margin: 2px;
            color: {muted};
        }}
        QTabWidget#tabPlotWidget QTabBar::tab:hover:!selected,
        QDialog QTabBar::tab:hover:!selected {{ background: {hover}; color: {text}; }}
        QToolButton#plotTabCloseButton {{
            background: transparent;
            border: none;
            border-radius: 4px;
            padding: 0;
        }}
        QToolButton#plotTabCloseButton:hover {{ background: {pressed}; }}
        QTabWidget#tabPlotWidget QTabBar::tab:selected, QDialog QTabBar::tab:selected {{
            background: {surface};
            border-color: {border};
            color: {text};
        }}

        QLineEdit, QComboBox, QPushButton,
        QToolButton#addPlotButton, QToolButton#gridLayoutButton {{
            background: {palette.color(QPalette.Button).name()};
            border: 1px solid {border};
            border-radius: 6px;
            min-height: 26px;
            padding: 0 8px;
        }}
        QPushButton {{ padding: 0 14px; }}
        QPushButton#startButton, QPushButton#pauseButton, QPushButton#refreshButton {{
            padding: 0 6px;
            min-width: 28px;
        }}
        QToolButton#addPlotButton, QToolButton#gridLayoutButton {{ padding: 0 4px; }}
        QLineEdit {{ selection-background-color: {accent}; }}
        QComboBox::drop-down {{
            subcontrol-origin: padding;
            subcontrol-position: center right;
            width: 18px;
            border: none;
        }}
        QComboBox::down-arrow {{ image: url("{chevron}"); width: 12px; height: 12px; }}
        QComboBox QAbstractItemView {{
            background: {surface};
            border: 1px solid {border};
            border-radius: 6px;
            padding: 4px;
            outline: none;
            selection-background-color: {accent};
            selection-color: {accent_text};
        }}
        QPushButton:hover, QToolButton#addPlotButton:hover,
        QToolButton#gridLayoutButton:hover, QComboBox:hover {{
            background: {hover};
        }}
        QLineEdit:hover {{ border-color: {strong_border}; }}
        QPushButton:pressed, QToolButton#addPlotButton:pressed,
        QToolButton#gridLayoutButton:pressed {{
            background: {pressed};
        }}
        QPushButton:disabled, QLineEdit:disabled, QComboBox:disabled {{
            background: {window};
            color: {muted};
        }}
        QPushButton:default {{
            background: {accent};
            color: {accent_text};
            border-color: {accent};
        }}
        QPushButton:focus, QToolButton#addPlotButton:focus,
        QToolButton#gridLayoutButton:focus, QComboBox:focus, QLineEdit:focus {{
            border-color: {accent};
        }}

        QLabel#timeLabel {{ font-weight: 600; }}

        QSlider#timeSlider {{ min-height: 24px; }}
        QSlider#timeSlider::groove:horizontal {{
            height: 4px;
            background: {border};
            border-radius: 2px;
        }}
        QSlider#timeSlider::sub-page:horizontal {{
            background: {accent};
            border-radius: 2px;
        }}
        QSlider#timeSlider::handle:horizontal {{
            background: {surface};
            border: 2px solid {accent};
            width: 12px;
            margin: -6px 0;
            border-radius: 8px;
        }}
        QSlider#timeSlider::handle:horizontal:hover {{ background: {accent}; }}
        QSlider#timeSlider::sub-page:horizontal:disabled {{ background: {muted}; }}
        QSlider#timeSlider::handle:horizontal:disabled {{ border-color: {muted}; }}
        QSlider#timeSlider::handle:horizontal:focus {{ border-color: {text}; }}

        QDialog QLabel#aboutTitle {{ font-size: 16pt; font-weight: 600; }}
        QDialog QLabel#aboutVersion {{ color: {muted}; }}
    """


class ThemeController(QObject):
    changed = Signal()

    def __init__(self, app, parent=None, settings=None):
        super().__init__(parent)
        self.app = app
        self.settings = settings or QSettings("gbionics", "robot-log-visualizer")
        self.native_palette = QPalette(app.palette())
        self.mode = self.settings.value("appearance/theme", "system")
        if self.mode not in ("system", "light", "dark"):
            logging.warning("Unknown saved theme %r; using system theme", self.mode)
            self.mode = "system"
        self.portal_scheme = 0
        self.portal = None
        self._setup_portal()
        hints = app.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(self._system_changed)
        self.apply()

    def _setup_portal(self):
        if QDBusConnection is None:
            return
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return
        self.portal = QDBusInterface(
            "org.freedesktop.portal.Desktop",
            "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.Settings",
            bus,
        )
        if not self.portal.isValid():
            self.portal = None
            return
        self.portal.setTimeout(1000)
        reply = self.portal.call("Read", "org.freedesktop.appearance", "color-scheme")
        if reply.arguments():
            self.portal_scheme = self._portal_value(reply.arguments()[0])
        args = (
            "org.freedesktop.portal.Desktop",
            "/org/freedesktop/portal/desktop",
            "org.freedesktop.portal.Settings",
            "SettingChanged",
        )
        if API_NAME.startswith("PySide"):
            connected = bus.connect(
                *args, self, "1_portal_changed(QString,QString,QDBusVariant)"
            )
        else:
            connected = bus.connect(*args, self._portal_changed)
        if not connected:
            logging.warning("Could not subscribe to desktop color-scheme changes")

    @staticmethod
    def _portal_value(value):
        while QDBusConnection is not None and isinstance(value, QDBusVariant):
            value = value.variant()
        return value if isinstance(value, int) else 0

    if QDBusConnection is not None:

        @Slot(str, str, QDBusVariant)
        def _portal_changed(self, namespace, key, value):
            if namespace == "org.freedesktop.appearance" and key == "color-scheme":
                self.portal_scheme = self._portal_value(value)
                self._system_changed()

    def _system_changed(self, *_):
        if self.mode == "system":
            self.apply()

    def set_mode(self, mode):
        if mode not in ("system", "light", "dark"):
            raise ValueError(f"Unknown theme: {mode}")
        self.mode = mode
        self.settings.setValue("appearance/theme", mode)
        self.apply()

    def apply(self):
        if self.mode == "system":
            hints = self.app.styleHints()
            scheme = hints.colorScheme() if hasattr(hints, "colorScheme") else None
            if hasattr(Qt, "ColorScheme") and scheme == Qt.ColorScheme.Dark:
                use_dark = True
            elif hasattr(Qt, "ColorScheme") and scheme == Qt.ColorScheme.Light:
                use_dark = False
            elif self.portal_scheme in (1, 2):
                use_dark = self.portal_scheme == 1
            else:
                use_dark = is_dark(self.native_palette)
            palette = dark_palette() if use_dark else light_palette()
        elif self.mode == "dark":
            palette = dark_palette()
        else:
            palette = light_palette()
        self.app.setPalette(palette)
        self.changed.emit()
