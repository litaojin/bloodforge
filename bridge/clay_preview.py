"""Render an existing trusted .blend as a clay snapshot and optional orbit frames."""
import argparse
import math
from pathlib import Path

import bpy
from mathutils import Vector


def aim(obj, point):
    obj.rotation_euler = (point - obj.location).to_track_quat('-Z', 'Y').to_euler()


def render(source, out, frames):
    bpy.context.preferences.filepaths.use_scripts_auto_execute = False
    bpy.ops.wm.open_mainfile(filepath=str(source.resolve()), use_scripts=False, load_ui=False)
    scene = bpy.context.scene
    meshes = [obj for obj in scene.objects if obj.type == 'MESH' and not obj.hide_render]
    if not meshes:
        raise ValueError('No visible mesh objects')
    corners = [obj.matrix_world @ Vector(point) for obj in meshes for point in obj.bound_box]
    low = Vector(tuple(min(point[i] for point in corners) for i in range(3)))
    high = Vector(tuple(max(point[i] for point in corners) for i in range(3)))
    center = (low + high) / 2
    span = (high - low).length
    if not math.isfinite(span) or span <= 0:
        raise ValueError('No finite, nonzero mesh bounds')
    out.mkdir(parents=True, exist_ok=False)
    for obj in list(scene.objects):
        if obj not in meshes:
            obj.hide_render = True
    clay = bpy.data.materials.new('Preview | white clay')
    shader = clay.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = (0.77, 0.77, 0.77, 1)
    shader.inputs['Roughness'].default_value = 0.75
    for obj in meshes:
        obj.data.materials.clear()
        obj.data.materials.append(clay)
    bpy.ops.mesh.primitive_plane_add(size=span * 200, location=(center.x, center.y, low.z - span * 0.002))
    floor = bpy.data.materials.new('Preview | neutral grey floor')
    floor_shader = floor.node_tree.nodes.get('Principled BSDF')
    floor_shader.inputs['Base Color'].default_value = (0.14, 0.16, 0.18, 1)
    floor_shader.inputs['Roughness'].default_value = 0.9
    bpy.context.object.data.materials.append(floor)
    world = bpy.data.worlds.new('Preview | studio')
    world.node_tree.nodes.get('Background').inputs['Strength'].default_value = 0.12
    scene.world = world
    camera = bpy.data.objects.new('Preview | camera', bpy.data.cameras.new('Preview | camera'))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = span * 1.28
    camera.data.clip_start = span * 0.002
    camera.data.clip_end = span * 120
    for name, xyz, power, size in (
        ('key', (1.6, -2.0, 2.6), 470, 1.5),
        ('fill', (-2.0, -0.6, 1.4), 125, 2.0),
        ('rim', (0.7, 2.1, 2.0), 290, 1.2),
    ):
        light = bpy.data.objects.new(name, bpy.data.lights.new(name, 'AREA'))
        scene.collection.objects.link(light)
        light.location = center + Vector(xyz) * span
        light.data.energy = power * span ** 2
        light.data.shape = 'DISK'
        light.data.size = size * span
        aim(light, center)
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 3
    scene.render.threads_mode = 'FIXED'
    scene.render.threads = 6
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.color_depth = '8'
    scene.render.use_file_extension = True
    scene.render.use_compositing = False
    scene.render.use_sequencer = False
    scene.view_settings.view_transform = 'AgX'

    def frame(angle, path, width, height, samples):
        camera.location = center + Vector((math.cos(angle) * 2.5, math.sin(angle) * 2.5, 1.35)) * span
        aim(camera, center - Vector((0, 0, span * 0.045)))
        scene.render.resolution_x, scene.render.resolution_y = width, height
        scene.cycles.samples = samples
        scene.render.filepath = str(path.resolve())
        bpy.ops.render.render(write_still=True)
        if not path.is_file() or path.stat().st_size < 256:
            raise RuntimeError(f'No rendered image at {path}')

    start = math.radians(-68)
    frame(start, out / 'snapshot.png', 960, 720, 24)
    if frames:
        directory = out / 'frames'
        directory.mkdir()
        for i in range(frames):
            frame(start + math.tau * i / frames, directory / f'frame_{i:04d}.png', 640, 480, 6)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='trusted native .blend file (never modified)')
    parser.add_argument('output_dir', type=Path, help='new directory for previews')
    parser.add_argument('--frames', type=int, default=0, help='orbit frame count, 0 for a snapshot only')
    args = parser.parse_args()
    if args.source.suffix.lower() != '.blend' or not args.source.is_file():
        parser.error('source must be an existing .blend')
    if not 0 <= args.frames <= 360:
        parser.error('--frames must be 0 through 360')
    render(args.source, args.output_dir, args.frames)


if __name__ == '__main__':
    main()
