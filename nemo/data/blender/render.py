"""Nemo's Blender script: one picture of a model, made headless with Cycles on the CPU.

Run by nemo/blender.py, never by hand:
    blender -b --factory-startup -t <threads> --python render.py -- <stl> <png> <size> <samples> <r,g,b>

Blender runs it inside its own Python (bpy). Nothing is fetched and nothing is saved but
the picture. The model's millimetres become Blender's metres (x 0.001): left in millimetres
a 300 mm model is 300 m long and stands past the camera's far limit, and the picture is empty.
"""
import math
import sys
import time

import bpy
from mathutils import Vector

stl, out, size, samples, colour = sys.argv[sys.argv.index("--") + 1:][:5]
r, g, b = (float(v) for v in colour.split(","))
t0 = time.time()
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.stl_import(filepath=stl)
model = bpy.context.selected_objects[0]
model.scale = (0.001, 0.001, 0.001)
bpy.context.view_layer.update()
model.data.shade_flat()     # a printed part's edges are sharp: smooth shading rounded a box's

paint = bpy.data.materials.new("filament")
paint.use_nodes = True
bsdf = paint.node_tree.nodes["Principled BSDF"]
bsdf.inputs["Base Color"].default_value = (r, g, b, 1)
bsdf.inputs["Roughness"].default_value = 0.45
model.data.materials.append(paint)

corners = [model.matrix_world @ Vector(c) for c in model.bound_box]
lo = Vector([min(c[i] for c in corners) for i in range(3)])
hi = Vector([max(c[i] for c in corners) for i in range(3)])
centre, span = (lo + hi) / 2, (hi - lo).length

bpy.ops.mesh.primitive_plane_add(size=span * 6, location=(centre.x, centre.y, lo.z))
floor = bpy.context.object
grey = bpy.data.materials.new("floor")
grey.use_nodes = True
grey.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.42, 0.42, 0.42, 1)
floor.data.materials.append(grey)

lens = bpy.data.cameras.new("camera")
lens.lens = 50
camera = bpy.data.objects.new("camera", lens)
bpy.context.scene.collection.objects.link(camera)
seen = 2 * math.atan(18 / lens.lens)                      # a 36 mm sensor's angle of view
towards = Vector((1.0, -1.3, 0.9)).normalized()           # front right, from above
camera.location = centre + towards * (span / 2) / math.sin(seen / 2) * 1.08
camera.rotation_euler = (centre - camera.location).to_track_quat("-Z", "Y").to_euler()
bpy.context.scene.camera = camera

for name, energy, turn in (("key", 3.0, (math.radians(50), 0, math.radians(30))),
                           ("fill", 0.8, (math.radians(60), 0, math.radians(-120)))):
    sun = bpy.data.lights.new(name, "SUN")
    sun.energy = energy
    sun.angle = math.radians(8)
    light = bpy.data.objects.new(name, sun)
    light.rotation_euler = turn
    bpy.context.scene.collection.objects.link(light)
sky = bpy.data.worlds.new("sky")
sky.use_nodes = True
sky.node_tree.nodes["Background"].inputs["Color"].default_value = (0.8, 0.82, 0.86, 1)
sky.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.35
bpy.context.scene.world = sky

scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = int(samples)
scene.cycles.use_denoising = True
scene.view_settings.view_transform = "Standard"         # AgX, 4.2's default, washed it out
scene.render.resolution_x = scene.render.resolution_y = int(size)
scene.render.resolution_percentage = 100
scene.render.filepath = out
scene.render.image_settings.file_format = "PNG"
t1 = time.time()
bpy.ops.render.render(write_still=True)
print(f"NEMO RENDER scene {t1 - t0:.1f} s render {time.time() - t1:.1f} s "
      f"faces {len(model.data.polygons)}")
