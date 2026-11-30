# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

from qtpy import QtWidgets
from qtpy.QtCore import Qt
from qtpy.QtGui import QColor, QBrush
from qtpy.QtWidgets import QTableWidgetItem

from robot_log_visualizer.ui.theme import is_dark, readable_color


class TextLoggingItem:
    def __init__(self, table_widget, background_color="#ffeba8"):
        self.table_widget = table_widget
        self.index_coloured_cell = None
        self.background_color = QBrush(QColor(background_color))
        self.table_widget.clear()

    def add_entry(self, text, timestamp, font_color=None):
        item = QTableWidgetItem(text)
        item_timestamp = QTableWidgetItem(f"{timestamp:.2f}")
        for cell in (item, item_timestamp):
            cell.setData(Qt.UserRole, font_color)
            self._set_foreground(cell)

        self.table_widget.insertRow(self.table_widget.rowCount())
        self.table_widget.setItem(self.table_widget.rowCount() - 1, 0, item_timestamp)
        self.table_widget.setItem(self.table_widget.rowCount() - 1, 1, item)

    def clean(self):
        self.table_widget.setColumnCount(2)
        self.table_widget.setRowCount(0)
        self.table_widget.resizeColumnToContents(1)
        self.table_widget.clear()
        header = self.table_widget.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        self.index_coloured_cell = None

    def highlight_cell(self, index):
        if index == self.index_coloured_cell:
            return

        if self.index_coloured_cell is not None:
            self.table_widget.item(self.index_coloured_cell, 0).setBackground(
                QBrush()
            )
            self.table_widget.item(self.index_coloured_cell, 1).setBackground(
                QBrush()
            )

        if index is not None:
            color = (
                QBrush(QColor("#51481f"))
                if is_dark(QtWidgets.QApplication.palette())
                else self.background_color
            )
            self.table_widget.item(index, 0).setBackground(color)
            self.table_widget.item(index, 1).setBackground(color)

        self.index_coloured_cell = index

    def _set_foreground(self, item):
        color = item.data(Qt.UserRole)
        if color and QColor(color) != QColor("black"):
            dark = is_dark(QtWidgets.QApplication.palette())
            background = QColor("#51481f") if dark else self.background_color.color()
            item.setForeground(QBrush(readable_color(color, dark, background)))
        else:
            item.setForeground(QBrush())

    def update_theme(self):
        for row in range(self.table_widget.rowCount()):
            for column in range(self.table_widget.columnCount()):
                item = self.table_widget.item(row, column)
                if item is not None:
                    self._set_foreground(item)
        index = self.index_coloured_cell
        self.index_coloured_cell = None
        if index is not None:
            self.highlight_cell(index)
