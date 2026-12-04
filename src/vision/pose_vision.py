# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Detect a body in the crop and classify the observation in room coordinates."""

from collections import deque
from dataclasses import dataclass, replace
from io import BytesIO
from math import atan2, degrees, dist, isfinite

import mediapipe as mp
import numpy as np
from PIL import Image

from crops import background_box, crop_frame, foreground_crop, map_points, silhouette
from room import Room
import sw_msgs as sw


SHOULDERS = (11, 12)
HIPS = (23, 24)
LEGS = ((23, 25, 27), (24, 26, 28))
WRISTS = (15, 16)
ANKLES = (27, 28)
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


def point_center(points, indices):
    visible = [points[i] for i in indices if points[i] is not None]
    return np.mean(visible, axis=0) if visible else None


def sofa_contact(points, landmarks, room, shape):
    if (shape is None or shape.width < 1.45 * shape.height
            or not room.near_zone("SOFA", shape.center, 0.072)):
        return None
    # The torso fit can disappear behind the arm of the sofa. Check that
    # the wide outline still contains enough body points to locate a person.
    width, height = room.size
    cx, cy = shape.center
    near = sorted((landmarks[i].visibility for i, point in enumerate(points)
                   if point is not None
                   and abs(point[0] - cx) * width <= 0.75 * shape.width
                   and abs(point[1] - cy) * height <= 0.90 * shape.height),
                  reverse=True)
    if len(near) >= 6 and round(100 * near[5]) >= MIN_CONFIDENCE:
        return sw.LYING, round(100 * near[5]), shape.center, "SOFA"
    return None


def occluded_chair(points, landmarks, room):
    if any(points[i] is not None for i in (25, 26, *ANKLES)):
        return None
    hips = point_center(points, HIPS)
    shoulders = point_center(points, SHOULDERS)
    if hips is None or shoulders is None or not room.near_zone("CHAIR", hips, 0.013):
        return None
    if hips[1] - shoulders[1] < 0.060 or abs(hips[0] - shoulders[0]) > 0.033:
        return None
    confidence = round(100 * min(max(landmarks[i].visibility for i in group if points[i] is not None)
                                 for group in (HIPS, SHOULDERS)))
    if confidence >= MIN_CONFIDENCE:
        return sw.SITTING, confidence, tuple(hips), "CHAIR"
    return None


def image_lying(points, landmarks, room, shape):
    if shape is None:
        return None
    hips = point_center(points, HIPS)
    shoulders = point_center(points, SHOULDERS)
    if hips is None or shoulders is None:
        return None
    confidence = round(100 * min(max(landmarks[i].visibility for i in group if points[i] is not None)
                                 for group in (HIPS, SHOULDERS)))
    if confidence < MIN_CONFIDENCE or sum(point is not None for point in points) < 10:
        return None
    center = tuple((hips + shoulders) * 0.5)
    torso = (shoulders - hips) * room.size
    # In a forward fall the head and shoulders can project below the hips.
    # Look for the feet behind the torso and a compact body outline.
    ankle = point_center(points, ANKLES)
    nose = points[0]
    if (ankle is not None and nose is not None and torso[1] >= 8
            and ankle[1] < hips[1] and nose[1] > shoulders[1]
            and shape.height <= 3.6 * np.linalg.norm(torso)
            and room.lying_zone(center, hips, shoulders) == "FLOOR"):
        return sw.LYING, confidence, center, "FLOOR"
    return None


def classify_pose(points, landmarks, world, room, shape):
    sofa = sofa_contact(points, landmarks, room, shape)
    if sofa is not None:
        return sofa
    lying = image_lying(points, landmarks, room, shape)
    if lying is not None:
        return lying
    seated = occluded_chair(points, landmarks, room)
    if seated is not None:
        return seated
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

    if zone in ("SOFA", "CHAIR") and projected[1] < -0.76:
        knee = point_center(points, (25, 26))
        if knee is None and zone == "CHAIR":
            return sw.SITTING, confidence, tuple(hip_center), zone
        if knee is not None:
            thigh_x, thigh_y = (knee - hip_center) * room.size
            torso_height = (hip_center[1] - shoulders[1]) * room.size[1]
            seat_bend = (thigh_y <= 0.69 * torso_height and abs(thigh_x) >= 0.12 * torso_height
                         if zone == "SOFA" else thigh_y <= 0.79 * torso_height)
            if seat_bend:
                return sw.SITTING, confidence, tuple(hip_center), zone

    for slope, _, calf, _, thigh in legs:
        if slope <= 0.53 and calf is not None and np.dot(calf, up) >= 0.45 and np.dot(calf, thigh) <= 0.80:
            return sw.SITTING, confidence, tuple(hip_center), zone
    if any(slope >= 0.66 for slope, _, _, _, _ in legs):
        return sw.STANDING, confidence, center, room.zone(center)
    return UNKNOWN_POSE


class FloorFall:
    """Report a collapse once, even if the person gets up again."""

    def __init__(self):
        self.upright = deque()
        self.settled = None
        self.last_stamp = None
        self.reported = False
        self.recovery = None

    def update(self, posture, zone, point, stamp, shape=None, points=()):
        if self.last_stamp is not None and not 0 <= stamp - self.last_stamp <= 250:
            self.settled = None
            self.recovery = None
            if stamp < self.last_stamp:
                self.upright.clear()
        self.last_stamp = stamp
        while self.upright and stamp - self.upright[0][0] > 3500:
            self.upright.popleft()

        if posture in (sw.STANDING, sw.SITTING):
            if self.recovery is None:
                self.recovery = stamp
            if stamp - self.recovery >= 400:
                self.reported = False
            if not self.reported and stamp - self.recovery >= 200:
                self.upright.append((stamp, posture, shape, point_center(points, HIPS),
                                     point_center(points, SHOULDERS)))
        else:
            self.recovery = None

        if posture != sw.LYING or zone != "FLOOR":
            self.settled = None
            if posture == sw.LYING and zone in ("BED", "SOFA"):
                self.upright.clear()
            return False
        if self.reported or not self.dropped(shape, points):
            self.settled = None
            return False
        if self.settled is None or dist(self.settled[1], point) > 0.035:
            self.settled = stamp, point
            return False
        if stamp - self.settled[0] < 180:
            return False
        self.upright.clear()
        self.reported = True
        return True

    def dropped(self, shape, points):
        hips = point_center(points, HIPS)
        shoulders = point_center(points, SHOULDERS)
        if hips is None or shoulders is None:
            return False
        for _, posture, start, old_hips, old_shoulders in self.upright:
            if old_hips is None or old_shoulders is None:
                continue
            if posture == sw.STANDING and start is not None and shape is not None:
                if (shape.top - start.top >= 0.08 and shape.height <= 0.75 * start.height
                        and shoulders[1] - old_shoulders[1] >= 0.06):
                    return True
            if posture == sw.SITTING and (shoulders[1] - old_shoulders[1] >= 0.075
                                          and hips[1] - old_hips[1] >= 0.055
                                          and dist(hips, old_hips) >= 0.075):
                return True
        return False


class MotionFall:
    """Report a fast drop from upright to flat, seen in body points over the whole picture.

    Tuned only on GMDCSA24 Subjects 1 and 2 (src/vision/tests/real-split.md). The values
    sit in the middle of a flat area of the tuning grid (tests/real-tuning.md).
    """

    UPRIGHT_DEGREES = 35
    FLAT_DEGREES = 60
    UPSIDE_DOWN_DEGREES = 135
    DROP_TORSOS = 0.3
    WINDOW_MS = 2000
    HOLD_MS = 500
    REARM_MS = 1000

    def __init__(self, size):
        self.size = np.array(size, dtype=float)
        self.upright = deque()
        self.flat_since = None
        self.armed = True
        self.upright_since = None

    def update(self, points, stamp):
        hips = point_center(points, HIPS)
        shoulders = point_center(points, SHOULDERS)
        if hips is None or shoulders is None:
            return False
        hips = hips * self.size
        shoulders = shoulders * self.size
        torso = shoulders - hips
        angle = degrees(atan2(abs(torso[0]), -torso[1]))
        length = float(np.linalg.norm(torso))
        if angle > self.UPSIDE_DOWN_DEGREES:
            # Shoulders far below the hips is a bad body fit, not a person on the floor.
            return False
        if angle < self.UPRIGHT_DEGREES:
            self.upright.append((stamp, hips[1], length))
            if self.upright_since is None:
                self.upright_since = stamp
            if stamp - self.upright_since >= self.REARM_MS:
                self.armed = True
            self.flat_since = None
            return False
        self.upright_since = None
        while self.upright and stamp - self.upright[0][0] > self.WINDOW_MS + self.HOLD_MS:
            self.upright.popleft()
        if angle <= self.FLAT_DEGREES:
            self.flat_since = None
            return False
        if not self.armed:
            return False
        start = stamp if self.flat_since is None else self.flat_since
        if not any(start - when <= self.WINDOW_MS and hips[1] - height >= self.DROP_TORSOS * size
                   for when, height, size in self.upright):
            return False
        self.flat_since = start
        if stamp - start < self.HOLD_MS:
            return False
        self.disarm()
        return True

    def disarm(self):
        self.armed = False
        self.flat_since = None


def whole_posture(points, size):
    """Posture from body points alone, used when the room rules give none.

    Tuned only on GMDCSA24 Subjects 1 and 2 posture labels (tests/real-tuning.md).
    """
    hips = point_center(points, HIPS)
    shoulders = point_center(points, SHOULDERS)
    if hips is None or shoulders is None:
        return sw.UNKNOWN
    scale = np.array(size, dtype=float)
    torso = (shoulders - hips) * scale
    angle = degrees(atan2(abs(torso[0]), -torso[1]))
    if angle > 60:
        return sw.LYING
    if angle >= 45:
        return sw.UNKNOWN
    thighs = [(np.array(points[knee]) - np.array(points[hip])) * scale
              for hip, knee, _ in LEGS if points[hip] is not None and points[knee] is not None]
    if not thighs:
        return sw.UNKNOWN
    bend = min(degrees(atan2(abs(x), y)) for x, y in thighs)
    return sw.STANDING if bend < 25 else sw.SITTING


def has_torso(points):
    return all(points[i] is not None for i in SHOULDERS + HIPS)


class PoseVision:
    def __init__(self, config):
        self.room = Room(config)
        self.falls = FloorFall()
        self.motion = MotionFall(self.room.size)

    def __enter__(self):
        self.pose = mp.solutions.pose.Pose(model_complexity=1)
        self.foreground_pose = mp.solutions.pose.Pose(model_complexity=1, static_image_mode=True)
        self.whole_pose = mp.solutions.pose.Pose(model_complexity=1)
        return self

    def __exit__(self, *exc):
        self.pose.close()
        self.foreground_pose.close()
        self.whole_pose.close()

    def unknown(self, stamp, points=None):
        self.falls.update(sw.UNKNOWN, None, None, stamp)
        return Observation() if points is None else Observation(points=points)

    def observe(self, jpeg, size, stamp):
        frame = read_rgb(jpeg, size) if size == self.room.size else None
        if frame is None:
            return self.unknown(stamp)
        # The whole picture is checked on every frame, so the tracker keeps the body
        # even when the room difference finds no box.
        whole = self.whole_points(frame)
        result = self.observe_room(frame, size, stamp)
        points, landmarks = (result.points, None) if has_torso(result.points) else whole
        if landmarks is not None and has_torso(points):
            # Send the body points the whole picture found, so the family page can draw them.
            result = replace(result, points=points)
        whole_landmarks = whole[1]
        confidence = (round(100 * min(whole_landmarks[i].visibility for i in SHOULDERS + HIPS))
                      if whole_landmarks is not None and has_torso(whole[0]) else 0)
        moved = self.motion.update(points, stamp)
        if result.fall:
            # One fall gives one report, whichever rule saw it first.
            self.motion.disarm()
        elif moved and self.on_support(points):
            moved = False
        elif moved:
            self.falls.reported = True
            self.falls.upright.clear()
            self.falls.settled = None
        if result.posture == sw.UNKNOWN and confidence >= MIN_CONFIDENCE:
            posture = whole_posture(points, self.room.size)
            if posture != sw.UNKNOWN:
                result = replace(result, posture=posture, confidence=confidence)
        if not moved or result.fall:
            return result
        if result.posture != sw.UNKNOWN:
            return replace(result, posture=sw.LYING, fall=True)
        if landmarks is None:
            return result
        return Observation(sw.LYING, True, sw.NO_OBJECT, max(MIN_CONFIDENCE, confidence), points)

    def on_support(self, points):
        hips = point_center(points, HIPS)
        shoulders = point_center(points, SHOULDERS)
        center = tuple((hips + shoulders) * 0.5)
        return self.room.lying_zone(center, tuple(hips), tuple(shoulders)) in ("BED", "SOFA")

    def whole_points(self, frame):
        result = self.whole_pose.process(frame)
        if result.pose_landmarks is None or len(result.pose_landmarks.landmark) != sw.POINT_COUNT:
            return (None,) * sw.POINT_COUNT, None
        landmarks = result.pose_landmarks.landmark
        points = tuple((point.x, point.y) if point.visibility >= MIN_VISIBILITY
                       and 0 <= point.x <= 1 and 0 <= point.y <= 1 else None for point in landmarks)
        return points, landmarks

    def observe_room(self, frame, size, stamp):
        box = background_box(frame, self.room.background)
        if box is None or box[2] > max(size) * 0.75:
            return self.unknown(stamp)
        shape = silhouette(frame, self.room.background, box)
        position = self.estimate(self.pose.process(crop_frame(frame, box)), box, size, shape)
        if position[0] == sw.UNKNOWN:
            crop = foreground_crop(frame, self.room.background, box)
            recovered = self.estimate(self.foreground_pose.process(crop), box, size, shape)
            if recovered[0] != sw.UNKNOWN or position[-1] is None:
                position = recovered
        posture, confidence, center, zone, points = position
        if posture == sw.UNKNOWN:
            return self.unknown(stamp, points)
        fall = self.falls.update(posture, zone, center, stamp, shape, points)
        wrists = [points[i] for i in WRISTS if points[i] is not None]
        obj = self.room.object_in_use(frame, wrists, points[0], zone)
        return Observation(posture, fall, obj, confidence, points)

    def estimate(self, result, box, size, shape):
        if result.pose_landmarks is None or result.pose_world_landmarks is None:
            return *UNKNOWN_POSE, None
        landmarks = result.pose_landmarks.landmark
        world = result.pose_world_landmarks.landmark
        if len(landmarks) != sw.POINT_COUNT or len(world) != sw.POINT_COUNT:
            return *UNKNOWN_POSE, None
        points = visible_points(landmarks, box, size)
        return *classify_pose(points, landmarks, world, self.room, shape), points
