import math
import random

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def material(name, color, roughness=0.76, noise=0.0, emission=0.0):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    shader = nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Emission Color"].default_value = (*color, 1)
    shader.inputs["Emission Strength"].default_value = emission
    if noise:
        texture = nodes.new("ShaderNodeTexNoise")
        texture.inputs["Scale"].default_value = 95
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = noise
        bump.inputs["Distance"].default_value = 0.018
        links.new(texture.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], shader.inputs["Normal"])
    return mat


def box(name, point, size, mat, bevel=0.015):
    bpy.ops.mesh.primitive_cube_add(size=1, location=point)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    if bevel:
        rounding = obj.modifiers.new("Rounded edges", "BEVEL")
        rounding.width = bevel
        rounding.segments = 3
        obj.modifiers.new("Face normals", "WEIGHTED_NORMAL")
    return obj


def cylinder(name, point, radius, height, mat, top=None, bottom=None):
    if top is None:
        bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=radius, depth=height, location=point)
    else:
        bpy.ops.mesh.primitive_cone_add(vertices=32, radius1=bottom, radius2=top, depth=height, location=point)
    obj = bpy.context.object
    obj.name = name
    obj.data.materials.append(mat)
    for face in obj.data.polygons:
        face.use_smooth = len(face.vertices) == 4
    return obj


def aim(obj, target):
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def light(name, point, target, energy, size, color):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = energy
    data.shape = "DISK"
    data.size = size
    data.color = color
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.location = point
    aim(obj, target)
    return obj


def mug(ceramic, inside):
    # A revolved section leaves a real opening and floor in the cup.
    x, y, bottom = 1.75, -1.24, 0.735
    rings = [(0.001, 0), (0.037, 0), (0.042, 0.065), (0.042, 0.074), (0.036, 0.074),
             (0.033, 0.011), (0.001, 0.011)]
    sides = 24
    points = [(r * math.cos(a * math.tau / sides), r * math.sin(a * math.tau / sides), z)
              for r, z in rings for a in range(sides)]
    faces = [(i * sides + j, i * sides + (j + 1) % sides, (i + 1) * sides + (j + 1) % sides,
              (i + 1) * sides + j) for i in range(len(rings) - 1) for j in range(sides)]
    mesh = bpy.data.meshes.new("Mug shell")
    mesh.from_pydata(points, [], faces)
    cup = bpy.data.objects.new("Ceramic mug", mesh)
    bpy.context.collection.objects.link(cup)
    cup.location = (x, y, bottom)
    cup.data.materials.append(ceramic)
    cup.data.materials.append(inside)
    for face in mesh.polygons:
        face.use_smooth = True
        face.material_index = int(face.index >= sides * 4)
    bpy.ops.mesh.primitive_torus_add(major_segments=24, minor_segments=8, major_radius=0.022, minor_radius=0.005)
    handle = bpy.context.object
    handle.name = "Mug handle"
    handle.parent = cup
    handle.location = (0, -0.046, 0.040)
    handle.rotation_euler.y = math.pi / 2
    handle.data.materials.append(ceramic)
    return cup


class Room:
    def __init__(self):
        self.scene = bpy.context.scene
        wall = material("Warm plaster", (0.69, 0.63, 0.53))
        accent = material("Sage plaster", (0.45, 0.52, 0.46))
        trim = material("Painted trim", (0.78, 0.75, 0.66))
        oak = material("Oak", (0.33, 0.18, 0.085), noise=0.16)
        walnut = material("Walnut", (0.21, 0.105, 0.055), noise=0.14)
        steel = material("Dark steel", (0.065, 0.075, 0.07), 0.32)
        linen = material("Rust linen", (0.36, 0.128, 0.057), noise=0.24)
        linen_dark = material("Rust seams", (0.26, 0.086, 0.041), noise=0.18)
        cream = material("Cream linen", (0.74, 0.63, 0.49), noise=0.24)
        cover = material("Blue quilt", (0.16, 0.275, 0.31), noise=0.22)
        moss = material("Green pillow", (0.21, 0.29, 0.14), noise=0.22)
        rug = material("Wool rug", (0.45, 0.34, 0.23), noise=0.32)
        stripe = material("Wool border", (0.23, 0.17, 0.11), noise=0.26)
        pane = material("Opaque sky", (0.47, 0.62, 0.70), 0.50, emission=0.5)
        shade = material("Lamp shade", (0.82, 0.58, 0.31))
        clay = material("Yellow crockery", (0.73, 0.40, 0.087), 0.35)

        box("Floor base", (0, -0.76, -0.078), (8.5, 7.94, 0.10), walnut, 0)
        box("Rear wall", (0, 3.05, 2.18), (8.5, 0.15, 4.45), wall, 0)
        box("Side wall", (-3.55, -0.79, 2.18), (0.15, 7.62, 4.45), accent, 0)
        box("Rear baseboard", (0, 2.942, 0.055), (7.02, 0.05, 0.11), trim, 0.006)
        box("Side baseboard", (-3.45, -0.10, 0.055), (0.05, 6.2, 0.11), trim, 0.006)
        palette = [material(f"Floor oak {i}", (0.31 + i * 0.027, 0.175 + i * 0.014, 0.094 + i * 0.006)) for i in range(5)]
        rng = random.Random(47)
        # One mesh keeps all plank seams without a draw call per plank.
        points, faces, indices = [], [], []
        for row in range(35):
            y = -4.88 + row * 0.226
            breaks = [-3.45] + [j * 2.15 - 3.48 + (row % 3) * 0.39 for j in range(4)
                                if -3.37 < j * 2.15 - 3.48 + (row % 3) * 0.39 < 4.18] + [4.22]
            for left, right in zip(breaks, breaks[1:]):
                a = len(points)
                points.extend([(left, y, 0), (right - 0.003, y, 0),
                               (right - 0.003, y + 0.223, 0), (left, y + 0.223, 0)])
                faces.append((a, a + 1, a + 2, a + 3))
                indices.append(rng.randrange(len(palette)))
        floor = bpy.data.meshes.new("Plank floor")
        floor.from_pydata(points, [], faces)
        floor_obj = bpy.data.objects.new("Plank floor", floor)
        bpy.context.collection.objects.link(floor_obj)
        for mat in palette:
            floor.materials.append(mat)
        for poly, index in zip(floor.polygons, indices):
            poly.material_index = index
        box("Rug", (-0.64, -0.52, 0.010), (3.56, 2.77, 0.024), rug, 0.011)
        for x in (-2.30, 1.02):
            box("Rug border", (x, -0.52, 0.024), (0.035, 2.55, 0.004), stripe, 0)
        for y in (-1.79, 0.75):
            box("Rug border", (-0.64, y, 0.024), (3.35, 0.035, 0.004), stripe, 0)

        self.occluders = []

        def furniture(name, point, size, mat, bevel=0.025):
            obj = box(name, point, size, mat, bevel)
            self.occluders.append(obj)
            return obj

        # Sofa faces the camera. The gap behind it is the occlusion lane.
        furniture("Sofa base", (-1.62, 0.59, 0.27), (2.39, 0.88, 0.26), linen_dark, 0.08)
        furniture("Sofa back", (-1.62, 0.96, 0.61), (2.38, 0.24, 0.85), linen, 0.09)
        for x in (-2.71, -0.53):
            furniture("Sofa arm", (x, 0.57, 0.54), (0.21, 0.88, 0.37), linen, 0.061)
            for y in (0.27, 0.85):
                box("Sofa foot", (x, y, 0.08), (0.12, 0.12, 0.16), walnut, 0.016)
        for x in (-2.24, -1.62, -1.00):
            furniture("Seat cushion", (x, 0.51, 0.432), (0.60, 0.69, 0.15), linen, 0.067)
        pillow = box("Sofa pillow", (-2.36, 0.73, 0.69), (0.42, 0.15, 0.40), moss, 0.065)
        pillow.rotation_euler.x = -0.23

        furniture("Bed base", (1.48, 1.48, 0.24), (1.52, 2.16, 0.34), oak, 0.05)
        furniture("Bed mattress", (1.48, 1.48, 0.47), (1.47, 2.12, 0.24), cream, 0.07)
        furniture("Headboard", (1.48, 2.58, 0.60), (1.63, 0.15, 1.17), walnut, 0.04)
        box("Bed quilt", (1.48, 1.22, 0.59), (1.47, 1.56, 0.07), cover, 0.035)
        box("Quilt hem", (1.48, 0.49, 0.595), (1.45, 0.07, 0.025), cream, 0.009)
        for x in (1.12, 1.84):
            box("Bed pillow", (x, 2.22, 0.64), (0.59, 0.42, 0.15), cream, 0.07)

        furniture("Table top", (2.09, -1.24, 0.702), (1.18, 0.83, 0.06), oak, 0.055)
        for x in (1.68, 2.50):
            for y in (-1.54, -0.94):
                box("Table leg", (x, y, 0.33), (0.065, 0.065, 0.66), walnut)
        self.chair(1.26, -1.24, math.pi / 2, walnut, moss, furniture)
        self.chair(-1.91, -0.90, 0.22, oak, cream, furniture)
        self.cup = mug(clay, cream)
        self.cup_rest = self.cup.location.copy()
        self.book = box("Paperback", (-0.48, -0.90, 0.038), (0.17, 0.23, 0.025), cover, 0.005)
        self.book_rest = self.book.location.copy()

        box("Window frame", (-1.64, 2.95, 1.94), (2.05, 0.072, 1.20), trim, 0.025)
        box("Window glass", (-1.64, 2.90, 1.94), (1.89, 0.015, 1.05), pane, 0.004)
        box("Window upright", (-1.64, 2.88, 1.94), (0.052, 0.055, 1.08), trim, 0.007)
        box("Window sill", (-1.64, 2.84, 1.34), (2.14, 0.24, 0.095), trim, 0.018)
        for x, z, tile, w in [(0.30, 2.11, cover, 0.45), (0.89, 2.06, moss, 0.36), (1.39, 2.11, linen, 0.36)]:
            box("Picture frame", (x, 2.939, z), (w + 0.08, 0.05, 0.53), walnut, 0.015)
            box("Picture print", (x, 2.903, z), (w, 0.02, 0.44), trim, 0.002)
            box("Picture colour", (x, 2.887, z), (w * 0.66, 0.01, 0.31), tile, 0.002)
        lamp_x, lamp_y = -2.99, 1.21
        cylinder("Lamp base", (lamp_x, lamp_y, 0.032), 0.20, 0.064, steel)
        cylinder("Lamp stand", (lamp_x, lamp_y, 0.78), 0.023, 1.47, steel)
        cylinder("Lamp shade", (lamp_x, lamp_y, 1.53), 0, 0.34, shade, top=0.15, bottom=0.23)
        self.window_material = pane.node_tree.nodes.get("Principled BSDF")
        self.shade_material = shade.node_tree.nodes.get("Principled BSDF")
        day = light("Window daylight", (-1.65, 2.73, 2.61), (-0.7, -0.8, 0), 820, 2.7, (0.77, 0.87, 1.0))
        fill = light("Ceiling bounce", (1.3, -1.8, 3.55), (-0.2, 0.6, 0.5), 640, 4.5, (1, 0.94, 0.84))
        warm = light("Lamp pool", (lamp_x + 0.08, lamp_y - 0.14, 1.33), (-0.6, -0.30, 0.05), 135, 1.05, (1, 0.67, 0.36))
        self.lights = (day, fill, warm)

        cam = bpy.data.cameras.new("Corner camera")
        self.camera = bpy.data.objects.new("Corner camera", cam)
        bpy.context.collection.objects.link(self.camera)
        self.camera.location = (3.52, -4.9, 3.15)
        self.camera.data.lens = 31.5
        self.camera.data.sensor_fit = "HORIZONTAL"
        aim(self.camera, (-0.31, 0.34, 0.80))
        self.scene.camera = self.camera
        bpy.context.view_layer.update()
        points, polys = [], []
        for obj in self.occluders:
            start = len(points)
            points.extend(obj.matrix_world @ vertex.co for vertex in obj.data.vertices)
            polys.extend(tuple(start + index for index in face.vertices) for face in obj.data.polygons)
        self.obstructions = BVHTree.FromPolygons(points, polys)

    @staticmethod
    def chair(x, y, yaw, timber, upholstery, furniture):
        def part(name, local_x, local_y, z, size, mat):
            point = (x + math.cos(yaw) * local_x - math.sin(yaw) * local_y,
                     y + math.sin(yaw) * local_x + math.cos(yaw) * local_y, z)
            obj = furniture(name, point, size, mat)
            obj.rotation_euler.z = yaw
        part("Chair seat", 0, 0, 0.422, (0.53, 0.51, 0.095), upholstery)
        part("Chair back", 0, 0.212, 0.73, (0.53, 0.075, 0.45), upholstery)
        for dx in (-0.205, 0.205):
            for dy in (-0.189, 0.19):
                part("Chair leg", dx, dy, 0.207, (0.045, 0.045, 0.414), timber)

    def lighting(self, setup):
        evening = setup == "evening"
        powers = (24, 285, 252) if evening else (820, 640, 0)
        for source, energy in zip(self.lights, powers):
            source.data.energy = energy
        self.lights[1].data.color = (1, 0.77, 0.54) if evening else (1, 0.94, 0.84)
        self.window_material.inputs["Emission Strength"].default_value = 0.025 if evening else 0.55
        self.window_material.inputs["Base Color"].default_value = (0.075, 0.11, 0.17, 1) if evening else (0.47, 0.62, 0.70, 1)
        self.shade_material.inputs["Emission Strength"].default_value = 0.62 if evening else 0

    def blocked(self, position):
        ray = position - self.camera.location
        return self.obstructions.ray_cast(self.camera.location, ray.normalized(), max(0, ray.length - 0.055))[0] is not None
