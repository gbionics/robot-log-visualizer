# Copyright (C) 2022 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Dialogs of the main window."""

import pathlib
from importlib import metadata

from qtpy import QtGui, QtWidgets
from qtpy.QtCore import Qt
from qtpy.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QLineEdit,
                            QVBoxLayout)

from robot_log_visualizer.ui.ui_loader import load_ui


class SetRobotModelDialog(QtWidgets.QDialog):
    def __init__(self, meshcat_provider, parent=None, dataset_loaded=False):
        # call QMainWindow constructor
        super().__init__(parent)
        self.ui = load_ui("set_robot_model.ui", self)

        model_path = meshcat_provider.model_path
        package_dir = meshcat_provider.custom_package_dir

        if model_path:
            self.ui.robotModelLineEdit.setText(model_path)

        if package_dir:
            self.ui.packageDirLineEdit.setText(package_dir)

        self.ui.robotModelLineEdit.setEnabled(not dataset_loaded)
        self.ui.packageDirLineEdit.setEnabled(not dataset_loaded)

        self.ui.robotModelToolButton.clicked.connect(self.open_urdf_file)
        self.ui.packageDirToolButton.clicked.connect(self.open_package_directory)

        # Force the arrowScaling_lineEdit to be a positive float
        self.ui.arrowScaling_lineEdit.setValidator(QtGui.QDoubleValidator(0, 100, 2))

        # connect the arrowScaling_checkBox to the handle_arrow_scaling method
        self.ui.arrowScaling_checkBox.toggled.connect(self.handle_arrow_scaling)

        self.clicked_button = None
        self.std_button = None
        self.ui.buttonBox.clicked.connect(self.buttonBox_on_click)

        if dataset_loaded:
            frames = meshcat_provider.robot_frames()
            self.ui.frameNameComboBox.addItems(frames)
            self.ui.frameNameComboBox.setCurrentText(meshcat_provider.base_frame)

    def open_urdf_file(self):
        file_name, _ = QFileDialog.getOpenFileName(
            self, "Open urdf file", ".", filter="*.urdf"
        )
        if file_name:
            self.ui.robotModelLineEdit.setText(file_name)

    def open_package_directory(self):
        dir_path = QFileDialog.getExistingDirectory(self, "Select package directory")
        if dir_path:
            self.ui.packageDirLineEdit.setText(dir_path)

    def get_urdf_path(self):
        return self.ui.robotModelLineEdit.text()

    def get_package_directory(self):
        return self.ui.packageDirLineEdit.text()

    def buttonBox_on_click(self, button):
        self.clicked_button = button

        self.std_button = self.ui.buttonBox.standardButton(button)

    def get_clicked_standard_button(self):
        return self.std_button

    def handle_arrow_scaling(self):
        # if arrowScaling_checkBox is checked the lineEdit must be disabled else it must be enabled
        if self.ui.arrowScaling_checkBox.isChecked():
            self.ui.arrowScaling_lineEdit.setText("")
            self.ui.arrowScaling_lineEdit.setEnabled(False)
        else:
            self.ui.arrowScaling_lineEdit.setText("")
            self.ui.arrowScaling_lineEdit.setEnabled(True)


class AboutDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.ui = load_ui("about.ui", self)
        icon = QtGui.QPixmap(str(pathlib.Path(__file__).parent / "misc" / "icon.png"))
        self.ui.aboutIcon.setPixmap(
            icon.scaled(72, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )
        try:
            version = metadata.version("robot-log-visualizer")
        except metadata.PackageNotFoundError:
            version = "unknown"
        self.ui.aboutVersion.setText(f"Version {version}")
        # created before the window stylesheet that disables dialog button icons
        self.ui.buttonBox.button(QDialogButtonBox.Close).setIcon(QtGui.QIcon())
        self.setFixedWidth(480)


def build_plot_title_box_dialog():
    dlg = QDialog()
    dlg.setWindowTitle("Plot title")
    la = QVBoxLayout(dlg)
    line_edit = QLineEdit()
    la.addWidget(line_edit)
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.clicked.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    la.addWidget(bb)
    dlg.setLayout(la)
    return dlg, line_edit
