# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Fixtures of the GUI tests, which run in a separate process started by tests/test_visualizer.py.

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
        base = root.create_group("floating_base").create_group("position")
        # the base moves forward of 0.1 m/s
        base.create_dataset("data", data=np.column_stack((
            0.1 * (timestamps - timestamps[0]), np.zeros_like(timestamps), np.full_like(timestamps, 0.9),
        ))[:, None, :])
        base.create_dataset("timestamps", data=timestamps[:, None])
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
