# Copyright (C) 2022 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# This software may be modified and distributed under the terms of the
# Released under the terms of the BSD 3-Clause License

import os
import pathlib
# for logging
from time import localtime, strftime

import numpy as np
# QtPy abstraction
from qtpy import QtWebEngineWidgets  # noqa: F401
from qtpy import QtGui, QtWidgets
from qtpy.QtCore import QMutexLocker, QSize, Qt, QTimer, QUrl, Slot
from qtpy.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QToolButton,
                            QTreeWidgetItem, QWidget)

from robot_log_visualizer.plotter.pyqtgraph_viewer_canvas import TimeAxisLink
from robot_log_visualizer.robot_visualizer.meshcat_provider import \
    MeshcatProvider
from robot_log_visualizer.signal_provider.log_loader import LogLoader
from robot_log_visualizer.signal_provider.log_videos import (find_log_videos,
                                                          video_start_time)
from robot_log_visualizer.signal_provider.matfile_signal_provider import (
    MIN_ROBOT_MODEL_URI_VERSION, MatfileSignalProvider, parse_version)
from robot_log_visualizer.signal_provider.realtime_signal_provider import (
    ROBOT_REALTIME_KEY, RealtimeSignalProvider, are_deps_installed)
from robot_log_visualizer.signal_provider.signal_provider import (
    ProviderType, SignalProvider)
from robot_log_visualizer.ui.base_tracking import BaseTracking
from robot_log_visualizer.ui.dialogs import (AboutDialog, SetRobotModelDialog,
                                             build_plot_title_box_dialog)
from robot_log_visualizer.ui.grid_layout import (GridLayoutButton,
                                                 grid_layout_icon)
from robot_log_visualizer.ui.icons import get_icon
from robot_log_visualizer.ui.image_item import ImageItem
from robot_log_visualizer.ui.log_view import Logger, LogView
from robot_log_visualizer.ui.plot_item import PlotGridTab
from robot_log_visualizer.ui.signal_menu import SignalMenu
from robot_log_visualizer.ui.signal_tree import (SIGNAL_COLOR_ROLE, SignalSearch,
                                                 populate_signal_tree,
                                                 populate_text_log_tree,
                                                 select_signals, selected_signals,
                                                 selected_text_log)
from robot_log_visualizer.ui.tab_style import SideTabStyle
from robot_log_visualizer.ui.theme import (
    ThemeController, is_dark, readable_color, scene_background, window_stylesheet)
# QtDesigner generated classes
from robot_log_visualizer.ui.ui_loader import load_ui
from robot_log_visualizer.ui.video_grid import VideoGridTab
from robot_log_visualizer.ui.video_item import VideoItem
from robot_log_visualizer.utils.utils import PeriodicThreadState, format_time

class RobotViewerMainWindow(QtWidgets.QMainWindow):
    """Main window: it shows the signals, the robot and the videos of the open log.

    The window owns the widgets and connects them: the data are read by the signal providers
    (robot_log_visualizer.signal_provider), and the parts of the window are implemented in the
    other modules of robot_log_visualizer.ui.
    """

    # playback speeds that can be selected, the default one is 1x
    SPEED_OPTIONS = (0.25, 0.5, 1.0, 1.5, 2.0, 4.0)

    def __init__(self, signal_provider_period, meshcat_provider, animation_period):
        super().__init__()
        self.ui = load_ui("visualizer.ui", self)
        self.setWindowIcon(get_icon("icon.png"))

        self.signal_provider_period = signal_provider_period
        self.animation_period = animation_period
        self.signal_provider: SignalProvider = None
        self.meshcat_provider: MeshcatProvider = meshcat_provider
        self.dataset_loaded = False
        # True while the user drags the time slider, the playback does not move it meanwhile
        self.slider_pressed = False
        self._closing = False
        self._log_loader = None
        self._progress_dialog = None

        self.plot_tabs = []
        # all the plots show the same time range
        self.time_axis_link = TimeAxisLink(self)
        self.video_items = []
        # grid showing the videos chosen by the user, created when a log with videos is opened
        self.video_grid = None
        # images rendered from logged signals, indexed by the path of the signal
        self.image_items = {}

        self.about = AboutDialog(self)
        # the camera of the 3D view follows the base of the robot
        self.base_tracking = BaseTracking(self.ui.meshcatView)
        self._setup_side_tabs()
        self._setup_plot_tabs()
        self._setup_logs()
        self._setup_signal_tree()
        self._setup_playback()
        self._setup_menus()
        self._setup_realtime()
        self.ui.meshcatView.setUrl(QUrl(meshcat_provider._meshcat_visualizer.viewer.url()))
        self._update_theme()

    def _setup_side_tabs(self):
        """Tabs with icons on the sides: 3D view and videos on the right, logs at the bottom."""
        self._side_tab_styles = []
        for tabs in (self.ui.meshcatAndVideoTab, self.ui.tabWidget):
            bar = tabs.tabBar()
            style = SideTabStyle()
            style.setParent(bar)
            self._side_tab_styles.append((bar, style))
            bar.setIconSize(QSize(20, 20))
        for index, label in enumerate(("Text logs", "Application log")):
            self.ui.tabWidget.setTabToolTip(index, label)
            self.ui.tabWidget.tabBar().setAccessibleTabName(index, label)
        self.ui.meshcatAndVideoTab.setTabToolTip(0, "3D robot viewer")
        self.ui.meshcatAndVideoTab.tabBar().setAccessibleTabName(0, "3D robot viewer")

    def _setup_plot_tabs(self):
        self.tool_button = QToolButton()
        self.tool_button.setObjectName("addPlotButton")
        self.tool_button.setText("+")
        self.tool_button.setToolTip("Add a plot tab")
        self.tool_button.setAccessibleName("Add a plot tab")
        self.tool_button.clicked.connect(self.toolButton_on_click)

        # selector of the grid of plots shown in the current tab
        self.plot_layout_button = GridLayoutButton("Split the current tab in multiple plots")
        self.plot_layout_button.layout_selected.connect(self.plotLayout_on_select)

        corner_widget = QWidget()
        corner_layout = QHBoxLayout(corner_widget)
        corner_layout.setContentsMargins(0, 0, 0, 0)
        corner_layout.setSpacing(2)
        corner_layout.addWidget(self.plot_layout_button)
        corner_layout.addWidget(self.tool_button)
        self.ui.tabPlotWidget.setCornerWidget(corner_widget)
        self.ui.tabPlotWidget.tabBarDoubleClicked.connect(self.plotTabBar_on_doubleClick)
        self.ui.tabPlotWidget.currentChanged.connect(self.plotTabBar_currentChanged)
        self.toolButton_on_click()

    def _setup_logs(self):
        # messages of the viewer, the debug ones are shown on request
        self.application_log = LogView(
            lambda t: strftime("%H:%M:%S", localtime(t)),
            clearable=True,
            hidden_levels=("DEBUG",),
        )
        self.application_log.setObjectName("applicationLogView")
        self.ui.verticalLayout_2.addWidget(self.application_log)
        self.logger = Logger(self.application_log)
        self.logger.write_to_log("Robot Viewer started.")

        # messages logged by the robot, the one at the current time is highlighted
        self.text_log_view = LogView(
            format_time,
            follow_label="Follow playback",
            activate_label="Go to this time",
        )
        self.text_log_view.setObjectName("textLogView")
        self.text_log_view.follow_button.setToolTip("Keep the message at the current time visible")
        self.text_log_view.set_empty_text("Open a log and select a source on the left to read its messages")
        self.text_log_view.entry_activated.connect(self.__on_text_log_activated)
        self.ui.splitter_3.addWidget(self.text_log_view)
        self.ui.splitter_3.setStretchFactor(1, 10)
        self.ui.yarpTextLogTreeWidget.itemClicked.connect(self.textLogTreeWidget_on_click)

    def _setup_signal_tree(self):
        tree = self.ui.variableTreeWidget
        tree.itemClicked.connect(self.variableTreeWidget_on_click)
        self._signal_search = SignalSearch(tree, self)
        self.variable_filter = self._signal_search.line_edit
        # actions on the signals, e.g. show them in the 3D view
        self.signal_menu = SignalMenu(
            tree,
            self.meshcat_provider,
            lambda: self.signal_provider,
            open_log=self.open_mat_file,
            has_image=lambda key: key in self.image_items,
            add_image=self.__add_image_item,
            remove_image=self.__remove_image_item,
            base_changed=self.__track_robot_base,
        )
        tree.setContextMenuPolicy(Qt.CustomContextMenu)
        tree.customContextMenuRequested.connect(self.signal_menu.exec_at)

    def _setup_playback(self):
        for button, label in (
            (self.ui.startButton, "Play"),
            (self.ui.pauseButton, "Pause"),
            (self.ui.refreshButton, "Refresh metadata"),
        ):
            button.setToolTip(label)
            button.setAccessibleName(label)
        for speed in self.SPEED_OPTIONS:
            self.ui.speedComboBox.addItem(f"{speed}x")
        self.ui.speedComboBox.setCurrentIndex(self.SPEED_OPTIONS.index(1.0))
        self.ui.speedComboBox.currentIndexChanged.connect(self.speedComboBox_on_changed)
        self.ui.pauseButton.clicked.connect(self.pauseButton_on_click)
        self.ui.startButton.clicked.connect(self.startButton_on_click)

        self.ui.timeSlider.sliderReleased.connect(self.timeSlider_on_release)
        self.ui.timeSlider.sliderPressed.connect(self.timeSlider_on_pressed)
        self.ui.timeSlider.sliderMoved.connect(self.timeSlider_on_sliderMoved)
        self.ui.timeSlider.actionTriggered.connect(self.timeSlider_on_actionTriggered)
        self.ui.timeLabel.setText(self.format_time(0))
        self.ui.timeLabel.setToolTip("Current time / duration of the log")
        self.__setup_playback_menu()

    def _setup_menus(self):
        self.ui.actionQuit.triggered.connect(self.close)
        self.ui.actionOpen.triggered.connect(self.open_mat_file)
        self.ui.actionAbout.triggered.connect(self.open_about)
        self.ui.actionSet_Robot_Model.triggered.connect(self.open_set_robot_model)

        self.theme = ThemeController(QtWidgets.QApplication.instance(), self)
        self.theme_menu = self.ui.menuEdit.addMenu("Theme")
        theme_group = QtWidgets.QActionGroup(self.theme_menu)
        self.theme_actions = {}
        for mode, label in (("system", "System"), ("light", "Light"), ("dark", "Dark")):
            action = self.theme_menu.addAction(label)
            action.setCheckable(True)
            action.setActionGroup(theme_group)
            action.setChecked(mode == self.theme.mode)
            action.triggered.connect(lambda checked=False, mode=mode: self.theme.set_mode(mode))
            self.theme_actions[mode] = action
        self.theme.changed.connect(self._update_theme)

    def _setup_realtime(self):
        if are_deps_installed():
            self.ui.actionRealtime_Connect.triggered.connect(self.connect_realtime_logger)
        else:
            self.ui.actionRealtime_Connect.setEnabled(False)

        # the refresh button is only relevant for realtime connections, it blinks when new
        # metadata are available
        self.ui.refreshButton.clicked.connect(self.refreshButton_on_click)
        self.ui.refreshButton.setEnabled(False)
        self.refresh_button_blink_state = False
        self.refresh_button_timer = QTimer(self)
        self.refresh_button_timer.timeout.connect(self._toggle_refresh_button_style)
        self.refresh_button_timer.setInterval(500)
        self.metadata_check_timer = QTimer(self)
        self.metadata_check_timer.timeout.connect(self._check_for_new_metadata)
        self.metadata_check_timer.setInterval(2000)

    def _update_theme(self):
        dark = is_dark(self.theme.app.palette())
        self.setStyleSheet(window_stylesheet(self.theme.app.palette()))
        # the stylesheet sets the font of the label, and the text must not move the slider
        self.ui.timeLabel.ensurePolished()
        self.ui.timeLabel.setMinimumWidth(
            self.ui.timeLabel.fontMetrics().horizontalAdvance("00:00.00 / 00:00.00") + 8
        )
        # Qt 5's stylesheet wrapper replaces an already-installed tab style.
        for bar, style in self._side_tab_styles:
            bar.setStyle(style)
        for tab in self.plot_tabs:
            for plot_item in tab.plot_items:
                plot_item.canvas.setPalette(self.theme.app.palette())
        self.text_log_view.update_theme()
        self.meshcat_provider.set_background(*scene_background(self.theme.app.palette()))
        self.application_log.update_theme()
        for button, name in (
            (self.ui.startButton, "action-play.svg"),
            (self.ui.pauseButton, "action-pause.svg"),
            (self.ui.refreshButton, "action-refresh.svg"),
            (self.ui.actionOpen, "action-open.svg"),
            (self.ui.actionRealtime_Connect, "action-realtime.svg"),
            (self.ui.actionQuit, "action-quit.svg"),
            (self.ui.actionSet_Robot_Model, "action-options.svg"),
            (self.theme_menu, "action-theme.svg"),
            (self.ui.actionAbout, "action-about.svg"),
        ):
            button.setIcon(get_icon(name))
        for button in self.ui.tabPlotWidget.findChildren(QToolButton, "plotTabCloseButton"):
            button.setIcon(get_icon("action-close.svg"))
        for index, name in enumerate(
            ("tab-text-log.svg", "tab-app-log.svg")
        ):
            self.ui.tabWidget.setTabIcon(index, get_icon(name))
        for index in range(self.ui.meshcatAndVideoTab.count()):
            widget = self.ui.meshcatAndVideoTab.widget(index)
            if widget is self.ui.meshcatTab:
                icon = get_icon("tab-3d.svg")
            elif widget is self.video_grid:
                icon = grid_layout_icon(2, 2)
            else:
                icon = get_icon("tab-video.svg")
            self.ui.meshcatAndVideoTab.setTabIcon(index, icon)
        iterator = QtWidgets.QTreeWidgetItemIterator(self.ui.variableTreeWidget)
        while iterator.value():
            item = iterator.value()
            color = item.data(0, SIGNAL_COLOR_ROLE)
            if color:
                item.setForeground(0, QtGui.QBrush(readable_color(color, dark)))
            iterator += 1

    def keyPressEvent(self, event):
        if not self.dataset_loaded:
            return
        # If the user presses the space bar, the play/pause state is toggled.
        if event.key() == Qt.Key_Space and not event.modifiers():
            if self.ui.startButton.isEnabled():
                self.ui.startButton.click()
            elif self.ui.pauseButton.isEnabled():
                self.ui.pauseButton.click()

    def __setup_playback_menu(self):
        menu = QtWidgets.QMenu("&Playback", self)
        self.ui.menubar.insertMenu(self.ui.menuHelp.menuAction(), menu)
        self.playback_actions = {}
        for name, text, shortcut, slot in (
            ("previous_sample", "Previous sample", "Ctrl+B", lambda: self.__step_index(-1)),
            ("next_sample", "Next sample", "Ctrl+F", lambda: self.__step_index(1)),
            (None, None, None, None),
            ("back_1s", "Back 1 s", "Shift+Left", lambda: self.__step_time(-1.0)),
            ("forward_1s", "Forward 1 s", "Shift+Right", lambda: self.__step_time(1.0)),
            ("back_10s", "Back 10 s", "Ctrl+Shift+Left", lambda: self.__step_time(-10.0)),
            ("forward_10s", "Forward 10 s", "Ctrl+Shift+Right", lambda: self.__step_time(10.0)),
            (None, None, None, None),
            ("start", "Go to start", "Ctrl+Home", lambda: self.seek_index(0)),
            ("end", "Go to end", "Ctrl+End", lambda: self.seek_index(len(self.signal_provider) - 1)),
        ):
            if name is None:
                menu.addSeparator()
                continue
            action = menu.addAction(text)
            action.setShortcut(QtGui.QKeySequence(shortcut))
            action.triggered.connect(slot)
            self.playback_actions[name] = action
        self.__update_playback_actions()

    def __update_playback_actions(self):
        enabled = (
            self.dataset_loaded
            and self.signal_provider is not None
            and self.signal_provider.provider_type == ProviderType.OFFLINE
        )
        for action in self.playback_actions.values():
            action.setEnabled(enabled)

    format_time = staticmethod(format_time)

    def __update_time_label(self):
        provider = self.signal_provider
        text = self.format_time(provider.current_time)
        if provider.provider_type == ProviderType.OFFLINE:
            text += " / " + self.format_time(provider.end_time - provider.initial_time)
        self.ui.timeLabel.setText(text)

    def seek_index(self, index):
        """Move the dataset, the plots, the videos and the text logs to the sample index."""
        if not self.dataset_loaded or self.signal_provider.provider_type != ProviderType.OFFLINE:
            return
        index = max(0, min(int(index), len(self.signal_provider) - 1))
        self.slider_pressed = True
        self.signal_provider.update_index(index)
        self.ui.timeSlider.setValue(index)
        self.__update_time_label()
        self.text_log_view.set_current(
            self.find_text_log_index(self.get_text_log_item_path())
        )
        self.__set_videos_position(index / max(1, self.ui.timeSlider.maximum()))
        plot_tab = self.__current_plot_tab()
        if plot_tab is not None:
            for plot_item in plot_tab.visible_plot_items:
                plot_item.canvas.update_vline_value(self.signal_provider.current_time)
        self.__track_robot_base()
        self.slider_pressed = False

    def seek_time(self, seconds):
        """Move to the first sample at or after the time from the beginning of the log."""
        provider = self.signal_provider
        target = provider.initial_time + seconds
        self.seek_index(int(np.searchsorted(provider.timestamps, target, side="left")))

    def __step_index(self, steps):
        if self.dataset_loaded:
            self.seek_index(self.signal_provider.index + steps)

    def __step_time(self, seconds):
        if not self.dataset_loaded:
            return
        provider = self.signal_provider
        target = provider.initial_time + provider.current_time + seconds
        index = int(np.searchsorted(provider.timestamps, target, side="left"))
        # move at least one sample, also when the samples are sparser than the step
        if index == provider.index:
            index += 1 if seconds > 0 else -1
        self.seek_index(index)

    def toolButton_on_click(self):
        plot_tab = PlotGridTab(
            self.animation_period, self.signal_provider, time_link=self.time_axis_link
        )
        plot_tab.active_plot_changed.connect(
            lambda plot_item, plot_tab=plot_tab: self.plotGrid_on_activePlotChanged(
                plot_tab, plot_item
            )
        )
        self.plot_tabs.append(plot_tab)
        self.ui.tabPlotWidget.addTab(plot_tab, "Plot")
        self.__update_plot_tab_close_buttons()

    def __update_plot_tab_close_buttons(self):
        """Show a close button on the plot tabs, unless only one tab is left.

        The native close button ignores the stylesheet margins and touches the tab border,
        hence the button is wrapped in a widget that keeps it away from the border.
        """
        bar = self.ui.tabPlotWidget.tabBar()
        closable = bar.count() > 1
        for index in range(bar.count()):
            container = bar.tabButton(index, QtWidgets.QTabBar.RightSide)
            if closable and container is None:
                container = QWidget()
                layout = QHBoxLayout(container)
                layout.setContentsMargins(2, 0, 8, 0)
                button = QToolButton(container)
                button.setObjectName("plotTabCloseButton")
                button.setToolTip("Close plot tab")
                button.setAccessibleName("Close plot tab")
                button.setIcon(get_icon("action-close.svg"))
                button.setIconSize(QSize(12, 12))
                button.setFixedSize(18, 18)
                button.clicked.connect(
                    lambda _checked=False, container=container: self.__close_plot_tab_of(
                        container
                    )
                )
                layout.addWidget(button)
                bar.setTabButton(index, QtWidgets.QTabBar.RightSide, container)
            elif not closable and container is not None:
                bar.setTabButton(index, QtWidgets.QTabBar.RightSide, None)
                container.deleteLater()

    def __close_plot_tab_of(self, container):
        bar = self.ui.tabPlotWidget.tabBar()
        for index in range(bar.count()):
            if bar.tabButton(index, QtWidgets.QTabBar.RightSide) is container:
                self.plotTabCloseButton_on_click(index)
                return

    def __current_plot_tab(self):
        index = self.ui.tabPlotWidget.currentIndex()
        if 0 <= index < len(self.plot_tabs):
            return self.plot_tabs[index]
        return None

    def plotLayout_on_select(self, rows, cols):
        plot_tab = self.__current_plot_tab()
        if plot_tab is None:
            return
        plot_tab.set_shape(rows, cols)
        if self.signal_provider is not None:
            for plot_item in plot_tab.visible_plot_items:
                plot_item.canvas.update_vline_value(self.signal_provider.current_time)

    def plotGrid_on_activePlotChanged(self, plot_tab, plot_item):
        if plot_tab is self.__current_plot_tab():
            self.__select_plotted_signals_in_tree(plot_item)

    def timeSlider_on_actionTriggered(self, action):
        # keyboard and clicks on the groove move the slider without sliderMoved
        if action != QtWidgets.QAbstractSlider.SliderMove:
            self.seek_index(self.ui.timeSlider.sliderPosition())

    def timeSlider_on_pressed(self):
        self.slider_pressed = True

    def timeSlider_on_sliderMoved(self):
        index = int(self.ui.timeSlider.value())
        dataset_percentage = float(index) / float(self.ui.timeSlider.maximum())

        self.signal_provider.set_dataset_percentage(dataset_percentage)
        self.__update_time_label()
        self.__update_image_items()

        # Defer heavy work (video seek, text-log highlight) so the slider
        # stays responsive while dragging.  The deferred work is performed
        # once the user releases the slider (timeSlider_on_release).

    def timeSlider_on_release(self):
        index = int(self.ui.timeSlider.value())
        dataset_percentage = float(index) / float(self.ui.timeSlider.maximum())

        self.signal_provider.set_dataset_percentage(dataset_percentage)
        self.__set_videos_position(dataset_percentage)

        self.__update_time_label()
        self.text_log_view.set_current(
            self.find_text_log_index(self.get_text_log_item_path())
        )
        self.slider_pressed = False

    def startButton_on_click(self):
        self.ui.startButton.setEnabled(False)
        self.ui.pauseButton.setEnabled(True)
        self.signal_provider.state = PeriodicThreadState.running
        self.meshcat_provider.state = PeriodicThreadState.running

        self.logger.write_to_log("Dataset started.")

    def pauseButton_on_click(self):
        self.ui.pauseButton.setEnabled(False)
        self.ui.startButton.setEnabled(True)

        self.signal_provider.state = PeriodicThreadState.pause
        self.meshcat_provider.state = PeriodicThreadState.pause

        self.logger.write_to_log("Dataset paused.")

    def speedComboBox_on_changed(self, index):
        speed = self.SPEED_OPTIONS[index]
        if self.signal_provider is not None:
            self.signal_provider.playback_speed = speed
        self.logger.write_to_log(f"Playback speed set to {speed}x.")

    def plotTabCloseButton_on_click(self, index):
        self.plot_tabs[index].quit_animation()
        del self.plot_tabs[index]
        self.ui.tabPlotWidget.removeTab(index)
        self.__update_plot_tab_close_buttons()

    def plotTabBar_on_doubleClick(self, index):
        dlg, plot_title = build_plot_title_box_dialog()
        if dlg.exec_() == QDialog.Accepted:
            self.ui.tabPlotWidget.setTabText(index, plot_title.text())

    def variableTreeWidget_on_click(self):
        paths, legends = selected_signals(self.ui.variableTreeWidget)
        self.logger.write_to_log(f"Selected paths: {paths}", "DEBUG")
        if paths:
            self.__current_plot_tab().active_plot.canvas.update_plots(paths, legends)

    def find_text_log_index(self, path):
        if not path:
            return None

        current_time = self.signal_provider.current_time
        initial_time = self.signal_provider.initial_time

        ref = self.signal_provider.text_logging_data
        for key in path:
            ref = ref[key]

        # Use binary search (O(log n)) instead of linear scan (O(n))
        ts = ref["timestamps"]
        target = current_time + initial_time
        idx = np.searchsorted(ts, target, side="right") - 1
        if idx < 0:
            return None
        return int(idx)

    def show_text_log(self, path):
        initial_time = self.signal_provider.initial_time
        ref = self.signal_provider.text_logging_data
        for key in path:
            ref = ref[key]

        self.text_log_view.set_entries(
            (timestamp - initial_time, message.level, message.text)
            for timestamp, message in zip(np.atleast_1d(ref["timestamps"]), ref["data"])
        )

    def __on_text_log_activated(self, row):
        """Move the log to the time of the activated text message."""
        entries = self.text_log_view.model.entries
        if self.dataset_loaded and 0 <= row < len(entries):
            self.seek_time(entries[row].time)

    def get_text_log_item_path(self):
        return selected_text_log(self.ui.yarpTextLogTreeWidget)

    def textLogTreeWidget_on_click(self):
        path = self.get_text_log_item_path()
        if path:
            self.show_text_log(path)
            self.text_log_view.set_current(self.find_text_log_index(path))

    def plotTabBar_currentChanged(self, index):
        # pause all the animations except the one that is selected, this is done to avoid the overhead of the animations
        for i, plot_tab in enumerate(self.plot_tabs):
            plot_tab.set_animated(i == index)

        plot_tab = self.__current_plot_tab()
        if plot_tab is None:
            return

        self.plot_layout_button.set_current(*plot_tab.shape)

        self.__select_plotted_signals_in_tree(plot_tab.active_plot)

    def __select_plotted_signals_in_tree(self, plot_item):
        select_signals(self.ui.variableTreeWidget, plot_item.canvas._curves.keys())

    @Slot()
    def update_index(self):
        if self.slider_pressed:
            return

        index = self.signal_provider.index
        current_time = self.signal_provider.current_time

        self.ui.timeSlider.setValue(index)
        self.__update_time_label()

        # Also push the current time to the plots of the active tab so the vline stays
        # in sync with the selected index. This complements the canvas timer-
        # driven updates rather than replacing them.
        plot_tab = self.__current_plot_tab()
        if plot_tab is not None:
            for plot_item in plot_tab.visible_plot_items:
                plot_item.canvas.update_vline_value(current_time)

        # Only update text log highlight if a text log entry is selected
        text_path = self.get_text_log_item_path()
        if text_path:
            self.text_log_view.set_current(
                self.find_text_log_index(text_path)
            )

        # Only seek videos that are loaded
        slider_max = self.ui.timeSlider.maximum()
        if slider_max > 0:
            self.__set_videos_position(float(index) / float(slider_max))
        self.__track_robot_base()

    def __track_robot_base(self):
        """Keep the robot in the 3D view when the position of its base is logged."""
        path = self.signal_menu.robot_state_path.base_position_path
        position = None
        if path and self.signal_provider is not None:
            position = self.signal_provider.get_item_from_path_at_index(path, self.signal_provider.index)
        self.base_tracking.follow(position)

    def __set_videos_position(self, dataset_percentage):
        """Seek the videos to the current instant of the dataset.

        If the time of the first frame of a video is known, the position is computed from the
        time, otherwise the video is assumed to span the entire dataset.
        """
        self.__update_image_items()

        current_time = self.signal_provider.initial_time + self.signal_provider.current_time
        for video_item in self.video_items:
            if not video_item.media_loaded:
                continue
            if video_item.start_time is not None:
                position = max(0.0, current_time - video_item.start_time)
            else:
                position = dataset_percentage * video_item.duration
            video_item.set_time(position)

    def __update_image_items(self):
        for image_item in self.image_items.values():
            image_item.refresh()

    def closeEvent(self, event):
        self._closing = True
        if self._log_loader is not None:
            self._log_loader.cancel()
            self._log_loader.wait()

        # ensure update callbacks are not triggered while tearing down the UI
        if self.signal_provider is not None:
            try:
                self.signal_provider.update_index_signal.disconnect(self.update_index)
            except (TypeError, RuntimeError):
                # ignore if already disconnected
                pass

        # stop timers/animations before widgets disappear
        for plot_tab in self.plot_tabs:
            plot_tab.quit_animation()

        # gracefully stop worker threads before deleting widgets they use
        if self.signal_provider is not None:
            self.signal_provider.state = PeriodicThreadState.closed
            self.signal_provider.wait()

        # Stop the meshcat_provider if exists
        if self.meshcat_provider is not None:
            self.meshcat_provider.state = PeriodicThreadState.closed
            self.meshcat_provider.wait()

        # release multimedia resources explicitly to avoid late callbacks
        # while closing
        if self.video_grid is not None:
            self.video_grid.release()
        for video_item in self.video_items:
            video_item.release()
            video_item.deleteLater()
        self.video_items.clear()

        for image_item in self.image_items.values():
            image_item.release()
            image_item.deleteLater()
        self.image_items.clear()

        # Stop timers
        if hasattr(self, "metadata_check_timer"):
            self.metadata_check_timer.stop()
        if hasattr(self, "refresh_button_timer"):
            self.refresh_button_timer.stop()

        event.accept()

    def apply_variable_filter(self):
        """Hide the signals that do not match the search text."""
        self._signal_search.apply()

    @property
    def is_loading(self):
        return self._log_loader is not None

    def __load_mat_file(self, file_name):
        """Read the log in a worker thread, the GUI is populated once it has been read."""
        if self.is_loading:
            return False
        provider = MatfileSignalProvider(self.signal_provider_period, "robot_logger_device")
        self._log_loader = LogLoader(provider, file_name, self)
        dialog = QtWidgets.QProgressDialog(
            f"Opening {pathlib.Path(file_name).name}…", "Cancel", 0, 100, self
        )
        dialog.setWindowTitle("Opening log")
        dialog.setWindowModality(Qt.WindowModal)
        dialog.setMinimumDuration(300)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        dialog.setValue(0)
        dialog.canceled.connect(self._log_loader.cancel)
        # the loader stops once the signal that is being read has been read
        dialog.canceled.connect(lambda: dialog.setLabelText("Cancelling…"))
        self._progress_dialog = dialog
        self._log_loader.progress.connect(dialog.setValue)
        self._log_loader.loaded.connect(
            lambda provider, file_name=file_name: self.__on_mat_file_read(file_name, provider)
        )
        self._log_loader.failed.connect(
            lambda error, file_name=file_name: self.__on_mat_file_failed(file_name, error)
        )
        self._log_loader.cancelled.connect(
            lambda file_name=file_name: self.logger.write_to_log(
                f"Opening '{file_name}' cancelled."
            )
        )
        self._log_loader.finished.connect(self.__on_log_loader_finished)
        self.ui.actionOpen.setEnabled(False)
        self.logger.write_to_log(f"Opening '{file_name}'...")
        self._log_loader.start()
        return True

    def __on_log_loader_finished(self):
        self._log_loader.deleteLater()
        self._log_loader = None
        self._progress_dialog.close()
        self._progress_dialog.deleteLater()
        self._progress_dialog = None
        self.ui.actionOpen.setEnabled(True)

    def __on_mat_file_failed(self, file_name, error):
        message = f"Unable to open '{file_name}': {error}"
        self.logger.write_to_log(message, "ERROR")
        box = QtWidgets.QMessageBox(
            QtWidgets.QMessageBox.Warning, "Unable to open the log", message,
            QtWidgets.QMessageBox.Ok, self,
        )
        box.setAttribute(Qt.WA_DeleteOnClose)
        box.open()

    def __on_mat_file_read(self, file_name, signal_provider):
        if self._closing:
            return
        self.time_axis_link.reset()
        self.signal_provider = signal_provider
        self.signal_provider.playback_speed = self.SPEED_OPTIONS[self.ui.speedComboBox.currentIndex()]
        self.signal_provider.start()

        self.signal_provider.register_update_index(self.update_index)

        # add signal provider to the plot items
        for plot_tab in self.plot_tabs:
            plot_tab.set_signal_provider(self.signal_provider)

        # load the model and load the provider
        self.meshcat_provider.set_signal_provider(self.signal_provider)
        if not self.__is_robot_model_available():
            self.logger.write_to_log(
                "The file uses the log format v"
                + self.signal_provider.version
                + ", where the robot model is not stored as a URI (it is stored from v"
                + ".".join(str(v) for v in MIN_ROBOT_MODEL_URI_VERSION)
                + "). The robot model is not loaded, it can be set manually before opening "
                "the file.",
                "WARNING",
            )
        elif not self.meshcat_provider.load_model(
            self.signal_provider.joints_name, self.signal_provider.robot_name
        ):
            # if not loaded we print an error but we continue
            msg = "Unable to load the model: "
            if self.meshcat_provider.model_path:
                msg = msg + self.meshcat_provider.model_path
            else:
                msg = msg + self.signal_provider.robot_name

            self.logger.write_to_log(msg, "WARNING")

        self.meshcat_provider.start()

        # populate tree
        root = list(self.signal_provider.data.keys())[0]
        root_item = QTreeWidgetItem([root])
        root_item.setFlags(root_item.flags() & ~Qt.ItemIsSelectable)
        items = populate_signal_tree(
            self.signal_provider.data[root], root_item
        )
        self.ui.variableTreeWidget.insertTopLevelItems(0, [items])
        self.apply_variable_filter()

        # populate text logging tree
        self.text_log_view.clear()
        self.text_log_view.set_empty_text(
            "Select a source on the left to read its messages"
            if self.signal_provider.text_logging_data
            else "This log has no text messages"
        )
        if self.signal_provider.text_logging_data:
            root = list(self.signal_provider.text_logging_data.keys())[0]
            root_item = QTreeWidgetItem([root])
            root_item.setFlags(root_item.flags() & ~Qt.ItemIsSelectable)
            items = populate_text_log_tree(
                self.signal_provider.text_logging_data[root], root_item
            )
            self.ui.yarpTextLogTreeWidget.insertTopLevelItems(0, [items])

        self.ui.timeSlider.setMaximum(len(self.signal_provider))
        self.ui.startButton.setEnabled(True)
        self.ui.timeSlider.setEnabled(True)
        # loading a MAT file: refresh is not relevant
        self.ui.refreshButton.setEnabled(False)

        # the videos saved next to the log are shown in tabs next to the robot
        root = self.signal_provider.data[list(self.signal_provider.data.keys())[0]]
        videos = []
        for video_label, video_filename in find_log_videos(file_name):
            video_item = VideoItem(video_filename, video_start_time(root, video_label))
            self.video_items.append(video_item)
            self.ui.meshcatAndVideoTab.addTab(video_item, get_icon("tab-video.svg"), video_label)
            videos.append((video_label, video_item))
            self.logger.write_to_log(f"Video '{video_filename}' opened.")

        if videos:
            self.__add_to_video_grid(videos)

        # show the first frame of the videos
        self.__set_videos_position(0.0)

        self.meshcat_provider.state = PeriodicThreadState.running
        self.ui.actionRealtime_Connect.setEnabled(False)

        self.dataset_loaded = True
        self.__update_playback_actions()
        self.__update_time_label()
        self.setWindowTitle(f"{pathlib.Path(file_name).name} — Robot Log Visualizer")

        # write something in the log
        self.logger.write_to_log("File '" + file_name + "' opened.")
        self.logger.write_to_log(
            "Robot name: '" + self.signal_provider.robot_name + "'."
        )
        self.logger.write_to_log("Log format version: '" + self.signal_provider.version + "'.")

    def __add_to_video_grid(self, sources):
        """Make the videos or the rendered images selectable in the video grid."""
        if self.video_grid is not None:
            for label, source in sources:
                self.video_grid.add_source(label, source)
            return
        self.video_grid = VideoGridTab(sources)
        # right after the meshcat tab
        tab_index = self.ui.meshcatAndVideoTab.insertTab(
            1, self.video_grid, grid_layout_icon(2, 2), "Video grid"
        )
        self.ui.meshcatAndVideoTab.setTabToolTip(
            tab_index, "Show multiple videos and images side by side"
        )

    def __remove_from_video_grid(self, source):
        if self.video_grid is None:
            return
        self.video_grid.remove_source(source)
        if self.video_grid.is_empty:
            self.ui.meshcatAndVideoTab.removeTab(
                self.ui.meshcatAndVideoTab.indexOf(self.video_grid)
            )
            self.video_grid.release()
            self.video_grid.deleteLater()
            self.video_grid = None

    def __is_robot_model_available(self):
        # in mat files, the robot name is a resolve-robotics-uri only from MIN_ROBOT_MODEL_URI_VERSION
        version = parse_version(self.signal_provider.version)
        return (
            self.signal_provider.provider_type != ProviderType.OFFLINE
            or (version is not None and version >= MIN_ROBOT_MODEL_URI_VERSION)
            or bool(self.meshcat_provider.custom_package_dir)
        )

    def open_mat_file(self):
        file_name, _ = QFileDialog.getOpenFileName(
            self, "Open a mat file", ".", filter="*.mat"
        )
        if file_name:
            return self.__load_mat_file(file_name)
        return False

    def open_file(self, file_name):
        """Open the log passed on the command line."""
        return self.__load_mat_file(file_name)

    def connect_realtime_logger(self):
        self.signal_provider = RealtimeSignalProvider(
            self.signal_provider_period, ROBOT_REALTIME_KEY
        )

        # Do initial connection to populate the necessary data
        if not self.signal_provider.open("/yarp-robot-logger/rt_logging"):
            self.logger.write_to_log("Could not connect to the real-time logger.", "ERROR")
            self.signal_provider = None
            self.ui.refreshButton.setEnabled(False)
            return
        # only display one root in the gui
        root = list(self.signal_provider.data.keys())[0]
        root_item = QTreeWidgetItem([root])
        root_item.setFlags(root_item.flags() & ~Qt.ItemIsSelectable)
        items = populate_signal_tree(
            self.signal_provider.data[root], root_item
        )
        self.ui.variableTreeWidget.insertTopLevelItems(0, [items])
        self.apply_variable_filter()

        if not self.meshcat_provider.load_model(
            self.signal_provider.joints_name, self.signal_provider.robot_name
        ):
            # if not loaded we print an error but we continue
            msg = "Unable to load the model: "
            if self.meshcat_provider.model_path:
                msg = msg + self.meshcat_provider.model_path
            else:
                msg = msg + self.signal_provider.robot_name

            self.logger.write_to_log(msg, "WARNING")

        # Disable these buttons for RT communication
        self.ui.startButton.setEnabled(False)
        self.ui.timeSlider.setEnabled(False)

        # start the threads accordingly
        self.signal_provider.state = PeriodicThreadState.running
        self.signal_provider.start()
        self.meshcat_provider.set_signal_provider(self.signal_provider)
        self.meshcat_provider.state = PeriodicThreadState.running
        self.meshcat_provider.start()
        for plot_tab in self.plot_tabs:
            plot_tab.set_signal_provider(self.signal_provider)

        # In realtime mode, the refresh button starts disabled until new metadata is available
        self.ui.refreshButton.setEnabled(False)
        self.ui.refreshButton.setStyleSheet("")
        self.refresh_button_blink_state = False
        # check periodically for new metadata
        self.metadata_check_timer.start()

    def open_about(self):
        self.about.show()

    def open_set_robot_model(self):
        dlg = SetRobotModelDialog(
            self.meshcat_provider,
            self,
            self.dataset_loaded,
        )
        outcome = dlg.exec_()
        if outcome == QDialog.Accepted:

            std_button = dlg.get_clicked_standard_button()

            if std_button == QtWidgets.QDialogButtonBox.SaveAll:
                if not self.dataset_loaded:
                    self.meshcat_provider.model_path = dlg.get_urdf_path()
                    self.meshcat_provider.custom_package_dir = (
                        dlg.get_package_directory()
                    )

                arrow_scaling_value = dlg.ui.arrowScaling_lineEdit.text()
                if not arrow_scaling_value:
                    arrow_scaling_value = "1.0"
                else:
                    arrow_scaling_value = float(arrow_scaling_value)
                self.signal_provider.set_custom_max_arrow(
                    not dlg.ui.arrowScaling_checkBox.isChecked(), arrow_scaling_value
                )
            if std_button == QtWidgets.QDialogButtonBox.Save:
                # we need to check which tab is selected in the dlg
                if dlg.ui.tabWidget.currentIndex() == 0:
                    if not self.dataset_loaded:
                        self.meshcat_provider.model_path = dlg.get_urdf_path()
                        self.meshcat_provider.custom_package_dir = (
                            dlg.get_package_directory()
                        )
                else:
                    arrow_scaling_value = dlg.ui.arrowScaling_lineEdit.text()
                    # if it is empty we set it to 1.0
                    if not arrow_scaling_value:
                        arrow_scaling_value = "1.0"
                    else:
                        arrow_scaling_value = float(arrow_scaling_value)
                    self.signal_provider.set_custom_max_arrow(
                        not dlg.ui.arrowScaling_checkBox.isChecked(),
                        arrow_scaling_value,
                    )

            elif self.__is_robot_model_available():
                self.meshcat_provider.load_model(
                    self.signal_provider.joints_name,
                    self.signal_provider.robot_name,
                    base_frame=dlg.ui.frameNameComboBox.currentText(),
                )

    def dropEvent(self, event):
        if len(event.mimeData().urls()) != 1:
            event.ignore()

        url = event.mimeData().urls()[0].toLocalFile()
        ext = os.path.splitext(url)[-1].lower()
        if ext == ".mat":
            self.__load_mat_file(url)
            event.accept()
        else:
            event.ignore()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.accept()
        else:
            event.ignore()

    def __add_image_item(self, item, path, image_layout):
        item_key = "/".join(path)

        # In real time mode, add the signal to the provider buffer
        if (
            self.signal_provider
            and self.signal_provider.provider_type == ProviderType.REALTIME
        ):
            signal_name = f"{ROBOT_REALTIME_KEY}::" + "::".join(path)
            self.signal_provider.add_signals_to_buffer([signal_name])

        image_item = ImageItem(self.signal_provider, path, image_layout)
        self.image_items[item_key] = image_item

        label = "/".join(path[-3:])
        self.__add_to_video_grid([(label, image_item)])
        tab_index = self.ui.meshcatAndVideoTab.addTab(
            image_item, get_icon("tab-video.svg"), label
        )
        self.ui.meshcatAndVideoTab.setTabToolTip(tab_index, item_key)
        self.ui.meshcatAndVideoTab.setCurrentIndex(tab_index)

        item.setBackground(0, QtGui.QBrush(QtGui.QColor(0, 120, 255, 70)))
        self.logger.write_to_log(
            f"Rendering '{item_key}' as a {image_layout.height}x{image_layout.width} image."
        )

    def __remove_image_item(self, item, item_key):
        image_item = self.image_items.pop(item_key)
        self.__remove_from_video_grid(image_item)
        tab_index = self.ui.meshcatAndVideoTab.indexOf(image_item)
        if tab_index >= 0:
            self.ui.meshcatAndVideoTab.removeTab(tab_index)
        image_item.release()
        image_item.deleteLater()
        item.setBackground(0, QtGui.QBrush(QtGui.QColor(0, 0, 0, 0)))

    def _toggle_refresh_button_style(self):
        """Toggle the refresh button style to create a blinking effect."""
        if self.refresh_button_blink_state:
            # Normal state
            self.ui.refreshButton.setStyleSheet("")
        else:
            # Highlighted state - use a bright color to draw attention
            self.ui.refreshButton.setStyleSheet(
                "QPushButton { background-color: #4CAF50; color: #111111; border: 2px solid #45a049; }"
            )
        self.refresh_button_blink_state = not self.refresh_button_blink_state

    def _check_for_new_metadata(self):
        """Periodically check if new metadata is available in realtime mode."""
        if not isinstance(self.signal_provider, RealtimeSignalProvider):
            return

        provider = self.signal_provider
        if provider.check_for_new_metadata():
            # New metadata is available - enable and start blinking the button
            self.ui.refreshButton.setEnabled(True)
            if not self.refresh_button_timer.isActive():
                self.refresh_button_timer.start()
            self.logger.write_to_log("New metadata available. Click refresh to update.")

    def refreshButton_on_click(self):
        """Fetch fresh realtime metadata, add only new keys, and extend the tree."""

        if not isinstance(self.signal_provider, RealtimeSignalProvider):
            self.logger.write_to_log(
                "Refresh metadata: realtime provider not connected.", "WARNING"
            )
            return

        provider = self.signal_provider
        new_items = provider.update_metadata()
        if not new_items:
            self.logger.write_to_log("Refresh metadata: no new metadata keys found.")
            return

        self.logger.write_to_log(f"New metadata keys found: {list(new_items.keys())}")

        # Treat the top-level item as the robot_realtime node
        root_item = self.ui.variableTreeWidget.topLevelItem(0)
        if root_item is None or root_item.text(0) != ROBOT_REALTIME_KEY:
            self.logger.write_to_log(
                f"Refresh metadata: '{ROBOT_REALTIME_KEY}' node not found, cannot insert.",
                "ERROR",
            )
            return

        # Merge the children of the new subtree into the existing robot_realtime node
        with QMutexLocker(provider.index_lock):
            populate_signal_tree(
                provider.data[ROBOT_REALTIME_KEY], root_item
            )
        self.apply_variable_filter()

        # After refresh, disable the button and stop blinking until new metadata arrives
        self.ui.refreshButton.setEnabled(False)
        self.refresh_button_timer.stop()
        self.ui.refreshButton.setStyleSheet("")  # Reset to normal style
        self.refresh_button_blink_state = False
