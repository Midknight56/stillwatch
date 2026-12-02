# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Find and resize square regions, and return points to the source frame."""

from dataclasses import dataclass
from math import ceil, floor

import numpy as np
from PIL import Image, ImageFilter


INPUT_SIDE = 256
BLOCK = 8
MIN_DIFF = 30
MIN_PIXELS = 12


@dataclass(frozen=True)
class Silhouette:
    center: tuple
    top: float
    width: int
    height: int


def square(left, top, right, bottom):
    side = max(1, ceil(1.5 * max(right - left, bottom - top)))
    return floor((left + right - side) / 2), floor((top + bottom - side) / 2), side


def largest_region(counts):
    remaining = {tuple(cell) for cell in np.argwhere(counts >= MIN_PIXELS).tolist()}
    best = []
    best_weight = 0
    while remaining:
        first = min(remaining)
        remaining.remove(first)
        region = [first]
        for y, x in region:
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    cell = y + dy, x + dx
                    if cell in remaining:
                        remaining.remove(cell)
                        region.append(cell)
        weight = sum(int(counts[cell]) for cell in region)
        if weight > best_weight:
            best, best_weight = region, weight
    return best


def background_box(frame, background):
    if frame.shape != background.shape:
        raise ValueError("Background size differs from the frame size")
    height, width, _ = frame.shape
    mask = np.zeros((height, width), dtype=bool)
    for channel in range(3):
        difference = np.subtract(frame[:, :, channel], background[:, :, channel], dtype=np.int16)
        mask |= np.abs(difference) >= MIN_DIFF
    mask = np.pad(mask, ((0, -height % BLOCK), (0, -width % BLOCK)))
    rows, cols = (size // BLOCK for size in mask.shape)
    counts = mask.reshape(rows, BLOCK, cols, BLOCK).sum(axis=(1, 3))
    region = largest_region(counts)
    if not region:
        return None
    y, x = zip(*region)
    return square(min(x) * BLOCK, min(y) * BLOCK,
                  min(width, (max(x) + 1) * BLOCK), min(height, (max(y) + 1) * BLOCK))


def silhouette(frame, background, box):
    height, width = frame.shape[:2]
    x, y, side = box
    left, top = max(x, 0), max(y, 0)
    region = np.s_[top:min(y + side, height), left:min(x + side, width)]
    change = np.abs(np.subtract(frame[region], background[region], dtype=np.int16))
    mask = change.max(axis=2) >= MIN_DIFF
    area = int(mask.sum())
    if area < BLOCK * BLOCK:
        return None
    # Trim faint edges and a few stray blocks before measuring the body.
    ranks = np.array([0.03, 0.5, 0.97]) * area
    x0, xm, x1 = np.searchsorted(mask.sum(axis=0).cumsum(), ranks) + left
    y0, ym, y1 = np.searchsorted(mask.sum(axis=1).cumsum(), ranks) + top
    if x0 == x1 or y0 == y1:
        return None
    return Silhouette((xm / width, ym / height), y0 / height, int(x1 - x0), int(y1 - y0))


def crop_frame(frame, box):
    x, y, side = box
    image = Image.fromarray(frame).crop((x, y, x + side, y + side))
    return np.asarray(image.resize((INPUT_SIDE, INPUT_SIDE), Image.Resampling.BILINEAR))


def foreground_crop(frame, background, box):
    x, y, side = box
    bounds = x, y, x + side, y + side
    picture = Image.fromarray(frame).crop(bounds)
    reference = Image.fromarray(background).crop(bounds)
    change = np.abs(np.subtract(picture, reference, dtype=np.int16)).max(axis=2)
    mask = Image.fromarray((change >= 20).astype(np.uint8) * 255)
    # Keep the edge of clothes and skin next to the strongly changed pixels.
    mask = mask.filter(ImageFilter.MaxFilter(9))
    neutral = Image.new("RGB", picture.size, (145, 145, 145))
    isolated = Image.composite(picture, neutral, mask)
    return np.asarray(isolated.resize((INPUT_SIDE, INPUT_SIDE), Image.Resampling.BILINEAR))


def map_points(points, box, width, height):
    if points is None:
        return None
    x, y, side = box
    return [[(x + px * side) / width, (y + py * side) / height] for px, py in points]
