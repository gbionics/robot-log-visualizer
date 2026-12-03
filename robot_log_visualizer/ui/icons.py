# Copyright (C) 2022 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Icons of the application, drawn with the text color of the current theme."""

import pathlib

from qtpy import QtGui, QtWidgets

ICONS_DIR = pathlib.Path(__file__).parent / "misc"


def get_icon(icon_name):
    icon = QtGui.QIcon()
    pixmap = QtGui.QPixmap(str(ICONS_DIR / icon_name))
    if icon_name.endswith(".svg"):
        painter = QtGui.QPainter(pixmap)
        painter.setCompositionMode(QtGui.QPainter.CompositionMode_SourceIn)
        painter.fillRect(
            pixmap.rect(), QtWidgets.QApplication.palette().color(QtGui.QPalette.WindowText)
        )
        painter.end()
    icon.addPixmap(
        pixmap,
        QtGui.QIcon.Normal,
        QtGui.QIcon.Off,
    )
    return icon
