"""Author Blender 4.5 finals fixtures, or independently reopen a saved fixture."""
import json
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view


def author(out):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.render.fps = 24
    scene.render.resolution_x, scene.render.resolution_y = 160, 96
    scene.render.resolution_percentage = 100
    scene.frame_start, scene.frame_end = 10, 15
    scene.world = None
    bpy.context.preferences.filepaths.save_version = 0

    def camera(name, x, f):
        data = bpy.data.cameras.new(name)
        data.lens = f
        data.shift_x = .06
        data.shift_y = -.04
        data.dof.use_dof = False
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        obj.location = (x, 0, 6)
        return obj

    a, b = camera('Moving', 0, 38), camera('Cut', -1.65, 34)
    for frame, x, roll, lens in ((10, -2.6, 0, 38), (12, .5, 0, 38),
                                 (13, .5, 0, 57), (14, .5, .32, 57)):
        a.location.x = x
        a.rotation_euler.z = roll
        a.data.lens = lens
        a.keyframe_insert(data_path='location', index=0, frame=frame)
        a.keyframe_insert(data_path='rotation_euler', index=2, frame=frame)
        a.data.keyframe_insert(data_path='lens', frame=frame)
    for frame, cam in ((10, a), (15, b)):
        scene.timeline_markers.new(cam.name, frame=frame).camera = cam
    scene.camera = a

    mesh = bpy.data.meshes.new('Marker')
    mesh.from_pydata([(-.9, -.55, 0), (.7, -.55, 0), (.15, .95, 0)], [], [(0, 1, 2)])
    marker = bpy.data.objects.new('Marker', mesh)
    scene.collection.objects.link(marker)
    mat = bpy.data.materials.new('HDR swatch')
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Emission Color'].default_value = (.75, .25, .125, 1)
    shader.inputs['Emission Strength'].default_value = 4
    mesh.materials.append(mat)

    # Render-disabled collections may still have members in the saved Base list.
    hidden = bpy.data.collections.new('Disabled collection')
    scene.collection.children.link(hidden)
    hidden.hide_render = True
    occluder = marker.copy()
    occluder.name = 'Excluded foreground'
    occluder.location = (0, 0, 2)
    occluder.scale = (4, 4, 1)
    hidden.objects.link(occluder)
    scene.frame_set(10)

    def save(name, compressed=False):
        bpy.ops.wm.save_as_mainfile(filepath=str(out / f'{name}.blend'), compress=compressed)

    save('raw')
    save('zstd', True)
    parent = bpy.data.objects.new('Nonuniform camera parent', None)
    scene.collection.objects.link(parent)
    parent.scale = (2, 1, 1)
    a.parent = parent
    save('shear-camera')
    a.parent = None
    bpy.data.objects.remove(parent, do_unlink=True)
    modifier = marker.modifiers.new('Unsupported deform', 'SUBSURF')
    save('modifier')
    marker.modifiers.remove(modifier)
    marker.shape_key_add(name='Basis')
    marker.shape_key_add(name='Unsupported shape')
    save('shape')
    marker.shape_key_clear()
    marker.hide_render = False
    marker.keyframe_insert(data_path='hide_render', frame=11)
    marker.hide_render = True
    marker.keyframe_insert(data_path='hide_render', frame=12)
    scene.frame_set(12)
    save('visibility')
    scene.collection.objects.unlink(marker)
    hidden.objects.link(marker)
    witness = occluder.copy()
    scene.collection.objects.link(witness)
    save('excluded-visibility')
    bpy.data.objects.remove(witness, do_unlink=True)
    hidden.objects.unlink(marker)
    scene.collection.objects.link(marker)
    marker.animation_data_clear()
    marker.hide_render = False
    marker.rotation_euler.z = .13
    marker.scale = (1.2, .85, 1)
    marker.location.y = .12
    marker.delta_location = (.15, .12, 0)
    for frame, x in ((10, -1.65), (12, .15), (14, -.65), (15, -1.35)):
        marker.location.x = x
        marker.keyframe_insert(data_path='location', index=0, frame=frame)
    curves = marker.animation_data.action.layers[0].strips[0].channelbag(marker.animation_data.action_slot).fcurves
    for key, interpolation in zip(curves[0].keyframe_points, ('LINEAR', 'BEZIER', 'CONSTANT', 'CONSTANT'), strict=True):
        key.interpolation = interpolation
    front_mesh = bpy.data.meshes.new('Foreground')
    front_mesh.from_pydata([(-.62, -.51, 1), (.48, -.51, 1), (-.10, .45, 1)], [], [(0, 1, 2)])
    front = bpy.data.objects.new('Foreground', front_mesh)
    scene.collection.objects.link(front)
    front_mat = mat.copy()
    # Disjoint channels isolate primary hits from a possible blue bounce off
    # the nearer triangle. The nearer triangle cannot bounce back to the far one.
    shader.inputs['Emission Color'].default_value = (.75, .25, 0, 1)
    front_mat.node_tree.nodes.get('Principled BSDF').inputs['Emission Color'].default_value = (0, 0, 1, 1)
    front_mesh.materials.append(front_mat)
    scene.frame_set(10)
    save('translation')
    save('translation-zstd', True)
    marker.rotation_euler.z = .2
    marker.keyframe_insert(data_path='rotation_euler', index=2, frame=12)
    save('rotation')
    marker.animation_data.action.layers[0].strips[0].channelbag(marker.animation_data.action_slot).fcurves.remove(curves[-1])
    parent = bpy.data.objects.new('Mesh parent', None)
    scene.collection.objects.link(parent)
    marker.parent = parent
    save('parented-translation')
    marker.parent = None
    marker.modifiers.new('Moving deform', 'SUBSURF')
    save('modified-translation')

    # Reopen the moving-mesh control so the only differences in these saves
    # are the camera cuts, transforms or clip plane.
    for kind in ('far-limit', 'far-cut', 'position-cut', 'off-shot-shear'):
        bpy.ops.wm.open_mainfile(filepath=str(out / 'translation.blend'))
        scene = bpy.context.scene
        a, b = bpy.data.objects['Moving'], bpy.data.objects['Cut']
        if kind == 'off-shot-shear':
            parent = bpy.data.objects.new('Nonuniform camera parent', None)
            scene.collection.objects.link(parent)
            parent.scale = (2, 1, 1)
            a.parent = parent
            for frame, roll in ((14, 0), (15, .32)):
                a.rotation_euler.z = roll
                a.keyframe_insert(data_path='rotation_euler', index=2, frame=frame)
        else:
            # With window 11..15 the probe renders 11, 13, 15, never 12.
            scene.timeline_markers['Cut'].frame = 12
            scene.timeline_markers.new('Back to Moving', frame=13).camera = a
            if kind == 'position-cut':
                b.location.x = 2e13
            else:
                # The two binary32 clip_end values that bracket the native
                # binary64 limit (1e13 is not exactly representable in SDNA).
                b.data.clip_end = 9999999827968 if kind == 'far-limit' else 10000000876544
        scene.frame_set(10)
        save(kind)

    for kind, zero in (('off-shot-zero', 15), ('active-zero', 12)):
        bpy.ops.wm.open_mainfile(filepath=str(out / 'translation.blend'))
        scene = bpy.context.scene
        moving = bpy.data.objects['Moving']
        for frame in sorted({10, zero - 1, zero, min(zero + 1, 15)}):
            moving.scale.x = 0 if frame == zero else 1
            moving.keyframe_insert(data_path='scale', index=0, frame=frame)
        scene.frame_set(10)
        save(kind)
        save(f'{kind}-zstd', True)


def reopen(report):
    scene = bpy.context.scene
    rows = []
    marker = bpy.data.objects['Marker']
    front = bpy.data.objects.get('Foreground')
    assert scene.collection.children['Disabled collection'].hide_render
    for frame in range(11, 16):
        scene.frame_set(frame)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        camera = scene.camera.evaluated_get(depsgraph)
        moving = bpy.data.objects['Moving'].evaluated_get(depsgraph).matrix_world
        obj = marker.evaluated_get(depsgraph)
        assert camera.is_evaluated and obj.is_evaluated
        def project(mesh):
            points, depths = [], []
            for vertex in mesh.data.vertices:
                ndc = world_to_camera_view(scene, camera, mesh.matrix_world @ vertex.co)
                assert ndc.z > 0
                points.append((ndc.x * 160, (1 - ndc.y) * 96))
                depths.append(ndc.z)
            assert min(depths) == max(depths)  # parallel to the image plane
            return points, depths[0]

        determinant = camera.matrix_world.to_3x3().determinant()
        points, depth = project(obj) if determinant != 0 else (None, None)
        rows.append(dict(frame=frame, camera=camera.name, lens=camera.data.lens, far=camera.data.clip_end,
                         active_determinant=determinant,
                         moving_determinant=moving.to_3x3().determinant(),
                         moving_shear=moving.col[0].to_3d().normalized().dot(moving.col[1].to_3d().normalized()),
                         position=list(camera.matrix_world.translation), roll=camera.rotation_euler.z,
                         marker=list(obj.matrix_world.translation), points=points))
        if front and determinant != 0:
            foreground, front_depth = project(front.evaluated_get(depsgraph))
            assert front_depth < depth
            rows[-1]['foreground'] = foreground
    report.write_text(json.dumps(rows))


assert bpy.app.version == (4, 5, 18), bpy.app.version_string
mode, target = sys.argv[sys.argv.index('--') + 1:]
(author if mode == 'author' else reopen)(Path(target))
