"""Runs inside Blender, without a window: puts the parts together with Blender's own tools, compares the result with what
Sky Agent computed, paints it, saves design.blend and takes a picture. Nothing in here comes from an AI: the shapes and
colours are read from a file as numbers.

    blender -b --factory-startup --python build.py -- parts.json folder
"""

import json
import math
import os
import sys

import bpy
from mathutils import Vector

given = sys.argv[sys.argv.index("--") + 1 :]
with open(given[0], encoding="utf-8") as f:
    plan = json.load(f)
folder = given[1]
report = {"version": bpy.app.version_string, "bodies": {}, "picture": False}

for thing in list(bpy.data.objects):
    bpy.data.objects.remove(thing)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 0.001  # one unit is one millimetre
scene.unit_settings.length_unit = "MILLIMETERS"


def collection(name):
    made = bpy.data.collections.new(name)
    scene.collection.children.link(made)
    return made


def solid(name, corners, faces, into):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(corners, [], faces)
    mesh.update()
    thing = bpy.data.objects.new(name, mesh)
    into.objects.link(thing)
    return thing


def paint(name, colour, material, clear=1.0):
    made = bpy.data.materials.new(name)
    made.use_nodes = True
    plain = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in plain]
    node = next((n for n in made.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    looks = {"plastic": (0, 0.35, 0), "metal": (1, 0.25, 0), "glass": (0, 0.05, 0.9), "wood": (0, 0.7, 0), "rubber": (0, 0.6, 0)}[material]
    if node:
        for field, value in (("Base Color", (*linear, 1)), ("Metallic", looks[0]), ("Roughness", looks[1]), ("Transmission Weight", looks[2]), ("Alpha", clear)):
            if field in node.inputs:  # their names change from version to version
                node.inputs[field].default_value = value
    made.diffuse_color = (*linear, clear)
    return made


def volume(thing):
    seen = thing.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = seen.to_mesh()
    mesh.calc_loop_triangles()
    total = sum(mesh.vertices[t.vertices[0]].co.dot(mesh.vertices[t.vertices[1]].co.cross(mesh.vertices[t.vertices[2]].co)) for t in mesh.loop_triangles) / 6
    seen.to_mesh_clear()
    return abs(total)


finished, tools = collection("Design"), collection("Parts")
order = []  # what the user is shown, one after the other
for body in plan["bodies"]:
    first, *rest = body["steps"]
    main = solid(body["name"], first["corners"], first["faces"], finished)
    look = paint(body["name"], body["colour"], body["material"])
    main.data.materials.append(look)
    main.color = look.diffuse_color
    order.append([main.name, "", first["name"]])
    for step in rest:
        tool = solid(step["name"], step["corners"], step["faces"], tools)
        tool.display_type = "WIRE"
        tool.hide_render = True
        tool.data.materials.append(look)
        change = main.modifiers.new(step["name"][:60], "BOOLEAN")
        change.operation = "DIFFERENCE" if step["cut"] else "UNION"
        change.object = tool
        for solver in ("MANIFOLD", "EXACT"):
            try:
                change.solver = solver
                break
            except TypeError:  # an older Blender does not have it
                continue
        order.append([main.name, change.name, step["name"]])
    bpy.context.view_layer.update()
    got = volume(main)
    if abs(got - body["volume"]) > 0.005 * body["volume"] + 0.5:  # Blender made something else of it: take the solid that was checked
        main.modifiers.clear()
        old = main.data
        checked = bpy.data.meshes.new(body["name"])
        checked.from_pydata(body["corners"], [], body["faces"])
        checked.materials.append(look)
        main.data = checked
        bpy.data.meshes.remove(old)
        order = [o for o in order if o[0] != main.name or not o[1]]
        report["bodies"][body["name"]] = [round(got, 2), round(volume(main), 2), False]
    else:
        report["bodies"][body["name"]] = [round(got, 2), round(got, 2), True]
    bevel = 0.35  # smooth round faces, sharp edges
    for face in main.data.polygons:
        face.use_smooth = True
    if hasattr(main.data, "set_sharp_from_angle"):
        main.data.set_sharp_from_angle(angle=bevel)
for held in plan["held"]:
    ghost = solid(held["name"], held["corners"], held["faces"], tools)
    ghost.data.materials.append(paint(held["name"], "#9ca3af", "plastic", 0.3))
    ghost.display_type = "WIRE"
    ghost.hide_render = True
for thing in tools.objects:
    thing.hide_set(True)
scene["sky_order"] = json.dumps(order)
note = bpy.data.texts.new("Measurements")
note.write(plan["note"])

# ---------------------------------------------------------------- the picture
low, high = Vector(plan["low"]), Vector(plan["high"])
middle, reach = (low + high) / 2, (high - low).length
eye = bpy.data.cameras.new("Camera")
eye.lens = 60
eye.clip_end = reach * 20
camera = bpy.data.objects.new("Camera", eye)
scene.collection.objects.link(camera)
around, up = math.radians(plan["look"][0]), math.radians(plan["look"][1])
way = Vector((math.sin(around) * math.cos(up), -math.cos(around) * math.cos(up), math.sin(up)))
camera.location = middle + way * reach * 2.1
camera.rotation_euler = (-way).to_track_quat("-Z", "Y").to_euler()
scene.camera = camera
side = way.cross(Vector((0, 0, 1))).normalized() if abs(way.z) < 0.99 else Vector((1, 0, 0))
for name, place, power, size in (("Key", way * 1.2 - side * 1.4 + Vector((0, 0, 1.6)), 9.0, 1.2), ("Fill", way * 1.5 + side * 1.8 + Vector((0, 0, 0.4)), 3.0, 2.0), ("Rim", -way * 1.6 + Vector((0, 0, 1.4)), 6.0, 1.0)):
    lamp = bpy.data.lights.new(name, "AREA")
    lamp.energy = power * reach * reach
    lamp.size = size * reach
    thing = bpy.data.objects.new(name, lamp)
    scene.collection.objects.link(thing)
    thing.location = middle + place * reach
    thing.rotation_euler = (middle - thing.location).to_track_quat("-Z", "Y").to_euler()
world = scene.world or bpy.data.worlds.new("World")
scene.world = world
world.use_nodes = True
back = world.node_tree.nodes.get("Background")
if back:
    back.inputs[0].default_value = (0.92, 0.93, 0.95, 1)
    back.inputs[1].default_value = 0.6
scene.render.resolution_x, scene.render.resolution_y = 1280, 960
scene.render.film_transparent = False
scene.view_settings.view_transform = "Standard"
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(folder, "design.blend"))
try:  # this way of drawing needs no graphics card
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 48
    scene.cycles.use_denoising = bool(getattr(bpy.app.build_options, "openimagedenoise", True))
    scene.render.filepath = os.path.join(folder, "picture.png")
    scene.render.image_settings.file_format = "PNG"
    bpy.ops.render.render(write_still=True)
    report["picture"] = True
except (RuntimeError, TypeError, AttributeError) as error:
    report["problem"] = str(error)[:300]
with open(os.path.join(folder, "blender.json"), "w", encoding="utf-8") as f:
    json.dump(report, f)
