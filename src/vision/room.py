# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Local room calibration. All image coordinates are fractions of the frame."""

import json
from math import cos, hypot, radians, sin
from pathlib import Path

import numpy as np
from PIL import Image
from numpy.lib.stride_tricks import sliding_window_view

import sw_msgs as sw


ZONE_NAMES = ("BED", "SOFA", "CHAIR", "FLOOR")
OBJECT_NAMES = {"CUP": sw.CUP, "PHONE": sw.PHONE, "BOOK": sw.BOOK}
SUPPORT_HEIGHTS = {"BED": 0.59, "SOFA": 0.50, "CHAIR": 0.47}
CUP_LUMA = np.array([0.299, 0.587, 0.114], dtype=np.float32)


def position(values):
    x, y = map(float, values)
    if not (0 <= x <= 1 and 0 <= y <= 1):
        raise ValueError("room point is outside the picture")
    return x, y


def contains(polygon, point):
    x, y = point
    inside = False
    for (ax, ay), (bx, by) in zip(polygon, polygon[1:] + polygon[:1]):
        if (ay > y) != (by > y) and x < ax + (bx - ax) * (y - ay) / (by - ay):
            inside = not inside
    return inside


def patch_at(frame, point, radius):
    height, width = frame.shape[:2]
    x = min(width - 1, round(point[0] * width))
    y = min(height - 1, round(point[1] * height))
    return frame[max(0, y - radius): y + radius + 1, max(0, x - radius): x + radius + 1]


def chroma(rgb):
    rgb = rgb.astype(np.float32)
    return rgb / np.maximum(1, rgb.sum(axis=-1, keepdims=True))


def centered_template(patch):
    light = patch @ CUP_LUMA
    light -= light.mean()
    length = np.linalg.norm(light)
    return light / length if length > 1 else None


class Room:
    def __init__(self, path):
        path = Path(path)
        config = json.loads(path.read_text())
        with Image.open(path.parent / config["background"]) as image:
            self.background = np.asarray(image.convert("RGB"))
            self.size = image.size
        pitch = float(config.get("camera_pitch_degrees", 0))
        if not -60 <= pitch <= 75:
            raise ValueError("invalid camera pitch")
        angle = radians(pitch)
        self.up = np.array([0, -cos(angle), -sin(angle)])
        self.zones = {}
        for name, polygons in config["zones"].items():
            if name not in ZONE_NAMES:
                raise ValueError("unknown room zone")
            self.zones[name] = [tuple(map(position, polygon)) for polygon in polygons]
            if any(len(polygon) < 3 for polygon in self.zones[name]):
                raise ValueError("a zone needs at least three corners")
        self.objects = {OBJECT_NAMES[name]: position(point)
                        for name, point in config.get("objects", {}).items()}
        self.object_surfaces = {OBJECT_NAMES[name]: position(point)
                                for name, point in config.get("object_surfaces", {}).items()}
        self.cup_radius = max(2, round(min(self.size) * 0.01))
        self.cup_template = None
        if sw.CUP in self.objects:
            patch = patch_at(self.background, self.objects[sw.CUP], self.cup_radius)
            side = self.cup_radius * 2 + 1
            if patch.shape[:2] == (side, side):
                self.cup_template = centered_template(patch)
        self.cup_rest = None
        self.support_heights = {}
        for name, height in config.get("support_heights_m", SUPPORT_HEIGHTS).items():
            if name not in SUPPORT_HEIGHTS or not 0.15 <= height <= 1.0:
                raise ValueError("invalid support height")
            self.support_heights[name] = height

    def in_zone(self, name, point):
        return any(contains(polygon, point) for polygon in self.zones.get(name, ()))

    def near_zone(self, name, point, margin):
        if self.in_zone(name, point):
            return True
        x, y = point
        for polygon in self.zones.get(name, ()):
            for (ax, ay), (bx, by) in zip(polygon, polygon[1:] + polygon[:1]):
                dx, dy = bx - ax, by - ay
                length_sq = dx * dx + dy * dy
                if length_sq:
                    t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / length_sq))
                    if hypot(x - ax - t * dx, y - ay - t * dy) <= margin:
                        return True
        return False

    def zone(self, point):
        for name in ZONE_NAMES:
            if self.in_zone(name, point):
                return name
        return None

    def lying_zone(self, center, hips, shoulders):
        for name in ZONE_NAMES[:-1]:
            if self.in_zone(name, center) and (
                    self.in_zone(name, hips) or self.in_zone(name, shoulders)):
                if name != "CHAIR" or (self.in_zone(name, hips) and self.in_zone(name, shoulders)):
                    return name
        return "FLOOR" if self.in_zone("FLOOR", center) else None

    def object_in_use(self, frame, wrists, face, zone):
        matches = []
        for code, rest in self.objects.items():
            if code == sw.CUP and self.cup_template is not None:
                if self.cup_in_use(frame, rest, wrists, face):
                    matches.append(code)
                continue
            radius = max(2, round(min(self.size) * 0.009))
            reference = patch_at(self.background, rest, radius)
            current = patch_at(frame, rest, radius)
            difference = np.abs(np.subtract(current, reference, dtype=np.int16)).max(axis=2)
            if np.count_nonzero(difference >= 26) < difference.size * 0.32:
                continue
            surface = self.object_surfaces.get(code)
            samples = chroma(reference)
            nearby_points = list(wrists)
            if code == sw.CUP and face is not None:
                nearby_points.append(face)
            if surface is not None:
                background = patch_at(self.background, surface, radius)
                table = np.median(background.reshape(-1, 3), axis=0)
                exposed = np.abs(current.astype(np.int16) - table).max(axis=2) <= 28
                if np.count_nonzero(exposed & (difference >= 26)) >= 0.40 * difference.size:
                    if zone == "CHAIR" and any(max(abs(a - b) for a, b in zip(hand, rest)) < 0.21
                                              for hand in nearby_points):
                        matches.append(code)
                        continue
                # The central object pixels give a color sample free of the rim and support.
                samples = chroma(patch_at(self.background, rest, 1))
            sample = np.median(samples.reshape(-1, 3), axis=0)
            for hand in nearby_points:
                if max(abs(a - b) for a, b in zip(hand, rest)) < 0.03:
                    continue
                nearby = patch_at(frame, hand, radius * 4)
                original = patch_at(self.background, hand, radius * 4)
                colors = np.abs(chroma(nearby) - sample).sum(axis=2)
                changed = np.abs(np.subtract(nearby, original, dtype=np.int16)).max(axis=2) >= 25
                if np.count_nonzero((colors <= 0.09) & changed) >= radius * 2:
                    matches.append(code)
                    break
        return matches[0] if len(matches) == 1 else sw.NO_OBJECT

    def cup_in_use(self, frame, rest, wrists, face):
        width, height = self.size
        template = self.cup_template
        radius = self.cup_radius
        search = 3 if self.cup_rest is not None else round(min(self.size) * 0.06)
        cx, cy = self.cup_rest or (round(rest[0] * width), round(rest[1] * height))
        left, top = max(0, cx - search - radius), max(0, cy - search - radius)
        right = min(width, cx + search + radius + 1)
        bottom = min(height, cy + search + radius + 1)
        light = frame[top:bottom, left:right] @ CUP_LUMA
        if any(size < needed for size, needed in zip(light.shape, template.shape)):
            return False
        windows = sliding_window_view(light, template.shape)
        # Match the bright rim and dark base across small camera and light changes.
        centered = windows - windows.mean(axis=(2, 3), keepdims=True)
        strength = np.sqrt(np.sum(centered * centered, axis=(2, 3)))
        match = np.sum(centered * template, axis=(2, 3)) / np.maximum(strength, 1)
        row, col = np.unravel_index(match.argmax(), match.shape)
        if match[row, col] >= 0.84:
            self.cup_rest = left + int(col) + radius, top + int(row) + radius
            return False
        if self.cup_rest is None:
            return False
        # A hand or face must be close to where a visible cup left the table.
        points = [*wrists, face] if face is not None else wrists
        return any(hypot(x - cx / width, y - cy / height) <= 0.19 for x, y in points)
