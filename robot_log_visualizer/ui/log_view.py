# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Table of log messages, with level badges, search, level filters and copy."""

import time
from collections import namedtuple

from qtpy.QtCore import (QAbstractTableModel, QModelIndex, QRectF,
                         QSortFilterProxyModel, Qt, Signal)
from qtpy.QtGui import QColor, QIcon, QKeySequence, QPainter, QPalette, QPixmap
from qtpy.QtWidgets import (QAbstractItemView, QApplication, QHBoxLayout,
                            QHeaderView, QLabel, QLineEdit, QMenu, QShortcut,
                            QStackedWidget, QStyle, QStyledItemDelegate,
                            QTableView, QToolButton, QVBoxLayout, QWidget)

from robot_log_visualizer.ui.theme import is_dark, readable_color, theme_colors

LogEntry = namedtuple("LogEntry", ["time", "level", "message"])

TIME_COLUMN, LEVEL_COLUMN, MESSAGE_COLUMN = range(3)

# levels shown by the filter buttons, the other levels are grouped with them
LEVEL_GROUPS = ("ERROR", "WARNING", "INFO", "DEBUG")
_GROUP_OF_LEVEL = {"FATAL": "ERROR", "TRACE": "DEBUG"}
_GROUP_LABELS = {"ERROR": "Errors", "WARNING": "Warnings", "INFO": "Info", "DEBUG": "Debug"}
LEVEL_COLORS = {
    "FATAL": "#b4005a",
    "ERROR": "#d62728",
    "WARNING": "#e07b00",
    "INFO": "#2ca02c",
    "DEBUG": "#1f77b4",
    "TRACE": "#7f7f7f",
}


def level_group(level):
    level = (level or "").upper()
    if level in LEVEL_GROUPS:
        return level
    return _GROUP_OF_LEVEL.get(level, "INFO")


def level_color(level, palette):
    """Color of a level, readable on the base color of the palette."""
    color = LEVEL_COLORS.get((level or "").upper(), "#7f7f7f")
    return readable_color(color, is_dark(palette), palette.color(QPalette.Base))


class LogModel(QAbstractTableModel):
    HEADERS = ("Time", "Level", "Message")

    def __init__(self, time_format, parent=None):
        super().__init__(parent)
        self._time_format = time_format
        self._entries = []
        self._current = None
        self.counts = dict.fromkeys(LEVEL_GROUPS, 0)

    @property
    def entries(self):
        return self._entries

    @property
    def current(self):
        return self._current

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._entries)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.HEADERS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        entry = self._entries[index.row()]
        column = index.column()
        if role == Qt.DisplayRole:
            if column == TIME_COLUMN:
                return self._time_format(entry.time)
            if column == LEVEL_COLUMN:
                return entry.level.upper()
            # the rows have the same height, the full message is in the tooltip
            return " ".join(entry.message.split())
        if role == Qt.ToolTipRole and column == MESSAGE_COLUMN:
            return entry.message
        if role == Qt.UserRole:
            return entry
        return None

    def set_entries(self, entries):
        self.beginResetModel()
        self._entries = list(entries)
        self._current = None
        self.counts = dict.fromkeys(LEVEL_GROUPS, 0)
        for entry in self._entries:
            self.counts[level_group(entry.level)] += 1
        self.endResetModel()

    def append(self, entry):
        row = len(self._entries)
        self.beginInsertRows(QModelIndex(), row, row)
        self._entries.append(entry)
        self.counts[level_group(entry.level)] += 1
        self.endInsertRows()

    def set_current(self, row):
        """Mark the message shown at the current time of the log."""
        if row == self._current:
            return
        previous, self._current = self._current, row
        for changed in (previous, row):
            if changed is not None and 0 <= changed < len(self._entries):
                self.dataChanged.emit(
                    self.index(changed, 0), self.index(changed, len(self.HEADERS) - 1)
                )


class LogFilterModel(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._levels = set(LEVEL_GROUPS)
        self._text = ""

    def _refilter(self, change):
        # Qt >= 6.9 asks to announce the change of the filter before applying it
        if hasattr(self, "beginFilterChange"):
            self.beginFilterChange()
            change()
            self.endFilterChange()
        else:
            change()
            self.invalidateFilter()

    def set_levels(self, levels):
        self._refilter(lambda: setattr(self, "_levels", set(levels)))

    def set_text(self, text):
        self._refilter(lambda: setattr(self, "_text", text.strip().lower()))

    def filterAcceptsRow(self, source_row, source_parent):
        entry = self.sourceModel().entries[source_row]
        if level_group(entry.level) not in self._levels:
            return False
        return not self._text or self._text in entry.message.lower()


class LogDelegate(QStyledItemDelegate):
    """Draw the level as a colored badge, and highlight the current message."""

    def __init__(self, model, parent=None):
        super().__init__(parent)
        self._model = model

    def _source_row(self, index):
        proxy = index.model()
        return proxy.mapToSource(index).row() if hasattr(proxy, "mapToSource") else index.row()

    def paint(self, painter, option, index):
        palette = option.palette
        colors = theme_colors(palette)
        selected = bool(option.state & QStyle.State_Selected)
        if self._source_row(index) == self._model.current and not selected:
            highlight = QColor(colors["accent"])
            highlight.setAlpha(60 if is_dark(palette) else 38)
            painter.fillRect(option.rect, highlight)
        if index.column() != LEVEL_COLUMN:
            if index.column() == TIME_COLUMN and not selected:
                option.palette.setColor(QPalette.Text, colors["muted"])
            super().paint(painter, option, index)
            return
        if selected:
            painter.fillRect(option.rect, palette.color(QPalette.Highlight))
        level = index.data()
        color = level_color(level, palette)
        font = option.font
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() * 0.85)
        font.setBold(True)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        width = metrics.horizontalAdvance(level) + 14
        height = metrics.height() + 4
        rect = QRectF(
            option.rect.left() + 6,
            option.rect.center().y() - height / 2 + 0.5,
            width,
            height,
        )
        background = QColor(color)
        background.setAlpha(255 if selected else (70 if is_dark(palette) else 40))
        painter.setPen(Qt.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(rect, height / 2, height / 2)
        painter.setPen(palette.color(QPalette.HighlightedText) if selected else color)
        painter.drawText(rect, Qt.AlignCenter, level)
        painter.restore()


class LogView(QWidget):
    """Searchable table of log messages."""

    #: emitted with the source row when a message is activated (double click or Enter)
    entry_activated = Signal(int)

    def __init__(self, time_format, *, clearable=False, follow_label="Follow",
                 hidden_levels=(), activate_label=None, parent=None):
        super().__init__(parent)
        self.model = LogModel(time_format, self)
        self.filter_model = LogFilterModel(self)
        self.filter_model.setSourceModel(self.model)
        self._activate_label = activate_label

        self.search = QLineEdit()
        self.search.setObjectName("logSearchLineEdit")
        self.search.setPlaceholderText("Search messages")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("Search messages")
        self.search.textChanged.connect(self.filter_model.set_text)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(6)
        toolbar.addWidget(self.search, 1)
        self.level_buttons = {}
        for group in LEVEL_GROUPS:
            button = QToolButton()
            button.setObjectName("logLevelButton")
            button.setCheckable(True)
            button.setChecked(group not in hidden_levels)
            button.setToolTip(f"Show the {_GROUP_LABELS[group].lower()} messages")
            button.toggled.connect(self._update_levels)
            toolbar.addWidget(button)
            self.level_buttons[group] = button
        self.follow_button = QToolButton()
        self.follow_button.setObjectName("logActionButton")
        self.follow_button.setText(follow_label)
        self.follow_button.setCheckable(True)
        self.follow_button.setChecked(True)
        self.follow_button.setToolTip("Keep the newest or the current message visible")
        self.follow_button.toggled.connect(lambda checked: checked and self._scroll_to_followed())
        toolbar.addWidget(self.follow_button)
        self.copy_button = QToolButton()
        self.copy_button.setObjectName("logActionButton")
        self.copy_button.setText("Copy")
        self.copy_button.setToolTip("Copy the selected messages, or all the shown messages")
        self.copy_button.clicked.connect(self.copy)
        toolbar.addWidget(self.copy_button)
        self.clear_button = None
        if clearable:
            self.clear_button = QToolButton()
            self.clear_button.setObjectName("logActionButton")
            self.clear_button.setText("Clear")
            self.clear_button.setToolTip("Remove all the messages")
            self.clear_button.clicked.connect(self.clear)
            toolbar.addWidget(self.clear_button)

        self.table = QTableView()
        self.table.setObjectName("logTable")
        self.table.setModel(self.filter_model)
        self.table.setItemDelegate(LogDelegate(self.model, self.table))
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideRight)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setSectionResizeMode(TIME_COLUMN, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(LEVEL_COLUMN, QHeaderView.Fixed)
        header.setSectionResizeMode(MESSAGE_COLUMN, QHeaderView.Stretch)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.doubleClicked.connect(self._activate)
        self.table.activated.connect(self._activate)
        copy = QShortcut(QKeySequence.Copy, self.table)
        copy.setContext(Qt.WidgetShortcut)
        copy.activated.connect(self.copy)

        self.placeholder = QLabel()
        self.placeholder.setObjectName("logPlaceholder")
        self.placeholder.setAlignment(Qt.AlignCenter)
        self.placeholder.setWordWrap(True)
        self._empty_text = "No messages"
        self.stack = QStackedWidget()
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.placeholder)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(toolbar)
        layout.addWidget(self.stack, 1)

        for signal in (self.model.modelReset, self.model.rowsInserted,
                       self.filter_model.modelReset, self.filter_model.rowsInserted,
                       self.filter_model.rowsRemoved, self.filter_model.layoutChanged):
            signal.connect(self._update_state)
        self.model.rowsInserted.connect(lambda *_: self._scroll_to_followed())
        self._update_levels()
        self.update_theme()

    def set_empty_text(self, text):
        """Text shown when there are no messages."""
        self._empty_text = text
        self._update_state()

    def set_entries(self, entries):
        """Show the messages, given as LogEntry or (time, level, message)."""
        self.model.set_entries(LogEntry._make(entry) for entry in entries)

    def append(self, entry):
        self.model.append(entry)

    def clear(self):
        self.model.set_entries([])

    def set_current(self, row):
        self.model.set_current(row)
        if self.follow_button.isChecked():
            self._scroll_to_followed()

    def selected_entries(self):
        rows = sorted(index.row() for index in self.table.selectionModel().selectedRows())
        if not rows:
            rows = range(self.filter_model.rowCount())
        return [self.filter_model.index(row, 0).data(Qt.UserRole) for row in rows]

    def copy(self, entries=None, message_only=False):
        entries = self.selected_entries() if entries is None else entries
        lines = [
            entry.message if message_only
            else f"{self.model._time_format(entry.time)}\t{entry.level.upper()}\t{entry.message}"
            for entry in entries
        ]
        QApplication.clipboard().setText("\n".join(lines))

    def update_theme(self):
        palette = QApplication.palette()
        for group, button in self.level_buttons.items():
            pixmap = QPixmap(16, 16)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(level_color(group, palette))
            painter.drawEllipse(QRectF(4, 4, 8, 8))
            painter.end()
            button.setIcon(QIcon(pixmap))
            button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        metrics = self.table.fontMetrics()
        self.table.verticalHeader().setDefaultSectionSize(metrics.height() + 10)
        self.table.horizontalHeader().resizeSection(
            LEVEL_COLUMN, metrics.horizontalAdvance("WARNING") + 30
        )
        self.table.viewport().update()

    def _update_levels(self, *_):
        self.filter_model.set_levels(
            group for group, button in self.level_buttons.items() if button.isChecked()
        )

    def _update_state(self, *_):
        for group, button in self.level_buttons.items():
            button.setText(f"{_GROUP_LABELS[group]} {self.model.counts[group]}")
        if self.model.rowCount() == 0:
            self.placeholder.setText(self._empty_text)
            self.stack.setCurrentWidget(self.placeholder)
        elif self.filter_model.rowCount() == 0:
            self.placeholder.setText("No messages match the search or the selected levels")
            self.stack.setCurrentWidget(self.placeholder)
        else:
            self.stack.setCurrentWidget(self.table)
        self.copy_button.setEnabled(self.filter_model.rowCount() > 0)

    def _scroll_to_followed(self):
        if not self.follow_button.isChecked():
            return
        current = self.model.current
        if current is None:
            self.table.scrollToBottom()
            return
        index = self.filter_model.mapFromSource(self.model.index(current, 0))
        if index.isValid():
            self.table.scrollTo(index, QAbstractItemView.PositionAtCenter)

    def _activate(self, index):
        if index.isValid():
            self.entry_activated.emit(self.filter_model.mapToSource(index).row())

    def _show_context_menu(self, position):
        index = self.table.indexAt(position)
        menu = QMenu(self)
        if index.isValid() and self._activate_label:
            menu.addAction(self._activate_label, lambda: self._activate(index))
            menu.addSeparator()
        menu.addAction("Copy", self.copy).setShortcut(QKeySequence.Copy)
        menu.addAction("Copy message", lambda: self.copy(message_only=True))
        menu.addAction("Select all", self.table.selectAll).setShortcut(QKeySequence.SelectAll)
        menu.exec_(self.table.viewport().mapToGlobal(position))


class Logger:
    """Write the messages of the viewer (e.g. the opened files) to a LogView."""

    def __init__(self, log_view):
        self.log_view = log_view

    def write_to_log(self, text, level="INFO"):
        self.log_view.append(LogEntry(time.time(), level, text))

    def clean(self):
        self.log_view.clear()
