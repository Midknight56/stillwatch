# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Detect a body in the crop and classify the observation in room coordinates."""

from dataclasses import dataclass
from io import BytesIO
from math import dist, isfinite

import mediapipe as mp
import numpy as np
from PIL import Image

from crops import background_box, crop_frame, foreground_crop, map_points
from room import Room
import sw_msgs as sw


SHOULDERS = (11, 12)
HIPS = (23, 24)
LEGS = ((23, 25, 27), (24, 26, 28))
WRISTS = (15, 16)
MIN_VISIBILITY = 0.5
MIN_CONFIDENCE = 60
UNKNOWN_POSE = sw.UNKNOWN, 0, None, None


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


def classify_pose(points, landmarks, world, room):
    if any(points[i] is None for i in SHOULDERS + HIPS):
        return UNKNOWN_POSE
    confidence = min(100, round(100 * min(landmarks[i].visibility for i in SHOULDERS + HIPS)))
    if confidence < MIN_CONFIDENCE:
        return UNKNOWN_POSE

    xyz = np.array([(point.x, point.y, point.z) for point in world])
    if not np.isfinite(xyz).all():
        return UNKNOWN_POSE
    up = room.up
    body = xyz[list(SHOULDERS)].mean(axis=0) - xyz[list(HIPS)].mean(axis=0)
    torso = direction(body)
    if torso is None:
        return UNKNOWN_POSE
    upness = np.dot(torso, up)
    hip_center = np.mean([points[i] for i in HIPS], axis=0)
    shoulders = np.mean([points[i] for i in SHOULDERS], axis=0)
    center = tuple((hip_center + shoulders) * 0.5)
    projected = direction((shoulders - hip_center) * room.size)
    if projected is None:
        return UNKNOWN_POSE
    # A torso pointing down in both views is usually a fit to table clutter.
    if upness < -0.32 and projected[1] > 0.42:
        return UNKNOWN_POSE

    lying_zone = room.lying_zone(center, hip_center, shoulders)
    if upness < 0.45 or (lying_zone in ("SOFA", "BED") and upness < 0.82
                         and abs(projected[1]) < 0.54):
        return sw.LYING, confidence, center, lying_zone
    if upness < 0.53 or projected[1] > -0.40:
        return UNKNOWN_POSE

    legs = []
    for hip, knee, ankle in LEGS:
        if points[knee] is None:
            continue
        thigh = direction(xyz[hip] - xyz[knee])
        if thigh is None:
            continue
        calf = direction(xyz[knee] - xyz[ankle]) if points[ankle] is not None else None
        height = (np.dot(xyz[hip] - xyz[ankle], up) + 0.07) if calf is not None else None
        legs.append((np.dot(thigh, up), np.dot(thigh, torso), calf, height, thigh))

    zone = room.zone(hip_center)
    heights = [height for _, _, _, height, _ in legs if height is not None]
    if zone in room.support_heights and heights:
        seat = room.support_heights[zone]
        if seat - 0.20 <= max(heights) <= seat + 0.21 and any(
                bend < 0.80 for _, bend, _, _, _ in legs):
            return sw.SITTING, confidence, tuple(hip_center), zone

    for slope, _, calf, _, thigh in legs:
        if slope <= 0.53 and calf is not None and np.dot(calf, up) >= 0.45 and np.dot(calf, thigh) <= 0.80:
            return sw.SITTING, confidence, tuple(hip_center), zone
    if any(slope >= 0.66 for slope, _, _, _, _ in legs):
        return sw.STANDING, confidence, center, room.zone(center)
    return UNKNOWN_POSE


class FloorFall:
    """Emit once after a recent upright pose comes to rest on the floor."""

    def __init__(self):
        self.upright = None
        self.chair_seat = None
        self.settled = None
        self.last_stamp = None

    def update(self, posture, zone, point, stamp):
        if self.last_stamp is not None and stamp - self.last_stamp > 250:
            self.settled = None
        self.last_stamp = stamp
        if self.chair_seat is not None and stamp - self.chair_seat[0] > 3500:
            self.chair_seat = None
        if posture in (sw.STANDING, sw.SITTING):
            self.upright = stamp, point
            if posture == sw.SITTING and zone == "CHAIR":
                self.chair_seat = stamp, point
        if posture != sw.LYING or zone != "FLOOR":
            self.settled = None
            if posture == sw.LYING and zone in ("BED", "SOFA"):
                self.upright = self.chair_seat = None
            return False
        recent_move = self.upright is not None and (
            stamp - self.upright[0] <= 3500 and dist(self.upright[1], point) >= 0.035)
        chair_drop = self.chair_seat is not None and point[1] - self.chair_seat[1][1] >= 0.025
        if not (recent_move or chair_drop):
            self.settled = None
            return False
        if self.settled is None or dist(self.settled[1], point) > 0.035:
            self.settled = stamp, point
            return False
        if stamp - self.settled[0] < 300:
            return False
        self.upright = self.chair_seat = self.settled = None
        return True


class PoseVision:
    def __init__(self, config):
        self.room = Room(config)
        self.falls = FloorFall()

    def __enter__(self):
        self.pose = mp.solutions.pose.Pose(model_complexity=1)
        self.foreground_pose = mp.solutions.pose.Pose(model_complexity=1, static_image_mode=True)
        return self

    def __exit__(self, *exc):
        self.pose.close()
        self.foreground_pose.close()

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
        position = self.estimate(self.pose.process(crop_frame(frame, box)), box, size)
        if position[0] == sw.UNKNOWN:
            crop = foreground_crop(frame, self.room.background, box)
            recovered = self.estimate(self.foreground_pose.process(crop), box, size)
            if recovered[0] != sw.UNKNOWN or position[-1] is None:
                position = recovered
        posture, confidence, center, zone, points = position
        if posture == sw.UNKNOWN:
            return self.unknown(stamp, points)
        fall = self.falls.update(posture, zone, center, stamp)
        wrists = [points[i] for i in WRISTS if points[i] is not None]
        obj = self.room.object_in_use(frame, wrists, points[0], zone)
        return Observation(posture, fall, obj, confidence, points)

    def estimate(self, result, box, size):
        if result.pose_landmarks is None or result.pose_world_landmarks is None:
            return *UNKNOWN_POSE, None
        landmarks = result.pose_landmarks.landmark
        world = result.pose_world_landmarks.landmark
        if len(landmarks) != sw.POINT_COUNT or len(world) != sw.POINT_COUNT:
            return *UNKNOWN_POSE, None
        points = visible_points(landmarks, box, size)
        return *classify_pose(points, landmarks, world, self.room), points
