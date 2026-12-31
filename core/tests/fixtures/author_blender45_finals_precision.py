"""Author a cancellation case and bake controls from reopened Blender transforms."""
from pathlib import Path
import sys

import bpy


def add_triangle(scene, name, vertices, material):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], [(0, 1, 2)])
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj


def save(out, name, compressed=False):
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out / f'{name}.blend'), compress=compressed)


def author(out):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.world = None
    scene.render.engine = 'CYCLES'
    scene.render.fps = 24
    scene.render.resolution_x, scene.render.resolution_y = 256, 160
    scene.render.resolution_percentage = 100
    scene.frame_start, scene.frame_end = 10, 12
    camera = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera'))
    scene.collection.objects.link(camera)
    camera.location.z = 50
    scene.camera = camera
    mat = bpy.data.materials.new('Red emission')
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Emission Color'].default_value = (1, 0, 0, 1)
    shader.inputs['Emission Strength'].default_value = 4
    obj = add_triangle(scene, 'Moving', [(99999992, -8, 0), (100000008, -8, 0), (100000000, 8, 0)], mat)
    obj.scale.x = 1.1
    obj.delta_scale.x = 1.3
    obj.delta_location.x = -143000000
    for frame, x in ((10, 0), (12, 16)):
        obj.location.x = x
        obj.keyframe_insert(data_path='location', index=0, frame=frame)
    adt = obj.animation_data
    bag = adt.action.layers[0].strips[0].channelbag(adt.action_slot)
    for key in bag.fcurves[0].keyframe_points:
        key.interpolation = 'LINEAR'
    scene.frame_set(10)
    for kind in ('moving', 'both'):
        if kind == 'both':
            # The combined route must use the same coefficient even with a
            # visibility track. Visibility transitions are tested separately.
            for frame in (10, 12):
                obj.keyframe_insert(data_path='hide_render', frame=frame)
            scene.frame_set(10)
        for encoding in ('raw', 'zstd'):
            save(out, f'{kind}-{encoding}', encoding == 'zstd')


def bake(out, source):
    scene = bpy.context.scene
    obj = bpy.data.objects['Moving']
    mat = obj.data.materials[0]
    vertices = []
    for frame in (10, 11, 12):
        scene.frame_set(frame)
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        assert evaluated.is_evaluated and not evaluated.hide_render
        matrix = evaluated.matrix_world
        assert matrix[0][0] != obj.scale.x * obj.delta_scale.x
        assert matrix[0][3] == (-142999984 if frame == 12 else -143000000)
        # Read Blender's evaluated binary32 affine, but do the dot and
        # cancelling addition in double before storing small baked vertices.
        # mathutils would round the large vertex product before cancellation.
        vertices.append([
            tuple(sum(float(matrix[i][j])*float(v.co[j]) for j in range(3)) + float(matrix[i][3])
                  for i in range(3)) for v in evaluated.data.vertices
        ])
    bpy.data.objects.remove(obj, do_unlink=True)
    for frame, verts in enumerate(vertices, 10):
        baked = add_triangle(scene, 'Baked', verts, mat)
        scene.frame_start = scene.frame_end = frame
        scene.frame_set(frame)
        save(out, f'{source}-baked-{frame}')
        bpy.data.objects.remove(baked, do_unlink=True)


operation, location, *args = sys.argv[sys.argv.index('--')+1:]
{'author': author, 'bake': bake}[operation](Path(location), *args)
