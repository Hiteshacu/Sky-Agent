"""Runs inside Blender with a window: shows how the design is put together, part by part, and then turns around it once.
The design is finished and checked before; this only switches its parts on, one after the other.

    blender design.blend --python show.py
"""

import json
import math

import bpy
from mathutils import Quaternion

order = json.loads(bpy.context.scene.get("sky_order", "[]"))
PAUSE = max(0.25, min(0.9, 14 / max(1, len(order))))
state = {"at": -1, "turn": 0}


def views():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                yield window, area, next(r for r in area.regions if r.type == "WINDOW"), area.spaces.active


def say(text):
    for window in bpy.context.window_manager.windows:
        window.workspace.status_text_set(text)


def begin():
    for main, change, _ in order:
        thing = bpy.data.objects.get(main)
        if thing is None:
            continue
        if change:
            thing.modifiers[change].show_viewport = False
        else:
            thing.hide_viewport = True
    for window, area, region, space in views():
        space.shading.type = "SOLID"
        space.shading.color_type = "MATERIAL"
        space.shading.show_cavity = True
        space.overlay.show_extras = False
        space.clip_end = 100000
        eye = bpy.context.scene.camera
        if eye:
            space.region_3d.view_perspective = "PERSP"
            space.region_3d.view_rotation = eye.rotation_euler.to_quaternion()
    for main, change, _ in order:  # the whole size is known from the start, so that the view does not jump
        thing = bpy.data.objects.get(main)
        if thing and not change:
            thing.hide_viewport = False
            thing.select_set(True)
    for window, area, region, space in views():
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.view3d.view_selected()
    for main, change, _ in order:
        thing = bpy.data.objects.get(main)
        if thing and not change:
            thing.select_set(False)
            thing.hide_viewport = True


def go():
    if state["at"] < 0:
        begin()
        state["at"] = 0
        return PAUSE
    if state["at"] < len(order):
        main, change, name = order[state["at"]]
        thing = bpy.data.objects.get(main)
        if thing is not None:
            if change:
                thing.modifiers[change].show_viewport = True
            else:
                thing.hide_viewport = False
        state["at"] += 1
        say(f"Sky Agent: {state['at']} of {len(order)}: {name}")
        return PAUSE
    if state["turn"] < 72:
        state["turn"] += 1
        for _, area, _, space in views():
            space.region_3d.view_rotation = Quaternion((0, 0, 1), math.radians(5)) @ space.region_3d.view_rotation
            area.tag_redraw()
        return 0.05
    for _, area, _, space in views():
        space.shading.type = "MATERIAL"
    say(None)
    return None


bpy.app.timers.register(go, first_interval=0.8)
