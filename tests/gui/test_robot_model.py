# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Colors of the robot model shown in the 3D view."""

import pytest


def test_parts_without_color_are_not_black(tmp_path):
    import idyntree.swig as idyn
    from robot_log_visualizer.robot_visualizer.meshcat_provider import (
        DEFAULT_ROBOT_COLOR, set_default_colors)

    urdf = tmp_path / "robot.urdf"
    # iDynTree turns the links without inertia into frames, without their visual shapes
    inertial = '<inertial><mass value="1"/><inertia ixx="1" ixy="0" ixz="0" iyy="1" iyz="0" izz="1"/></inertial>'
    box = '<geometry><box size="0.1 0.1 0.1"/></geometry>'
    urdf.write_text(
        '<robot name="robot">'
        f'<link name="colored">{inertial}<visual>{box}'
        '<material name="red"><color rgba="1 0 0 1"/></material></visual></link>'
        f'<link name="plain">{inertial}<visual>{box}</visual></link>'
        '<joint name="j" type="revolute"><parent link="colored"/><child link="plain"/>'
        '<axis xyz="0 0 1"/><limit lower="-1" upper="1" effort="1" velocity="1"/></joint>'
        "</robot>",
        encoding="utf-8",
    )
    loader = idyn.ModelLoader()
    assert loader.loadModelFromFile(str(urdf))
    model = loader.model()

    assert set_default_colors(model) == 1

    def color(link):
        material = model.visualSolidShapes().getLinkSolidShapes()[model.getLinkIndex(link)][0].getMaterial()
        return [material.color()[i] for i in range(4)]

    assert color("colored") == [1.0, 0.0, 0.0, 1.0]
    assert color("plain") == pytest.approx(list(DEFAULT_ROBOT_COLOR))
