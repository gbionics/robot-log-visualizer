# 🤖 robot-log-visualizer

`robot-log-visualizer` implements a python visualizer to display the data logged with
[`YarpRobotLoggerDevice`](https://github.com/gbionics/bipedal-locomotion-framework/tree/master/devices/YarpRobotLoggerDevice) application.

<!-- the video is uploaded to GitHub and linked here, it is not stored in the repository -->

<sub>The log in the video is synthetic. Robot model: Gene from
[gb-robot-models](https://github.com/gbionics/gb-robot-models), licensed under CC BY-NC 4.0.</sub>

## 📝 Install

Please follow one of the following methods to use the software

### <img src="https://github.com/gbionics/robot-log-visualizer/assets/16744101/8de4bc21-26be-4ec5-a262-6179b53ef082" width="22" height="22"/> Install with `conda` (recommended)

Assuming that you have [`conda`](https://docs.conda.io/en/latest/) installed, you can create a new environment and install the `robot-log-visualizer` with the following commands:
```console
conda create -n visualizer-env
conda activate visualizer-env
```
 and you can install the `robot-log-visualizer` with the following command
```console
conda install -c robotology robot-log-visualizer
```

### 🧚 Install with pixi

You can also run the application using `pixi`:

```console
pixi run robot-log-visualizer
```

See the pixi homepage: [pixi](https://pixi.run).

### 🐍 Install from `pip` with apt python

Install `python3`, if not installed (in **Ubuntu 20.04**):

```console
sudo apt install python3.8 python3-virtualenv swig
```

Create a [virtual environment](https://docs.python.org/3/library/venv.html#venv-def) and activate it. For example:
```console
python3 -m venv visualizer-env
. visualizer-env/bin/activate
```

Inside the virtual environment, install the application from `pip`:

```console
pip install robot-log-visualizer
```

### 👷 Install the latest version (not recommended)
If you want to use the latest feature of the `robot-log-visualizer` you can install it with the
following command
```console
python -m pip install git+https://github.com/gbionics/robot-log-visualizer.git
```

### Using PyQt5

Since `robot-log-visualizer>=0.15.0`, the default Qt binding is [PySide6](https://wiki.qt.io/Qt_for_Python), and the package metadata declares PySide6 dependencies.

To use PyQt5 instead, install the application as usual, then manually install the additional dependencies:

* On PyPI: `python -m pip install PyQt5 PyQtWebEngine`
* On conda-forge: `conda install -c conda-forge "pyqt>=5.15,<6" "pyqtwebengine>=5.15,<6"`

Set the `QT_API` environment variable to `pyqt5`, then run the application:

```bash
export QT_API=pyqt5
robot-log-visualizer
```

## 🏃 Usage

Once you have installed the `robot-log-visualizer` you can run it from the terminal, optionally
passing the log to open:

```console
robot-log-visualizer my_log.mat
```

Large logs are read in the background: the progress is shown in a dialog, and the opening can be
cancelled.

Type in the search box above the variables to show only the signals whose name or path contains the
text, e.g. `chest_imu` or `chest_imu/a_x`.

All the plots show the same time range: zooming or panning the time axis of a plot does the same
on the other plots.

To show the robot moving in the 3D view, right click on a signal with three elements (e.g. the
position of the base estimated by the robot) and select **Use as base position**: the camera follows
the base of the robot, keeping the point of view chosen with the mouse.

The panel below the plots has two tabs:

- **Text logs** shows the messages logged by the robot. Select a source on the left, then search
  the messages, show or hide each level, and copy the selected messages (`Ctrl+C` or right click).
  The message at the current time is highlighted and, with **Follow playback**, kept visible. Double
  click a message to move the log to its time.
- **Application log** shows the messages of the visualizer, e.g. the opened files and the errors.
  The debug messages are hidden by default.

You can navigate the dataset with the slider, or with the keyboard (see the **Playback** menu):

| Shortcut | Action |
|:---|:---|
| `Space` | Play / pause |
| `Ctrl+F` / `Ctrl+B` | Next / previous sample |
| `Shift+Right` / `Shift+Left` | Forward / back 1 s |
| `Ctrl+Shift+Right` / `Ctrl+Shift+Left` | Forward / back 10 s |
| `Ctrl+Home` / `Ctrl+End` | Go to the start / end of the log |

### Appearance

Use **Edit → Theme** to choose System, Light, or Dark. The selection is saved
between runs. System follows Qt's color-scheme preference; on Linux it also uses
the desktop appearance portal when Qt does not report a preference. If neither
reports one, the brightness of the initial Qt palette selects the light or dark
theme. The embedded Meshcat view and video content have their own backgrounds.

> [!IMPORTANT]
> `robot-log-visualizer` only supports reading `.mat` file [version 7.3 or newer](https://www.mathworks.com/help/matlab/import_export/mat-file-versions.html).

### 📄 Supported log formats
`robot-log-visualizer` reads the logs created by the [`YarpRobotLoggerDevice`](https://github.com/gbionics/bipedal-locomotion-framework/tree/master/devices/YarpRobotLoggerDevice) of `bipedal-locomotion-framework`, or by any other software writing the same format. The format is specified in the [log format specification](https://github.com/gbionics/bipedal-locomotion-framework/blob/master/devices/YarpRobotLoggerDevice/docs/log-format/README.md), and it is versioned independently of the software that created the log: the version is stored in the `version` variable of the `.mat` file, and it is printed in the log of the visualizer when the file is opened.

| Format | Created by | Robot model |
|:---:|:---|:---|
| [`v0.1.0`](https://github.com/gbionics/bipedal-locomotion-framework/blob/master/devices/YarpRobotLoggerDevice/docs/log-format/v0.1.0.md) | `bipedal-locomotion-framework` `v0.29.0` or newer | Loaded automatically from the URI stored in the log. |
| [`v0.0.1`](https://github.com/gbionics/bipedal-locomotion-framework/blob/master/devices/YarpRobotLoggerDevice/docs/log-format/v0.0.1.md) (no `version` variable) | `bipedal-locomotion-framework` up to `v0.28.0` | Not loaded automatically, it can be set manually. |

### 🤖 Robot model
Starting from the format `v0.1.0`, the log stores the robot model as a URI (e.g., `package://ergoCub/robots/ergoCubSN001/model.urdf`) that is resolved with [`resolve-robotics-uri-py`](https://github.com/gbionics/resolve-robotics-uri-py). The packages are searched in the folders listed in the environment variables supported by `resolve-robotics-uri-py`, e.g., `GAZEBO_MODEL_PATH`, `GZ_SIM_RESOURCE_PATH`, `ROS_PACKAGE_PATH` and `AMENT_PREFIX_PATH`. Please remember to add the folder containing your model to one of these environment variables, e.g.
```console
export GAZEBO_MODEL_PATH=${GAZEBO_MODEL_PATH}:~/my-models
```

The model and the folder of its package can also be set manually from the GUI before opening the file. This is the only way to visualize the robot of a log in the format `v0.0.1`.

### 🎥 Videos and depth images
When a `.mat` file is opened, the videos saved by the logger in the same folder (`<file name>_*.mp4` and `<file name>_*.mkv`) are opened in a tab next to the robot.

- **Synchronization.** For the logs in the format `v0.1.0`, the time of each image is stored in the channel `camera::<camera>::<rgb|depth>`, and the videos are synchronized with the time of the other signals, even if some images have been dropped or the video starts after the beginning of the log. Otherwise, the video is assumed to span the entire log.
- **Depth videos.** The 16 bit depth videos (`<file name>_<camera>_depth.mkv`) are displayed with the `turbo` colormap in the range `0.2 m` to `5.0 m` (the depth is assumed in millimeters, i.e., the default `rgbd_cameras_depth_scale` of the logger). The pixels without depth are black, and a colorbar is shown below the image.
- **Images streamed as signals.** An image streamed as a numerical vector by an exogenous application (e.g., the scaled depth image seen by a policy, streamed with a `VectorsCollectionServer`) can be displayed as an image: right click on the signal in the variables tree and select `Render as image`. The option is available if the name of the signal contains `image` or `img`, and either its elements are named `r<row>_c<col>` (the size of the image is obtained from the names), or the number of elements is a perfect square (a square image stored row by row is assumed). The values are displayed with the same colormap of the depth videos, in the range `0` to `1` enlarged to include the minimum and maximum values of the signal, and `0` is displayed in black. This works both with `.mat` files and in real-time mode.

See the [visualization section of the format specification](https://github.com/gbionics/bipedal-locomotion-framework/blob/master/devices/YarpRobotLoggerDevice/docs/log-format/v0.1.0.md#visualization-with-robot-log-visualizer) for the details.

## 🛠️ Development

The application is organized in layers, the lower ones do not depend on the GUI:

| Package | Content |
|:---|:---|
| `robot_log_visualizer/signal_provider` | Data layer: reading the `.mat` logs (`matfile_signal_provider.py`) and the real-time stream (`realtime_signal_provider.py`), with the common `SignalProvider` thread that moves the current time; background loading of the logs (`log_loader.py`) and the videos saved next to them (`log_videos.py`). |
| `robot_log_visualizer/robot_visualizer` | 3D view of the robot with Meshcat (`meshcat_provider.py`). |
| `robot_log_visualizer/plotter` | Plot of the signals with pyqtgraph, and the time range shared by the plots. |
| `robot_log_visualizer/ui` | Widgets. `main_window.py` creates them and connects them to the providers; each part of the window has its own module, e.g. `signal_tree.py` (tree and search of the signals), `signal_menu.py` (context menu of the signals), `log_view.py` (text and application logs), `video_item.py` and `video_grid.py` (videos), `theme.py` (light and dark themes), `dialogs.py`. The layouts are the Qt Designer files in `ui/misc`, with the icons. |

Run the tests with `pixi run test` (PySide6) and `pixi run -e pyqt5 test` (PyQt5). The GUI tests
in `tests/gui` run without a display, in a child process that isolates native Qt crashes; to run
some of them directly, e.g. while developing, set `ROBOT_LOG_VISUALIZER_GUI_TESTS=1`:

```console
ROBOT_LOG_VISUALIZER_GUI_TESTS=1 pixi run python -m pytest tests/gui/test_logs.py
```

##  🐛 Bug reports and support
All types of [issues](https://github.com/gbionics/robot-log-visualizer/issues/new) are welcome.

## 📝 License
Materials in this repository are distributed under the following license:

> The software and bundled icons are licensed under the BSD 3-Clause License.
> Copyright holders include Istituto Italiano di Tecnologia (IIT) and Generative Bionics S.R.L.
> See [LICENSE](https://github.com/gbionics/robot-log-visualizer/blob/main/LICENSE) for details.

## 🧑‍💻 Maintainer

`robot-log-visualizer` is maintained by [Generative Bionics](https://gbionics.ai/).

* Giulio Romualdi ([@GiulioRomualdi](https://github.com/GiulioRomualdi))
