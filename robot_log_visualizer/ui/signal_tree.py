# Copyright (C) 2022 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Trees of the signals and of the text logs of a log.

The signals are stored by the providers as nested dictionaries, where a signal is a dictionary with
"data" and "timestamps". In the tree, a signal has one child for each of its elements, and the
elements are the only items that can be selected.
"""

import numpy as np
from qtpy.QtCore import QObject, Qt, QTimer
from qtpy.QtWidgets import QLineEdit, QTreeWidgetItem, QVBoxLayout, QWidget

#: role storing the color of the signals shown in the 3D view
SIGNAL_COLOR_ROLE = Qt.UserRole + 1


def is_signal(node):
    return isinstance(node, dict) and "data" in node and "timestamps" in node


def element_names(signal):
    if "elements_names" in signal:
        return list(signal["elements_names"])
    shape = np.shape(signal["data"])
    return [f"Element {i}" for i in range(shape[1] if len(shape) > 1 else 1)]


def _child(parent, name):
    return next(
        (parent.child(i) for i in range(parent.childCount()) if parent.child(i).text(0) == name),
        None,
    )


def _add_group(parent, name, selectable=False):
    item = QTreeWidgetItem([name])
    if not selectable:
        item.setFlags(item.flags() & ~Qt.ItemIsSelectable)
    parent.addChild(item)
    return item


def populate_signal_tree(data, parent):
    """Add the signals of data to the tree, keeping the items that are already there.

    The new elements of a signal are appended, since the row of an element is its index.
    """
    if not isinstance(data, dict):
        return parent
    if is_signal(data):
        for name in element_names(data)[parent.childCount():]:
            parent.addChild(QTreeWidgetItem([name]))
        return parent
    for key, value in data.items():
        child = _child(parent, key) or _add_group(parent, key)
        populate_signal_tree(value, child)
    return parent


def populate_text_log_tree(data, parent):
    """Add the sources of the text logs to the tree, the sources are the selectable items."""
    if not isinstance(data, dict) or is_signal(data):
        return parent
    for key, value in data.items():
        populate_text_log_tree(value, _add_group(parent, key, selectable=is_signal(value)))
    return parent


def item_path(item):
    """Names of the item and of its parents, without the root of the tree."""
    path = []
    while item.parent() is not None:
        path.append(item.text(0))
        item = item.parent()
    return path[::-1]


def item_from_path(tree, path):
    item = tree.topLevelItem(0)
    for name in path:
        item = _child(item, name) or item
    return item


def selected_signals(tree):
    """Paths and legends of the selected elements.

    The last value of a path is the index of the element, the legend uses its name.
    """
    paths, legends = [], []
    for item in tree.selectedItems():
        parent = item.parent()
        names = [item.text(0)]
        node = parent
        while node is not None:
            names.append(node.text(0))
            node = node.parent()
        legend = names[::-1]
        paths.append(legend[:-1] + [str(parent.indexOfChild(item))])
        legends.append(legend)
    return paths, legends


def select_signals(tree, keys):
    """Select the elements with the keys "root/group/.../index" in the tree."""
    tree.clearSelection()
    for key in keys:
        path = key.split("/")
        signal = item_from_path(tree, path[1:-1])
        element = signal.child(int(path[-1]))
        if element is not None:
            element.setSelected(True)


def selected_text_log(tree):
    """Path of the selected source of text logs, None if no source is selected."""
    items = tree.selectedItems()
    if not items:
        return None
    path = []
    item = items[0]
    while item is not None:
        path.append(item.text(0))
        item = item.parent()
    return path[::-1]


def filter_tree(tree, query):
    """Show only the items whose path contains the query, and their parents and children."""
    query = query.strip().lower()

    def visit(item, path):
        path = f"{path}/{item.text(0)}" if path else item.text(0)
        matches = not query or query in path.lower()
        # the children of a matching group are shown as well
        children = [visit(item.child(i), path) for i in range(item.childCount())]
        visible = matches or any(children)
        item.setHidden(not visible)
        if query and not matches and any(children):
            item.setExpanded(True)
        return visible

    tree.setUpdatesEnabled(False)
    try:
        for i in range(tree.topLevelItemCount()):
            root = tree.topLevelItem(i)
            # the root (e.g. robot_logger_device) is not part of the searched path
            children = [visit(root.child(j), "") for j in range(root.childCount())]
            root.setHidden(bool(query) and not any(children))
            if query and any(children):
                root.setExpanded(True)
    finally:
        tree.setUpdatesEnabled(True)


class SignalSearch(QObject):
    """Search box shown above the tree of the signals."""

    def __init__(self, tree, parent=None):
        super().__init__(parent)
        self._tree = tree
        splitter = tree.parentWidget()
        index = splitter.indexOf(tree)
        container = QWidget()
        container.setSizePolicy(tree.sizePolicy())
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.line_edit = QLineEdit()
        self.line_edit.setObjectName("variableFilterLineEdit")
        self.line_edit.setPlaceholderText("Search signals")
        self.line_edit.setClearButtonEnabled(True)
        self.line_edit.setToolTip(
            "Show the signals whose name or path contains the text, e.g. chest_imu/a_x"
        )
        self.line_edit.setAccessibleName("Search signals")
        layout.addWidget(self.line_edit)
        layout.addWidget(tree)
        splitter.insertWidget(index, container)
        # typing in a large tree is smoother if the filter is applied once the user pauses
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self.apply)
        self.line_edit.textChanged.connect(lambda _: self._timer.start())
        self.line_edit.returnPressed.connect(self.apply)

    def apply(self):
        self._timer.stop()
        filter_tree(self._tree, self.line_edit.text())
