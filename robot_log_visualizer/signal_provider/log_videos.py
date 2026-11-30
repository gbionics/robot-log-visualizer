# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Videos saved by the YarpRobotLoggerDevice next to a log."""

import pathlib
import re

import numpy as np

VIDEO_EXTENSIONS = ("mp4", "mkv")


def find_log_videos(log_file):
    """(label, path) of the videos <log name>_<label>.mp4|mkv in the folder of the log.

    The label is <camera>_<rgb|depth>, e.g. realsense_depth.
    """
    log_file = pathlib.Path(log_file).absolute()
    pattern = re.compile(
        re.escape(log_file.stem) + r"_([a-zA-Z0-9_]*)\.(" + "|".join(VIDEO_EXTENSIONS) + ")"
    )
    videos = []
    for path in sorted(log_file.parent.iterdir()):
        match = pattern.fullmatch(path.name)
        if match:
            videos.append((match.group(1), str(path)))
    return videos


def video_start_time(data, label):
    """Time of the first frame of the video with the label, None if not logged.

    The frame indices of the video <camera>_<type> are stored in the channel
    camera::<camera>::<type> of data (the signals of the log, starting from the root). The
    index restarts from zero in each video.
    """
    camera, _, image_type = label.rpartition("_")
    try:
        channel = data["camera"][camera][image_type]
        indices = np.atleast_1d(np.asarray(channel["data"])).reshape(-1)
        timestamps = np.atleast_1d(np.asarray(channel["timestamps"])).reshape(-1)
    except (KeyError, TypeError):
        return None

    first = np.flatnonzero(indices == 0)
    if first.size == 0 or first[0] >= timestamps.size:
        return None
    return float(timestamps[first[0]])
