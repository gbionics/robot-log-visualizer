# Copyright (C) 2022 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# This software may be modified and distributed under the terms of the
# Released under the terms of the BSD 3-Clause License

import time

import idyntree.swig as idyn
import numpy as np
import resolve_robotics_uri_py
from idyntree.visualize import MeshcatVisualizer
from qtpy.QtCore import QMutex, QMutexLocker, QThread

from robot_log_visualizer.utils.utils import PeriodicThreadState

# color of the parts of the robot without a color in the model, iDynTree would show them in black
DEFAULT_ROBOT_COLOR = (0.74, 0.76, 0.8, 1.0)


def set_default_colors(model, color=DEFAULT_ROBOT_COLOR):
    """Give a color to the visual shapes of the model that do not have one, return their number."""
    colored = 0
    for link_shapes in model.visualSolidShapes().getLinkSolidShapes():
        for shape in link_shapes:
            material = shape.getMaterial()
            if not material.hasColor():
                material.setColor(idyn.Vector4(list(color)))
                shape.setMaterial(material)
                colored += 1
    return colored


class MeshcatProvider(QThread):
    def __init__(self, period):
        QThread.__init__(self)

        self._state = PeriodicThreadState.pause
        self.state_lock = QMutex()

        self._period = period
        self._meshcat_visualizer = MeshcatVisualizer()
        self.meshcat_visualizer_mutex = QMutex()

        self._is_model_loaded = False
        self._signal_provider = None

        self.model_path = ""
        self.custom_package_dir = ""
        self.base_frame = ""
        self._registered_3d_points = set()
        self._registered_3d_trajectories = dict()
        self._register_3d_arrow = set()

        self.frame_T_base = np.eye(4)

    @property
    def state(self):
        with QMutexLocker(self.state_lock):
            return self._state

    @state.setter
    def state(self, new_state: PeriodicThreadState):
        with QMutexLocker(self.state_lock):
            self._state = new_state

    def register_3d_point(self, point_path, color):
        radius = 0.02
        with QMutexLocker(self.meshcat_visualizer_mutex):
            self._registered_3d_points.add(point_path)
            self._meshcat_visualizer.load_sphere(
                radius=radius, color=color, shape_name=point_path
            )

    def register_3d_arrow(self, arrow_path, color):
        radius = 0.02
        with QMutexLocker(self.meshcat_visualizer_mutex):
            self._register_3d_arrow.add(arrow_path)
            self._meshcat_visualizer.load_arrow(
                radius=radius, color=color, shape_name=arrow_path
            )

    def register_3d_trajectory(self, trajectory_path, color):
        with QMutexLocker(self.meshcat_visualizer_mutex):
            self._registered_3d_trajectories[trajectory_path] = (False, color)

    def unregister_3d_point(self, point_path):
        with QMutexLocker(self.meshcat_visualizer_mutex):
            self._registered_3d_points.remove(point_path)
            self._meshcat_visualizer.delete(shape_name=point_path)

    def unregister_3d_trajectory(self, trajectory_path):
        with QMutexLocker(self.meshcat_visualizer_mutex):
            self._registered_3d_trajectories.pop(trajectory_path, None)
            self._meshcat_visualizer.delete(shape_name=trajectory_path)

    def unregister_3d_arrow(self, arrow_path):
        with QMutexLocker(self.meshcat_visualizer_mutex):
            self._register_3d_arrow.remove(arrow_path)
            self._meshcat_visualizer.delete(shape_name=arrow_path)

    def set_background(self, top_color, bottom_color):
        """Colors (RGB in [0, 1]) of the gradient in the background of the 3D view."""
        with QMutexLocker(self.meshcat_visualizer_mutex):
            background = self._meshcat_visualizer.viewer["/Background"]
            background.set_property("top_color", [float(c) for c in top_color])
            background.set_property("bottom_color", [float(c) for c in bottom_color])

    def set_signal_provider(self, signal_provider):
        self._signal_provider = signal_provider

    def load_model(self, considered_joints, model_name, base_frame=None):
        # Find the index of the model joints in the considered joints
        # This function is required if some of the considered joints are not in the model
        # For instance in underactuated robots
        def find_model_joints(model_name, considered_joints):
            ml = idyn.ModelLoader()
            ml.loadModelFromFile(model_name)
            model_joints_index = []
            model = ml.model()
            number_of_joints = model.getNrOfJoints()
            for i in range(number_of_joints):
                joint_name = model.getJointName(i)
                if joint_name in considered_joints:
                    # find the index of the joint in the considered joints
                    index = considered_joints.index(joint_name)
                    model_joints_index.append(index)

            return model_joints_index

        # Load the model
        model_loader = idyn.ModelLoader()

        self.model_joints_index = []
        # the model is either set by the user or stored in the log as a resolve-robotics-uri
        uri = self.model_path if self.custom_package_dir else model_name
        package_dirs = [self.custom_package_dir] if self.custom_package_dir else []
        try:
            self.model_path = str(
                resolve_robotics_uri_py.resolve_robotics_uri(uri, package_dirs=package_dirs)
            )
        except FileNotFoundError as e:
            print(f"MeshcatProvider: Unable to resolve the model {uri}. {e}")
            if not self.custom_package_dir:
                self.model_path = ""
            return False

        self.model_joints_index = find_model_joints(self.model_path, considered_joints)
        considered_model_joints = [considered_joints[i] for i in self.model_joints_index]
        model_loader.loadReducedModelFromFile(
            self.model_path, considered_model_joints, "urdf", package_dirs
        )

        if not model_loader.isValid():
            return False

        self.meshcat_visualizer_mutex.lock()

        # if the model is already loaded we remove it
        if self._is_model_loaded:
            self._meshcat_visualizer.delete(shape_name="robot")
            self._is_model_loaded = False

        model = model_loader.model()
        if base_frame is None:
            self.frame_T_base = np.eye(4)
            self.base_frame = model.getFrameName(model.getDefaultBaseLink())
            link_frame = None
        else:
            base_frame_index = model.getFrameIndex(base_frame)
            if base_frame_index == -1:  # idyn.FRAME_INVALID_INDEX
                raise ValueError(
                    "MeshcatProvider: Unable to find the base frame "
                    + base_frame
                    + " in the model."
                )

            frame_T_base = model.getFrameTransform(base_frame_index)
            frame_T_base = frame_T_base.inverse().asHomogeneousTransform()
            self.frame_T_base = frame_T_base.toNumPy()

            link_frame = model.getLinkName(model.getFrameLink(base_frame_index))

            self.base_frame = base_frame

        set_default_colors(model)
        self._meshcat_visualizer.load_model(
            model, model_name="robot", color=0.8, base_link=link_frame
        )

        self._is_model_loaded = True

        self.meshcat_visualizer_mutex.unlock()

        return True

    def robot_frames(self):
        frames = []
        if not self._is_model_loaded:
            return frames

        model = self._meshcat_visualizer.model["robot"]
        frames_number = model.getNrOfFrames()

        for i in range(frames_number):
            frame = model.getFrameName(i)
            frames.append(frame)

        return frames

    def run(self):
        identity = np.eye(3)
        last_index = -1

        while True:
            start = time.time()

            if self.state == PeriodicThreadState.running and self._is_model_loaded:
                index = self._signal_provider.index
                if len(self._signal_provider) == 0:
                    time.sleep(self._period)
                    continue
                # Skip if data hasn't advanced (avoids redundant websocket sends)
                if index == last_index:
                    sleep_time = self._period - (time.time() - start)
                    if sleep_time > 0:
                        time.sleep(sleep_time)
                    continue
                last_index = index
                robot_state = self._signal_provider.get_robot_state_at_index(index)
                self.meshcat_visualizer_mutex.lock()
                # These are the robot measured joint positions in radians
                # we need to compute the base transform as
                # I_T_B = I_T_F * frame_T_Base
                # I_R_B = I_R_F * frame_R_Base
                # I_p_B = I_p_F + I_R_F * frame_p_Base
                self._meshcat_visualizer.set_multibody_system_state(
                    base_position=robot_state["base_orientation"]
                    @ self.frame_T_base[:3, 3]
                    + robot_state["base_position"],
                    base_rotation=robot_state["base_orientation"]
                    @ self.frame_T_base[:3, :3],
                    joint_value=robot_state["joints_position"][self.model_joints_index],
                    model_name="robot",
                )

                for points_path, points in self._signal_provider.get_3d_point_at_index(
                    index
                ).items():
                    if points_path not in self._registered_3d_points:
                        continue

                    self._meshcat_visualizer.set_primitive_geometry_transform(
                        position=points, rotation=identity, shape_name=points_path
                    )

                for (
                    trajectory_path,
                    trajectory,
                ) in self._signal_provider.get_3d_trajectory_at_index(index).items():
                    if trajectory_path not in self._registered_3d_trajectories.keys():
                        continue

                    if self._registered_3d_trajectories[trajectory_path][0]:
                        self._meshcat_visualizer.delete(shape_name=trajectory_path)
                    else:
                        self._registered_3d_trajectories[trajectory_path] = (
                            True,
                            self._registered_3d_trajectories[trajectory_path][1],
                        )

                    self._meshcat_visualizer.load_line(
                        vertices=trajectory.T,
                        linewidth=5.0,
                        shape_name=trajectory_path,
                        color=self._registered_3d_trajectories[trajectory_path][1],
                    )

                for (
                    arrow_path,
                    arrow,
                ) in self._signal_provider.get_3d_arrow_at_index(index).items():
                    if arrow_path not in self._register_3d_arrow:
                        continue

                    self._meshcat_visualizer.set_arrow_transform(
                        origin=arrow[0:3],
                        vector=arrow[3:6] / self._signal_provider.max_arrow,
                        shape_name=arrow_path,
                    )

                self.meshcat_visualizer_mutex.unlock()

            sleep_time = self._period - (time.time() - start)
            if sleep_time > 0:
                time.sleep(sleep_time)

            if self.state == PeriodicThreadState.closed:
                return
