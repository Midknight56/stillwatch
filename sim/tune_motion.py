# SPDX-License-Identifier: Apache-2.0

from dataclasses import dataclass, replace
from math import cos, radians, sin
from random import Random

from motion import Clip, catalogue, stance


@dataclass(frozen=True)
class Take:
    source: str
    clip: Clip
    seed: int
    speed: float
    delay: int
    anchor: tuple
    offset: tuple
    turn: float
    layout: str = ""
    turn_path: bool = True

    def time(self, frame):
        return round(frame / self.speed) + self.delay

    def position(self, point):
        x, y, z = point
        if self.turn_path:
            ax, ay = self.anchor
            dx, dy = x - ax, y - ay
            x = ax + cos(self.turn) * dx - sin(self.turn) * dy
            y = ay + sin(self.turn) * dx + cos(self.turn) * dy
        return x + self.offset[0], y + self.offset[1], z


def variations(sources):
    sip = sources["sip"]
    sit = replace(sip, action="sit_table", keys=sip.keys[:3], ranges=sip.ranges[:2], cup=())
    seated_keys = ((0, sip.keys[2][1]), *sip.keys[3:])
    seated_ranges = ((0, "SITTING", "CHAIR", None), *sip.ranges[2:])
    seated = replace(sip, action="sip_seated", keys=seated_keys, ranges=seated_ranges)
    standing_keys = []
    for frame, pose in seated_keys:
        left, right = pose.hands
        if frame in (52, 101):
            right = (right[0], right[1], right[2] - 0.23)
        standing_keys.append((frame, stance(1.29, -1.24, pose.yaw, hands=(left, right),
                                           lean=pose.lean, nod=pose.nod)))
    standing_ranges = tuple((frame, "STANDING", "FLOOR", use) for frame, _, _, use in seated_ranges)
    standing = replace(seated, action="sip_standing", keys=tuple(standing_keys), ranges=standing_ranges)
    sofa = sources["lie_sofa"]
    return {**sources, "sofa_still": replace(sofa, action="sofa_still", count=225, cover=155),
            "sit_table": sit, "sip_seated": seated, "sip_standing": standing}


# Keep supported actions on the cushions and beds. Move the chair with its occupant.
SETUP = {
    "stand": ((0.38, 0.12), 24),
    "walk": ((0.10, -0.43), -23),
    "sit_sofa": ((-0.40, 0), 23),
    "stand_up": ((-0.41, 0), -24),
    "lie_sofa": ((0.35, -0.02), 23),
    "sofa_still": ((0.37, -0.02), 25),
    "lie_bed": ((0.04, 0.34), 22),
    "sip": ((0.04, 0.39), -24),
    "sip_seated": ((0.10, 0.36), -35),
    "sip_standing": ((-0.17, 0.33), -35),
    "sit_table": ((-0.06, 0.36), -25),
    "pick_up": ((0.36, -0.10), 23),
    "fall_forward": ((-0.35, -0.18), 24),
    "fall_backward": ((-0.34, -0.09), -22),
    "fall_side": ((0.43, -0.25), -25),
    "chair_slide": ((0.36, -0.07), -23),
    "fall_still": ((0.34, -0.09), 22),
    "fall_get_up": ((0.05, -0.35), -23),
    "sofa_occlusion": ((-0.35, 0.04), 22),
    "far_side": ((0.37, -0.09), -26),
}


def takes():
    originals = list(catalogue())
    sources = {clip.action: clip for clip in originals}
    by_light = {(clip.action, clip.lighting): clip for clip in originals}
    for index, (action, clip) in enumerate(variations(sources).items()):
        source_action = {"sofa_still": "lie_sofa", "sit_table": "sip", "sip_seated": "sip",
                         "sip_standing": "sip"}.get(action, action)
        for light_index, light in enumerate(("day", "evening")):
            source = by_light.get((source_action, light), sources[source_action])
            seed = 3100 + 2 * index + light_index
            rng = Random(seed)
            offset, degrees = SETUP[action]
            offset = tuple(axis + rng.uniform(-0.015, 0.015) for axis in offset)
            anchor = source.keys[0][1].origin[:2]
            layout = ""
            if action.startswith("sip") or action == "sit_table":
                layout = "table_open" if action == "sip_standing" else "table"
                anchor = source.keys[2][1].origin[:2]
            elif action == "chair_slide":
                layout = "slide"
            elif action == "pick_up":
                layout = "book"
            speed, delay = rng.uniform(1.13, 1.23), rng.randint(5, 14)
            first_mark = clip.keys[1][0]
            if round(first_mark / speed) + delay == first_mark:
                delay += 1
            take = Take(source.name, clip, seed, speed, delay,
                        anchor, offset, radians(degrees + rng.uniform(-1, 1)), layout,
                        action not in {"sit_sofa", "stand_up", "lie_sofa", "sofa_still", "lie_bed"})
            keys = tuple((take.time(frame), replace(pose, origin=take.position(pose.origin),
                                                    yaw=pose.yaw + take.turn)) for frame, pose in clip.keys)
            fall = ()
            if clip.fall:
                start, impact, still = clip.fall
                fall = (take.time(start - 1) + 1, take.time(impact), take.time(still))
            tune = replace(clip, name=f"tune_{action}_{light}", lighting=light, keys=((0, keys[0][1]), *keys),
                           cover=take.time(clip.cover), count=max(120, take.time(clip.count - 1) + 1),
                           ranges=tuple((take.time(start) if start else 0, *state)
                                        for start, *state in clip.ranges),
                           fall=fall, cup=tuple(map(take.time, clip.cup)),
                           book=tuple(map(take.time, clip.book)), walking=tuple(map(take.time, clip.walking)))
            yield replace(take, clip=tune)
