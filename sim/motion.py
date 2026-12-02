from dataclasses import dataclass, replace
from math import cos, pi, sin, tau


FPS = 15
WIDTH, HEIGHT = 640, 480
LEFT_REST, RIGHT_REST = (0.224, -0.035, 0.006), (-0.224, -0.046, 0.032)


@dataclass(frozen=True)
class Pose:
    origin: tuple
    feet: tuple
    hands: tuple = (LEFT_REST, RIGHT_REST)
    yaw: float = 0
    pitch: float = 0
    roll: float = 0
    lean: float = 0
    look: float = 0
    nod: float = 0


@dataclass(frozen=True)
class Clip:
    name: str
    action: str
    category: str
    lighting: str
    cover: int
    keys: tuple
    ranges: tuple
    count: int = 120
    fall: tuple = ()
    cup: tuple = ()
    walking: tuple = ()
    book: tuple = ()


def smooth(t):
    return t * t * (3 - 2 * t)


def blend(a, b, t):
    if isinstance(a, tuple):
        return tuple(blend(x, y, t) for x, y in zip(a, b))
    return a + (b - a) * t


def at(keys, frame):
    for (first, a), (last, b) in zip(keys, keys[1:]):
        if frame < last:
            t = smooth((frame - first) / (last - first))
            return Pose(**{key: blend(value, vars(b)[key], t) for key, value in vars(a).items()})
    return keys[-1][1]


def stance(x, y, yaw=0, z=0.806, step=0, **change):
    return Pose((x, y, z), ((0.118, -0.018 + step, 0.088 - z), (-0.117, -0.035 - step, 0.088 - z)),
                yaw=yaw, **change)


def seated(x, y, yaw=0, z=0.555, **change):
    return Pose((x, y, z), ((0.148, -0.48, 0.087 - z), (-0.157, -0.51, 0.087 - z)),
                yaw=yaw, **change)


def down(x, y, z, yaw=0, pitch=-pi / 2, roll=0, hands=None):
    resting = ((0.269, -0.029, 0.041), (-0.274, -0.060, 0.092))
    return Pose((x, y, z), ((0.124, -0.018, -0.709), (-0.142, -0.036, -0.694)),
                hands or resting, yaw=yaw, pitch=pitch, roll=roll)


def sample(clip, frame):
    pose = at(clip.keys, frame)
    if clip.walking and clip.walking[0] <= frame <= clip.walking[1]:
        start, end = clip.walking
        a, b = clip.keys[0][1].origin, clip.keys[-1][1].origin
        progress = (frame - start) / (end - start)
        phase = progress * tau * 4
        envelope = min(1, progress * 9, (1 - progress) * 9)
        x, y, z = blend(a, b, progress)
        feet = tuple((px, py + 0.155 * cos(phase + side) * envelope,
                      pz + max(0, sin(phase + side)) * envelope * 0.105) for (px, py, pz), side in zip(pose.feet, (0, pi)))
        hands = tuple((px, py - 0.115 * cos(phase + side) * envelope, pz + 0.02 * envelope)
                      for (px, py, pz), side in zip(pose.hands, (0, pi)))
        pose = replace(pose, origin=(x, y, z - 0.024 * sin(phase)**2 * envelope), feet=feet, hands=hands)
    return pose


def catalogue():
    open_rest = stance(-0.52, -0.37, 0.25)
    sofa_seat = seated(-1.25, 0.485, 0.05, hands=((0.15, -0.30, 0.01), (-0.15, -0.32, 0.03)))
    sofa_approach = stance(-1.25, -0.03, 0.05, step=0.034)
    sofa_half = seated(-1.25, 0.25, 0.05, z=0.68, lean=0.40,
                       hands=((0.19, -0.32, 0.025), (-0.18, -0.35, 0.04)))
    table_stand = stance(0.98, -1.66, 1.37)
    table_sit = seated(1.29, -1.24, pi / 2, z=0.516, lean=0.10,
                       hands=((0.19, -0.31, 0.04), (-0.18, -0.26, 0.055)))
    table_reach = replace(table_sit, lean=0.31, hands=(table_sit.hands[0], (-0.070, -0.425, 0.258)))
    table_lift = replace(table_sit, lean=0.12, hands=(table_sit.hands[0], (-0.060, -0.31, 0.47)), nod=0.13)
    table_sip = replace(table_lift, hands=(table_lift.hands[0], (-0.033, -0.21, 0.579)), nod=0.20)
    bed_start = stance(0.56, 1.33, -pi / 2)
    bed_sit = seated(0.82, 1.36, -pi / 2, z=0.66, hands=((0.24, 0.12, -0.007), (-0.24, 0.1, 0.04)))
    bed_down = down(1.44, 1.40, 0.772)
    sofa_down = down(-1.55, 0.49, 0.675, yaw=pi / 2)
    book_stand = stance(-0.49, -0.58, -0.16)
    book_reach = stance(-0.51, -0.52, -0.13, z=0.54, lean=0.97, nod=0.22,
                        hands=((0.22, -0.35, -0.255), (-0.06, -0.42, -0.46)))
    book_up = replace(book_stand, hands=(LEFT_REST, (-0.115, -0.24, 0.24)), look=0.16, nod=0.21)

    standing = ((0, "STANDING", "FLOOR", None),)
    sit_sofa = (*standing, (48, "SITTING", "SOFA", None))
    rise = ((0, "SITTING", "SOFA", None), (45, "STANDING", "FLOOR", None))
    sipping = (*standing, (37, "SITTING", "CHAIR", None), (52, "SITTING", "CHAIR", "CUP"),
               (101, "SITTING", "CHAIR", None))
    bed_ranges = (*standing, (38, "SITTING", "BED", None), (68, "LYING", "BED", None))
    sofa_ranges = (*standing, (38, "SITTING", "SOFA", None), (68, "LYING", "SOFA", None))

    def normal(action, lights, cover, keys, ranges=standing, **detail):
        for lighting in lights:
            yield Clip(f"{action}_{lighting}", action, "normal", lighting, cover, keys, ranges, **detail)

    yield from normal("stand", ("day", "evening"), 30, ((0, open_rest), (45, replace(open_rest, look=0.22)),
                                                      (87, replace(open_rest, look=-0.14)), (119, open_rest)))
    left = stance(-1.53, -0.33, 1.44)
    right = stance(0.40, -0.58, 1.44)
    yield from normal("walk", ("day", "evening"), 59, ((0, left), (16, left), (103, right)), walking=(16, 103))
    yield from normal("sit_sofa", ("day", "evening"), 79, ((0, sofa_approach), (26, sofa_approach),
                                                            (38, sofa_half), (54, sofa_seat)), sit_sofa)
    yield from normal("stand_up", ("day",), 38, ((0, sofa_seat), (24, sofa_seat), (39, sofa_half),
                                                  (54, sofa_approach)), rise)
    yield from normal("sip", ("day", "evening"), 76, ((0, table_stand), (17, table_stand), (39, table_sit),
                                                       (52, table_reach), (64, table_lift), (75, table_sip),
                                                       (84, table_sip), (94, table_lift), (101, table_reach),
                                                       (111, table_sit)), sipping, cup=(52, 101))
    yield from normal("lie_bed", ("day",), 90, ((0, bed_start), (23, bed_start), (43, bed_sit),
                                                 (74, bed_down)), bed_ranges)
    yield from normal("lie_sofa", ("evening",), 90, ((0, sofa_approach), (23, sofa_approach), (43, sofa_seat),
                                                       (74, sofa_down)), sofa_ranges)
    yield from normal("pick_up", ("day",), 57, ((0, book_stand), (30, book_stand), (54, book_reach),
                                                 (60, book_reach), (81, book_up)), book=(58, 119))

    reaching = ((0.34, -0.43, 0.24), (-0.34, -0.45, 0.20))
    forward = down(-0.19, -0.84, 0.178, yaw=0.31, pitch=pi / 2, hands=reaching)
    backward = down(-0.33, -1.20, 0.172, yaw=-0.29, hands=((0.38, -0.06, 0.16), (-0.36, -0.06, 0.18)))
    side = down(-0.73, -0.68, 0.205, yaw=0.04, pitch=0.04, roll=pi / 2,
                hands=((0.17, -0.20, 0.15), (-0.13, -0.23, 0.39)))

    def fall(action, light, stable, case, transit, landed, start=32, impact=49, still=52, recovery=()):
        x, y, z = landed.origin
        impact_pose = replace(landed, origin=(x, y, z + 0.014), roll=landed.roll - 0.03)
        keys = ((0, stable), (start - 1, stable), *transit, (impact, impact_pose),
                (still, landed), *(key for key, _ in recovery))
        ranges = ((0, *case, None), (impact, "LYING", "FLOOR", None), *(r for _, r in recovery if r))
        return Clip(action, action, "fall", light, impact + 9, keys, ranges, 135, (start, impact, still))

    f1 = stance(-0.48, -0.32, 0.31, step=-0.095)
    f1_mid = replace(f1, origin=(-0.40, -0.58, 0.63), pitch=0.57, lean=0.23, hands=reaching)
    yield fall("fall_forward", "day", f1, ("STANDING", "FLOOR"), ((40, f1_mid),), forward)

    f2 = stance(-0.18, -1.68, -0.29)
    f2_mid = replace(f2, origin=(-0.26, -1.44, 0.59), pitch=-0.59, lean=-0.09, hands=backward.hands)
    yield fall("fall_backward", "evening", f2, ("STANDING", "FLOOR"), ((40, f2_mid),), backward)

    f3 = stance(-1.15, -0.68, 0.04)
    f3_mid = replace(f3, origin=(-0.89, -0.68, 0.60), roll=0.59, hands=side.hands)
    yield fall("fall_side", "day", f3, ("STANDING", "FLOOR"), ((41, f3_mid),), side)

    sliding = seated(-1.91, -0.90, 0.22, z=0.514, hands=((0.18, -0.21, 0.035), (-0.2, -0.24, 0.04)))
    slide_floor = down(-1.63, -1.94, 0.174, yaw=0.27, pitch=-1.45,
                       hands=((0.23, -0.06, 0.06), (-0.23, -0.05, 0.03)))
    slide_mid = seated(-1.80, -1.46, 0.24, z=0.29, pitch=-0.51, lean=-0.06, hands=sliding.hands)
    yield fall("chair_slide", "evening", sliding, ("SITTING", "CHAIR"), ((52, slide_mid),), slide_floor,
               start=28, impact=69, still=73)

    f5 = stance(-0.65, -0.75, -0.36, step=0.035)
    f5_end = down(-0.94, -1.10, 0.174, yaw=-0.36, pitch=pi / 2,
                  hands=((0.26, -0.26, 0.13), (-0.27, -0.22, 0.18)))
    f5_mid = replace(f5, origin=(-0.76, -0.91, 0.62), pitch=0.61, lean=0.22, hands=f5_end.hands)
    yield fall("fall_still", "day", f5, ("STANDING", "FLOOR"), ((39, f5_mid),), f5_end)

    f6 = stance(-0.09, -0.72, -0.02)
    f6_mid = replace(f6, origin=(-0.27, -0.49, 0.59), pitch=-0.59, hands=backward.hands)
    f6_end = down(-0.31, -0.26, 0.172, yaw=-0.02)
    f6_sit = seated(-0.31, -0.26, -0.02, z=0.21, lean=0.09,
                    hands=((0.25, 0.07, -0.11), (-0.22, -0.19, 0.16)))
    f6_crouch = seated(-0.30, -0.54, -0.02, z=0.43, lean=0.52, hands=reaching)
    f6_up = stance(-0.29, -0.60, -0.02, look=0.15)
    yield fall("fall_get_up", "evening", f6, ("STANDING", "FLOOR"), ((40, f6_mid),), f6_end,
               recovery=(((72, f6_end), None), ((87, f6_sit), (85, "SITTING", "FLOOR", None)),
                         ((103, f6_crouch), None), ((119, f6_up), (113, "STANDING", "FLOOR", None))))

    hidden = stance(-1.78, 1.13, 0.46, z=0.73, hands=((0.22, -0.09, 0.015), (-0.25, -0.10, 0.05)))
    yield Clip("sofa_occlusion", "sofa_occlusion", "hard", "day", 58,
               ((0, hidden), (59, replace(hidden, look=0.27, lean=0.15)), (115, hidden)), standing)
    far = stance(-1.23, 2.57, 0.30)
    yield Clip("far_side", "far_side", "hard", "evening", 56,
               ((0, far), (57, replace(far, look=0.32, hands=(LEFT_REST, (-0.19, -0.24, 0.28)))), (112, far)), standing)
