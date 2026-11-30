# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Style icon-only side tabs without displacing their icons."""

from qtpy.QtCore import QRectF, Qt
from qtpy.QtGui import QColor, QIcon, QPainter
from qtpy.QtWidgets import QProxyStyle, QStyle


class SideTabStyle(QProxyStyle):
    def drawControl(self, element, option, painter, widget=None):
        if element == QStyle.CE_TabBarTabShape:
            selected = bool(option.state & QStyle.State_Selected)
            hovered = bool(option.state & QStyle.State_MouseOver)
            if selected or hovered:
                palette = option.palette
                background = palette.base().color() if selected else palette.window().color()
                foreground = palette.windowText().color()
                border = QColor(
                    *(round(a * 0.82 + b * 0.18)
                      for a, b in zip(background.getRgb()[:3], foreground.getRgb()[:3]))
                )
                painter.save()
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setPen(border)
                painter.setBrush(background if selected else border)
                painter.drawRoundedRect(QRectF(option.rect).adjusted(2, 2, -2, -2), 5, 5)
                painter.restore()
            return
        if (
            element == QStyle.CE_TabBarTabLabel
            and not option.text
            and not option.icon.isNull()
        ):
            rect = QStyle.alignedRect(
                option.direction, Qt.AlignCenter, option.iconSize, option.rect
            )
            mode = QIcon.Normal if option.state & QStyle.State_Enabled else QIcon.Disabled
            state = QIcon.On if option.state & QStyle.State_Selected else QIcon.Off
            option.icon.paint(painter, rect, Qt.AlignCenter, mode, state)
            return
        super().drawControl(element, option, painter, widget)
