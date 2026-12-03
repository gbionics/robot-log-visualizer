# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Videos and images rendered from signals."""

import numpy as np
import pytest


def test_log_videos(tmp_path):
    from robot_log_visualizer.signal_provider.log_videos import find_log_videos, video_start_time

    log = tmp_path / "log.v2+run.mat"
    for name in ("log.v2+run_cam_rgb.mp4", "log.v2+run_cam_depth.mkv", "logXv2+run_cam_rgb.mp4",
                 "other_log.v2+run_cam_rgb.mp4", "log.v2+run_cam_rgb.avi"):
        (tmp_path / name).touch()
    assert [label for label, _ in find_log_videos(log)] == ["cam_depth", "cam_rgb"]

    data = {"camera": {"cam": {"rgb": {"data": np.array([5, 6, 0, 1]),
                                         "timestamps": np.array([1.0, 2.0, 3.0, 4.0])}}}}
    assert video_start_time(data, "cam_rgb") == 3.0
    assert video_start_time(data, "cam_depth") is None


@pytest.mark.parametrize("depth", [False, True], ids=["rgb", "depth"])
def test_video_frames(application, wait_until, tmp_path, depth):
    """Check decoding, QImage buffers, frame painting, and the depth colorbar."""
    import av
    from robot_log_visualizer.ui.video_item import VideoItem

    video_path = tmp_path / "video.mkv"
    if depth:
        pixels = np.full((16, 16), 1000, dtype=np.uint16)
        pixels[0, 0] = 0
        pixel_format = "gray16le"
    else:
        pixels = np.zeros((16, 16, 3), dtype=np.uint8)
        pixels[:, :, 0] = 255
        pixel_format = "rgb24"
    with av.open(str(video_path), "w") as container:
        stream = container.add_stream("ffv1", rate=10)
        stream.width = stream.height = 16
        stream.pix_fmt = "gray16le" if depth else "bgr0"
        for _ in range(2):
            frame = av.VideoFrame.from_ndarray(pixels, format=pixel_format)
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)

    item = VideoItem(str(video_path))
    try:
        assert item.media_loaded
        item.show()
        received = []
        item._decoder.frame_ready.connect(received.append)
        item.set_time(0)
        wait_until(lambda: bool(received), "Video decoder did not deliver a QImage")
        image = received[-1]
        assert (image.width(), image.height()) == (16, 16)
        if depth:
            assert image.pixelColor(0, 0).getRgb()[:3] == (0, 0, 0)
            assert image.pixelColor(1, 1).getRgb()[:3] != (0, 0, 0)
            assert item.depth_lut is not None
        else:
            assert image.pixelColor(0, 0).getRgb()[:3] == (255, 0, 0)
        assert not item.grab().isNull()
    finally:
        decoder = item._decoder
        item.release()
        item.close()
        assert not decoder.isRunning()


def test_signal_image(application):
    from qtpy.QtWidgets import QWidget
    from robot_log_visualizer.signal_provider.matfile_signal_provider import MatfileSignalProvider
    from robot_log_visualizer.ui.image_item import ImageItem, ImageLayout

    provider = MatfileSignalProvider(0.03, "test")
    item = ImageItem(provider, [], ImageLayout(2, 2))
    try:
        image = item._to_qimage(np.array([0.0, 0.25, 0.5, 1.0]))
        assert (image.width(), image.height()) == (2, 2)
        assert image.pixelColor(0, 0).getRgb()[:3] == (0, 0, 0)
        assert image.pixelColor(1, 1).getRgb()[:3] != (0, 0, 0)
        item.show()
        item._views[0].set_image(image)
        assert not item.grab().isNull()
        assert isinstance(item.colorbar(), QWidget)
    finally:
        item.release()
        item.close()
