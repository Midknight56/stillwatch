from collections import defaultdict
import json
from math import sqrt

import bpy
from mathutils import Matrix, Quaternion, Vector


def read_obj(path):
    vertices, uv, faces = [], [], []
    group = ""
    for line in path.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if not fields:
            continue
        kind, *values = fields
        if kind == "v":
            vertices.append(Vector(tuple(map(float, values))))
        elif kind == "vt":
            uv.append(tuple(map(float, values[:2])))
        elif kind == "g":
            group = values[0]
        elif kind == "f":
            corners = [tuple(int(value) - 1 for value in corner.split("/")[:2]) for corner in values]
            faces.append((group, corners))
    return vertices, uv, faces


def fit_proxy(path, base):
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    scale = Vector((1.0, 1.0, 1.0))
    mappings, hidden = [], set()
    section = None
    for line in lines:
        fields = line.split()
        if not fields or fields[0].startswith("#"):
            continue
        key, *values = fields
        if key in {"x_scale", "y_scale", "z_scale"}:
            axis = "xyz".index(key[0])
            a, b, reference = values
            scale[axis] = abs(base[int(a)][axis] - base[int(b)][axis]) / float(reference)
        elif key in {"verts", "delete_verts"}:
            section = key
        elif section == "verts" and len(fields) in {1, 9}:
            if len(fields) == 1:
                mappings.append(([(int(key), 1.0)], Vector((0, 0, 0))))
            else:
                refs = list(zip(map(int, fields[:3]), map(float, fields[3:6])))
                delta = Vector(tuple(float(d) * s for d, s in zip(fields[6:], scale)))
                mappings.append((refs, delta))
        elif section == "delete_verts":
            pending = iter(fields)
            for item in pending:
                if item == "-":
                    stop = int(next(pending))
                    hidden.update(range(start, stop + 1))
                else:
                    start = int(item)
                    hidden.add(start)
    vertices = [sum((base[index] * weight for index, weight in refs), delta) for refs, delta in mappings]
    return vertices, mappings, hidden


def surface(name, texture, alpha=False):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    graph = mat.node_tree
    shader = graph.nodes.get("Principled BSDF")
    shader.inputs["Roughness"].default_value = 0.73
    image = graph.nodes.new("ShaderNodeTexImage")
    image.image = bpy.data.images.load(str(texture), check_existing=True)
    graph.links.new(image.outputs["Color"], shader.inputs["Base Color"])
    if alpha:
        graph.links.new(image.outputs["Alpha"], shader.inputs["Alpha"])
    return mat


def to_scene(raw):
    return raw.x * 0.1, -raw.z * 0.1, raw.y * 0.1


def make_mesh(name, vertices, uv, faces, rig, mat, weights, mapping=None):
    used = sorted({index for _, corners in faces for index, _ in corners})
    compact = {source: dest for dest, source in enumerate(used)}
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([to_scene(vertices[i]) for i in used], [], [
        tuple(compact[i] for i, _ in corners) for _, corners in faces
    ])
    mesh.update()
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly, (_, corners) in zip(mesh.polygons, faces):
        poly.use_smooth = True
        for loop, (_, coord) in zip(poly.loop_indices, corners):
            uv_layer.data[loop].uv = uv[coord]
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    obj.parent = rig
    modifier = obj.modifiers.new("Skeleton", "ARMATURE")
    modifier.object = rig
    modifier.use_deform_preserve_volume = True
    groups = {bone.name: obj.vertex_groups.new(name=bone.name) for bone in rig.data.bones}
    for source, dest in compact.items():
        blend = defaultdict(float)
        refs = mapping[source][0] if mapping is not None else [(source, 1.0)]
        for original, influence in refs:
            for bone, weight in weights[original]:
                blend[bone] += influence * weight
        valid = {bone: weight for bone, weight in blend.items() if weight > 0.001}
        total = sum(valid.values())
        if not total:
            raise ValueError(f"Unweighted point {source} on {name}")
        for bone, weight in valid.items():
            groups[bone].add([dest], weight / total, "REPLACE")
    return obj


class Person:
    def __init__(self, assets):
        self.rig = self.make_rig(assets)
        weights = defaultdict(list)
        for bone, entries in json.loads((assets / "weights.default.json").read_text())["weights"].items():
            for index, weight in entries:
                weights[index].append((bone, weight))
        base, uv, faces = read_obj(assets / "base.obj")
        proxies = [
            ("Everyday clothes", "clothes/male_casualsuit03/male_casualsuit03", "clothes/male_casualsuit03/male_casualsuit03_diffuse.png", False),
            ("Hair", "hair/short03/short03", "hair/short03/short03_diffuse.png", True),
            ("Eyes", "eyes/low-poly/low-poly", "eyes/materials/brown_eye.png", False),
        ]
        hidden = set()
        for name, stem, texture, alpha in proxies:
            vertices, mapping, deleted = fit_proxy(assets / f"{stem}.mhclo", base)
            original, coords, polygons = read_obj(assets / f"{stem}.obj")
            if len(original) != len(vertices):
                raise ValueError(f"Proxy point count does not match for {name}")
            hidden.update(deleted)
            make_mesh(name, vertices, coords, polygons, self.rig, surface(name, assets / texture, alpha), weights, mapping)
        skin = surface("Skin", assets / "skins/young_asian_male/young_lightskinned_male_diffuse3.png")
        exposed = [(group, corners) for group, corners in faces if group == "body" and not all(
            index in hidden for index, _ in corners
        )]
        make_mesh("Body", base, uv, exposed, self.rig, skin, weights)
        nose = max((v for v in base[:13380] if abs(v.x) < 0.15 and 6.9 < v.y < 7.45), key=lambda v: v.z)
        self.face = {"nose": Vector(to_scene(nose)), "left_ear": Vector((0.081, -0.042, 0.725)),
                     "right_ear": Vector((-0.081, -0.042, 0.725))}
        self.rest = {bone.name: bone.matrix_local.copy() for bone in self.rig.data.bones}
        self.inverse_rest = {name: matrix.inverted() for name, matrix in self.rest.items()}
        self.pose_cache = {}

    @staticmethod
    def make_rig(assets):
        data = json.loads((assets / "rig.default.json").read_text())
        armature = bpy.data.armatures.new("Skeleton")
        rig = bpy.data.objects.new("Resident", armature)
        bpy.context.collection.objects.link(rig)
        bpy.context.view_layer.objects.active = rig
        rig.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        for name, value in data.items():
            bone = armature.edit_bones.new(name)
            bone.head = value["head"]["default_position"]
            bone.tail = value["tail"]["default_position"]
            bone.roll = value["roll"]
        for name, value in data.items():
            if value["parent"]:
                armature.edit_bones[name].parent = armature.edit_bones[value["parent"]]
        bpy.ops.object.mode_set(mode="OBJECT")
        rig.select_set(False)
        for bone in rig.pose.bones:
            bone.rotation_mode = "QUATERNION"
        return rig

    def matrix(self, name):
        if name not in self.pose_cache:
            bone = self.rig.pose.bones[name]
            base = self.rest[name]
            if bone.parent:
                parent = bone.parent.name
                base = self.matrix(parent) @ self.inverse_rest[parent] @ base
            self.pose_cache[name] = base @ bone.rotation_quaternion.to_matrix().to_4x4()
        return self.pose_cache[name]

    def head(self, name):
        return self.matrix(name).translation

    def rotate(self, name, delta):
        current = self.matrix(name).to_quaternion()
        bone = self.rig.pose.bones[name]
        bone.rotation_quaternion = bone.rotation_quaternion @ current.inverted() @ delta @ current
        self.pose_cache.pop(name)

    def aim(self, name, rest_tip, target):
        matrix = self.matrix(name)
        base = matrix.translation
        actual = matrix @ self.inverse_rest[name] @ self.rest[rest_tip].translation
        self.rotate(name, (actual - base).rotation_difference(target - base))

    def limb(self, upper, lower, end, desired, bend):
        start = self.head(upper)
        first = (self.rest[lower].translation - self.rest[upper].translation).length
        second = (self.rest[end].translation - self.rest[lower].translation).length
        offset = desired - start
        distance = min(max(offset.length, abs(first - second) + 0.001), first + second - 0.001)
        direction = offset.normalized()
        line = (first * first + distance * distance - second * second) / (2 * distance)
        bend = (bend - direction * bend.dot(direction)).normalized()
        knee = start + direction * line + bend * sqrt(max(0.0, first * first - line * line))
        self.aim(upper, lower, knee)
        self.aim(lower, end, start + direction * distance)

    def pose(self, motion):
        self.pose_cache.clear()
        for bone in self.rig.pose.bones:
            bone.rotation_quaternion = (1, 0, 0, 0)
        yaw = Quaternion((0, 0, 1), motion.yaw)
        pitch = Quaternion((1, 0, 0), motion.pitch)
        roll = Quaternion((0, 1, 0), motion.roll)
        self.world = Matrix.Translation(motion.origin) @ (yaw @ pitch @ roll).to_matrix().to_4x4()
        self.rig.matrix_world = self.world
        for name, share in (("spine05", 0.24), ("spine03", 0.43), ("spine01", 0.33)):
            self.rotate(name, Quaternion((1, 0, 0), motion.lean * share))
        self.rotate("head", Quaternion((0, 0, 1), motion.look) @ Quaternion((1, 0, 0), motion.nod))
        for side, sign, ankle, wrist in zip("LR", (1, -1), motion.feet, motion.hands):
            self.limb(f"upperleg01.{side}", f"lowerleg01.{side}", f"foot.{side}", Vector(ankle), Vector((0, -1, 0)))
            foot = f"foot.{side}"
            toe = f"toe1-1.{side}"
            if toe in self.rest:
                flat = self.rest[toe].translation - self.rest[foot].translation
                self.aim(foot, toe, self.head(foot) + flat)
            self.limb(f"upperarm01.{side}", f"lowerarm01.{side}", f"wrist.{side}", Vector(wrist), Vector((sign * 0.55, 0.62, -0.07)))

    def joint_positions(self):
        head_transform = self.matrix("head") @ self.inverse_rest["head"]
        face = [head_transform @ self.face["nose"], self.head("eye.L"), self.head("eye.R"),
                head_transform @ self.face["left_ear"], head_transform @ self.face["right_ear"]]
        bones = ["upperarm01", "lowerarm01", "wrist", "upperleg01", "lowerleg01", "foot"]
        body = [self.head(f"{bone}.{side}") for bone in bones for side in "LR"]
        return [self.world @ point for point in face + body]
