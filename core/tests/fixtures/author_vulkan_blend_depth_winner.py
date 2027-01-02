"""Save and reopen opposite-wound triangles at controlled D32 separations."""
import json
from pathlib import Path
import sys

import bpy


out = Path(sys.argv[-1])
for name, metric, delta_z, reverse in (
    ('equal-first', True, 0., False),
    ('equal-reverse', True, 0., True),
    ('near-metric', True, 1.3e-7, False),
    ('near-unitless', False, 1.3e-7, False),
):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    scene = bpy.context.scene
    scene.render.resolution_x = scene.render.resolution_y = 64
    scene.render.resolution_percentage = 100
    scene.frame_start = scene.frame_end = 1
    scene.unit_settings.scale_length = .375
    scene.unit_settings.system = 'METRIC' if metric else 'NONE'
    data = bpy.data.cameras.new('camera')
    data.lens = 18
    data.clip_start = 1
    data.clip_end = 10
    scene.camera = bpy.data.objects.new('camera', data)
    scene.collection.objects.link(scene.camera)
    faces = [('Back plus', 0., (0, 1, 2)), ('Front minus', delta_z, (0, 2, 1))]
    if reverse:
        faces.reverse()
    for label, z, face in faces:
        mesh = bpy.data.meshes.new(label)
        mesh.from_pydata([(-1, -1, z), (1, -1, z), (0, 1, z)], [], [face])
        obj = bpy.data.objects.new(label, mesh)
        obj.location.z = -3
        scene.collection.objects.link(obj)
    saves = [(out / f'{name}-{enc}.blend', enc == 'zstd') for enc in ('raw', 'zstd')]
    for path, compress in saves:
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=compress)
    for path, _ in saves:
        bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False, load_ui=False)
        scene = bpy.context.scene
        saved = dict(unit=scene.unit_settings.system, scale=scene.unit_settings.scale_length,
                     faces=[dict(name=o.name, origin=float(o.location.z), vertex_z=float(o.data.vertices[0].co.z),
                                 winding=list(o.data.polygons[0].vertices))
                            for o in scene.collection.objects if o.type == 'MESH'])
        path.with_suffix('.json').write_text(json.dumps(saved))
