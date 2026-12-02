# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Detect a body in the crop and classify the observation in room coordinates."""

from dataclasses import dataclass
from io import BytesIO
from math import dist, isfinite

import mediapipe as mp
import numpy as np
from PIL import Image

from crops import background_box, crop_frame, map_points
from room import Room
import sw_msgs as sw


SHOULDERS = (11, 12)
HIPS = (23, 24)
LEGS = ((23, 25, 27), (24, 26, 28))
WRISTS = (15, 16)
MIN_VISIBILITY = 0.5
MIN_CONFIDENCE = 60


@dataclass(frozen=True)
class Observation:
    posture: int = sw.UNKNOWN
    fall: bool = False
    object_use: int = sw.NO_OBJECT
    confidence: int = 0
    points: tuple = (None,) * sw.POINT_COUNT


def pack_report(seq, stamp, result):
    if (result.posture not in (sw.UNKNOWN, sw.STANDING, sw.SITTING, sw.LYING)
            or result.fall not in (False, True)
            or result.object_use not in (sw.NO_OBJECT, sw.CUP, sw.PHONE, sw.BOOK)
            or not 0 <= result.confidence <= 100 or len(result.points) != sw.POINT_COUNT):
        raise ValueError("invalid pose report")
    coordinates = []
    for point in result.points:
        if point is None:
            coordinates.extend((sw.MISSING_POINT, sw.MISSING_POINT))
        else:
            x, y = point
            if not (0 <= x <= 1 and 0 <= y <= 1):
                raise ValueError("invalid pose point")
            coordinates.extend((round(x * 1000), round(y * 1000)))
    return sw.REPORT_RECORD.pack(sw.REPORT_RECORD.size, sw.REPORT, sw.VERSION, seq, stamp,
                                 result.posture, result.fall, result.object_use,
                                 result.confidence, *coordinates)


def read_rgb(jpeg, size):
    try:
        with Image.open(BytesIO(jpeg), formats=["JPEG"]) as image:
            if image.size == size:
                return np.asarray(image.convert("RGB"))
    except (OSError, ValueError, Image.DecompressionBombError):
        pass
    return None


def visible_points(landmarks, box, size):
    positions = map_points([(point.x, point.y) for point in landmarks], box, *size)
    return tuple(tuple(xy) if point.visibility >= MIN_VISIBILITY
                 and all(0 <= value <= 1 for value in xy) else None
                 for point, xy in zip(landmarks, positions))


def direction(vector):
    length = np.linalg.norm(vector)
    return vector / length if isfinite(length) and length > 1e-4 else None


def classify_pose(points, landmarks, world, up):
    if any(points[i] is None for i in SHOULDERS + HIPS):
        return sw.UNKNOWN, 0, None
    confidence = min(100, round(100 * min(landmarks[i].visibility for i in SHOULDERS + HIPS)))
    if confidence < MIN_CONFIDENCE:
        return sw.UNKNOWN, 0, None

    xyz = np.array([(point.x, point.y, point.z) for point in world])
    if not np.isfinite(xyz[list(SHOULDERS + HIPS)]).all():
        return sw.UNKNOWN, 0, None
    torso = direction(xyz[list(SHOULDERS)].mean(axis=0) - xyz[list(HIPS)].mean(axis=0))
    if torso is None:
        return sw.UNKNOWN, 0, None
    upness = np.dot(torso, up)
    hip_center = np.mean([points[i] for i in HIPS], axis=0)
    shoulders = np.mean([points[i] for i in SHOULDERS], axis=0)
    center = tuple((hip_center + shoulders) * 0.5)
    if upness < 0.45:
        return sw.LYING, confidence, center
    if upness < 0.62:
        return sw.UNKNOWN, 0, None

    votes = set()
    for hip, knee, ankle in LEGS:
        if points[knee] is None or not np.isfinite(xyz[knee]).all():
            continue
        thigh = direction(xyz[hip] - xyz[knee])
        if thigh is None:
            continue
        slope = np.dot(thigh, up)
        if slope >= 0.70:
            votes.add(sw.STANDING)
        if slope <= 0.53 and points[ankle] is not None:
            calf = direction(xyz[knee] - xyz[ankle])
            if calf is not None and np.dot(calf, up) >= 0.45 and np.dot(calf, thigh) <= 0.80:
                votes.add(sw.SITTING)
    if len(votes) == 1:
        posture = votes.pop()
        return posture, confidence, tuple(hip_center) if posture == sw.SITTING else center
    return sw.UNKNOWN, 0, None


class FloorFall:
    """Emit once after a recent upright pose comes to rest on the floor."""

    def __init__(self):
        self.upright = None
        self.settled = None
        self.last_stamp = None

    def update(self, posture, zone, point, stamp):
        if self.last_stamp is not None and stamp - self.last_stamp > 250:
            self.settled = None
        self.last_stamp = stamp
        if posture in (sw.STANDING, sw.SITTING):
            self.upright = stamp, point
        if posture != sw.LYING or zone != "FLOOR":
            self.settled = None
            if posture == sw.LYING and zone in ("BED", "SOFA", "CHAIR"):
                self.upright = None
            return False
        if self.upright is None:
            return False
        before, origin = self.upright
        if stamp - before > 3500:
            self.upright = self.settled = None
            return False
        if dist(origin, point) < 0.035:
            self.settled = None
            return False
        if self.settled is None or dist(self.settled[1], point) > 0.035:
            self.settled = stamp, point
            return False
        if stamp - self.settled[0] < 300:
            return False
        self.upright = self.settled = None
        return True


class PoseVision:
    def __init__(self, config):
        self.room = Room(config)
        self.falls = FloorFall()

    def __enter__(self):
        self.pose = mp.solutions.pose.Pose(model_complexity=1)
        return self

    def __exit__(self, *exc):
        self.pose.close()

    def unknown(self, stamp, points=None):
        self.falls.update(sw.UNKNOWN, None, None, stamp)
        return Observation() if points is None else Observation(points=points)

    def observe(self, jpeg, size, stamp):
        frame = read_rgb(jpeg, size) if size == self.room.size else None
        if frame is None:
            return self.unknown(stamp)
        box = background_box(frame, self.room.background)
        if box is None or box[2] > max(size) * 0.75:
            return self.unknown(stamp)
        result = self.pose.process(crop_frame(frame, box))
        if result.pose_landmarks is None or result.pose_world_landmarks is None:
            return self.unknown(stamp)
        landmarks = result.pose_landmarks.landmark
        world = result.pose_world_landmarks.landmark
        if len(landmarks) != sw.POINT_COUNT or len(world) != sw.POINT_COUNT:
            return self.unknown(stamp)
        points = visible_points(landmarks, box, size)
        posture, confidence, center = classify_pose(points, landmarks, world, self.room.up)
        if posture == sw.UNKNOWN:
            return self.unknown(stamp, points)
        zone = self.room.zone(center)
        fall = self.falls.update(posture, zone, center, stamp)
        wrists = [points[i] for i in WRISTS if points[i] is not None]
        obj = self.room.object_in_use(frame, wrists)
        return Observation(posture, fall, obj, confidence, points)
