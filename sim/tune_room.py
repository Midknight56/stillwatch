# SPDX-License-Identifier: Apache-2.0

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


class TuneRoom:
    def __init__(self, room):
        self.room = room
        self.chairs = {"slide": [], "table": []}
        for obj in room.occluders:
            if obj.name.startswith("Chair "):
                group = "slide" if obj.location.x < 0 else "table"
                self.chairs[group].append(obj)
        self.table = [obj for obj in bpy.context.scene.objects if obj.name.startswith("Table ")]
        self.original = {obj: obj.matrix_world.copy() for obj in
                         [*self.table, *self.chairs["slide"], *self.chairs["table"]]}
        self.cup = room.cup_rest.copy()
        self.book = room.book_rest.copy()

    def set_take(self, take):
        room = self.room
        layout = take.layout
        table_layout = layout in {"table", "table_open"}
        moved = self.chairs["slide"] if layout == "slide" else []
        if table_layout:
            moved = [*self.table, *self.chairs["table"]]
        for obj, matrix in self.original.items():
            obj.matrix_world = matrix
            obj.hide_render = layout == "table_open" and obj in self.chairs["table"]
            if obj in moved:
                obj.location = take.position(matrix.translation)
                obj.rotation_euler.z += take.turn
        room.cup_rest = Vector(take.position(self.cup)) if table_layout else self.cup.copy()
        room.book_rest = Vector(take.position(self.book)) if layout == "book" else self.book.copy()
        bpy.context.view_layer.update()
        points, faces = [], []
        for obj in room.occluders:
            if obj.hide_render:
                continue
            start = len(points)
            points.extend(obj.matrix_world @ vertex.co for vertex in obj.data.vertices)
            faces.extend(tuple(start + index for index in face.vertices) for face in obj.data.polygons)
        room.obstructions = BVHTree.FromPolygons(points, faces)
