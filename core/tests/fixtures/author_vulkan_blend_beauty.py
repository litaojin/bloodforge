"""Generate and reopen temporary saved-scene controls using Blender 5.2.6."""
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from author_beauty import material, plane
from author_beauty_world import background

out = Path(sys.argv[-1]).resolve()
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.render.resolution_x, scene.render.resolution_y = 96, 64
scene.render.resolution_percentage = 100
scene.frame_set(23)
cam = bpy.data.objects.new('Saved View', bpy.data.cameras.new('Perspective'))
cam.location.z = 4
cam.data.lens = 40
scene.collection.objects.link(cam)
scene.camera = cam

# A nonemissive neutral receiver, no lamps, and disjoint constant Worlds for
# camera and secondary rays. The blue primary miss cannot impersonate red GI.
mat, node = material('Receiver', (.7, .7, .7))
node.inputs['Metallic'].default_value = 0
obj = plane('Mesh', 0, mat)
coll = bpy.data.collections.new('Receiver collection')
scene.collection.children.link(coll)
coll.objects.link(obj)
scene.collection.objects.unlink(obj)
scene.world = bpy.data.worlds.new('Constant test World')
scene.world.use_nodes = True
tree = scene.world.node_tree
tree.nodes.clear()
output = tree.nodes.new('ShaderNodeOutputWorld')
mixer = tree.nodes.new('ShaderNodeMixShader')
ray = tree.nodes.new('ShaderNodeLightPath')
tree.links.new(ray.outputs['Is Camera Ray'], mixer.inputs[0])
tree.links.new(background(tree, (.75, .25, 0), 2).outputs[0], mixer.inputs[1])
tree.links.new(background(tree, (0, .125, .5), 2).outputs[0], mixer.inputs[2])
tree.links.new(mixer.outputs[0], output.inputs['Surface'])


def save(name, compress=False):
    bpy.ops.wm.save_as_mainfile(filepath=str(out / f'beauty-{name}.blend'), compress=compress)


author_args = sys.argv[sys.argv.index('--') + 1:]
if '--finals-sequence' in author_args:
    import json

    assert bpy.app.version == (5, 2, 6), bpy.app.version_string
    w, h = 97, 65
    scene.render.resolution_x, scene.render.resolution_y = w, h
    scene.render.pixel_aspect_x = 1.25
    scene.render.fps = 4
    scene.frame_start, scene.frame_end = 21, 85
    node.inputs['Base Color'].default_value = (0, 0, 0, 1)
    node.inputs['Emission Color'].default_value = (1, .5, .25, 1)
    node.inputs['Emission Strength'].default_value = 8
    # Black indirect World: no reflected RGB can impersonate the primary hits.
    tree.links.new(background(tree, (0, 0, 0), 1).outputs[0], mixer.inputs[1])

    def shot(name, lens, location=(0, 0, 4), yaw=0, shift=(0, 0), near=.1):
        camera = bpy.data.objects.new(name, bpy.data.cameras.new(name))
        scene.collection.objects.link(camera)
        camera.location = location
        camera.rotation_euler.y = yaw
        camera.data.lens = lens
        camera.data.shift_x, camera.data.shift_y = shift
        camera.data.clip_start = near
        return camera

    zoom = shot('Zoom only', 56)
    shift = shot('Shift and pose', 40, (.7, -.4, 4), .12, (.2, -.15))
    clipped = shot('Near clip', 40, (.7, -.4, 4), .12, (.2, -.15), near=5.)
    for frame, camera in [(21, cam), (23, zoom), (24, cam), (25, shift), (26, clipped)]:
        scene.timeline_markers.new(camera.name, frame=frame).camera = camera
    scene.frame_set(21)
    save('finals-sequence-raw')
    save('finals-sequence-zstd', True)
    zoom.data.clip_end = 2.**44  # legal saved optics, beyond the native camera packet limit
    save('finals-sequence-bad-camera')
    bpy.ops.wm.open_mainfile(filepath=str(out / 'beauty-finals-sequence-bad-camera.blend'))
    bpy.context.scene.frame_set(23)
    assert bpy.context.scene.camera.data.clip_end == 2.**44

    def witness(name):
        bpy.ops.wm.open_mainfile(filepath=str(out / f'beauty-finals-sequence-{name}.blend'))
        scene = bpy.context.scene
        result = []
        for frame in range(22, 27):
            scene.frame_set(frame)
            deps = bpy.context.evaluated_depsgraph_get()
            camera = scene.camera.evaluated_get(deps)
            corners = camera.data.view_frame(scene=scene)
            left, right = min(p.x for p in corners), max(p.x for p in corners)
            bottom, top = min(p.y for p in corners), max(p.y for p in corners)
            pixel_class = []
            for y in range(h):
                for x in range(w):
                    hits = []
                    # Use a slightly expanded pixel footprint, excluding edges
                    # from the comparison against jittered Vulkan samples.
                    for ox, oy in [(-.1, -.1), (1.1, -.1), (-.1, 1.1), (1.1, 1.1), (.5, .5)]:
                        local = Vector((left+(right-left)*(x+ox)/w, top-(top-bottom)*(y+oy)/h, corners[0].z))
                        ray = camera.matrix_world.to_3x3() @ (local / -local.z)
                        origin = camera.matrix_world.translation + camera.data.clip_start*ray
                        distance = (camera.data.clip_end-camera.data.clip_start)*ray.length
                        hits.append(scene.ray_cast(deps, origin, ray.normalized(), distance=distance)[0])
                    pixel_class.append('H' if all(hits) else '?' if any(hits) else 'W')
            result.append([frame, camera.name, ''.join(pixel_class)])
        return result

    raw = witness('raw')
    assert raw == witness('zstd')
    (out / 'finals-sequence-witness.json').write_text(json.dumps(raw), encoding='utf-8')
    sys.exit(0)

if '--finals-cut' in author_args:
    assert bpy.app.version == (5, 2, 6), bpy.app.version_string
    scene.render.fps = 4
    scene.frame_start, scene.frame_end = 21, 24
    outgoing = bpy.data.objects.new('Outgoing', bpy.data.cameras.new('Outgoing optics'))
    outgoing.location = (8, 0, 4)  # the center ray misses the receiver
    outgoing.data.lens = cam.data.lens
    scene.collection.objects.link(outgoing)
    scene.timeline_markers.new('First', frame=21).camera = outgoing
    scene.timeline_markers.new('Cut', frame=23).camera = cam
    scene.frame_set(22)
    save('finals-cut-control')
    outgoing.data.dof.use_dof = True
    save('finals-cut', True)
    bpy.ops.wm.open_mainfile(filepath=str(out / 'beauty-finals-cut.blend'))
    scene = bpy.context.scene
    assert scene.camera.name == 'Outgoing' and scene.camera.data.dof.use_dof
    scene.frame_set(23)
    assert scene.camera.name == 'Saved View' and not scene.camera.data.dof.use_dof
    receiver = bpy.data.objects['Mesh']
    receiver.visible_camera = False
    save('finals-object-ray-off', True)
    receiver.visible_camera = True
    receiver.keyframe_insert(data_path='location', frame=23)
    receiver.location.x += .5
    receiver.keyframe_insert(data_path='location', frame=24)
    save('finals-mesh-motion', True)
    sys.exit(0)

if '--strict-admission' in author_args or '--ray-visibility' in author_args:
    assert bpy.app.version == (5, 2, 6), bpy.app.version_string
    # Clear the full saved startup directory field, including its NUL tail.
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == 'FILE_BROWSER' and space.params:
                    space.params.directory = b' ' * 1281
                    space.params.directory = b'/'
    scene.sequence_editor_clear()
    # Use a direct, nonblack Background with a reflective surface. Each
    # negative differs from the ordinary control by one saved feature.
    tree.nodes.clear()
    output = tree.nodes.new('ShaderNodeOutputWorld')
    tree.links.new(background(tree, (.3, .5, .7), 2).outputs[0], output.inputs['Surface'])
    scene.render.filepath = ' ' * 1023
    scene.render.filepath = '//'
    node.inputs['Metallic'].default_value = 1
    node.inputs['Roughness'].default_value = .3
    aniso = node.inputs['Anisotropic']
    assert aniso.identifier == 'Anisotropic' and aniso.default_value == 0

    if '--ray-visibility' in author_args:
        # Reading the pointer property creates an empty group in Blender.
        # Save the implicit-default control before reading it.
        cases = [('world-rays-default', None, None)]
        save('world-rays-default')
        visibility = scene.world.cycles_visibility
        world_flags = ('camera', 'diffuse', 'glossy', 'transmission', 'shadow', 'scatter')
        object_flags = ('visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission',
                        'visible_shadow', 'visible_volume_scatter', 'is_holdout', 'is_shadow_catcher')
        assert {p.identifier for p in visibility.bl_rna.properties if p.type == 'BOOLEAN'} == set(world_flags)
        assert all(p.default for p in visibility.bl_rna.properties if p.identifier in world_flags)
        assert all(getattr(visibility, flag) for flag in world_flags)
        for flag in world_flags:
            setattr(visibility, flag, True)
        save('world-rays-explicit', True)
        cases.append(('world-rays-explicit', None, None))
        for flag in world_flags:
            setattr(visibility, flag, False)
            name = f'world-rays-{flag}-off'
            save(name, True)
            cases.append((name, flag, None))
            setattr(visibility, flag, True)
        for flag in object_flags:
            expected = flag.startswith('visible_')
            assert getattr(obj, flag) == expected
            setattr(obj, flag, not expected)
            name = f'object-rays-{flag}'
            save(name, True)
            cases.append((name, None, flag))
            setattr(obj, flag, expected)

        for name, world_flag, object_flag in cases:
            bpy.ops.wm.open_mainfile(filepath=str(out / f'beauty-{name}.blend'))
            world = bpy.context.scene.world
            obj = bpy.data.objects['Mesh']
            assert all(getattr(world.cycles_visibility, flag) == (flag != world_flag) for flag in world_flags)
            assert all(getattr(obj, flag) == (flag.startswith('visible_') != (flag == object_flag))
                       for flag in object_flags)
        sys.exit(0)

    # Store an explicit True in the positive controls; the other tests also
    # exercise Worlds with no saved cycles_visibility property.
    scene.world.cycles_visibility.camera = True
    save('vulkan-isotropic', True)
    aniso.default_value = .9
    save('vulkan-anisotropic', True)
    aniso.default_value = 0
    value = mat.node_tree.nodes.new('ShaderNodeValue')
    value.outputs[0].default_value = .8
    mat.node_tree.links.new(value.outputs[0], aniso)
    save('vulkan-anisotropic-linked', True)
    mat.node_tree.nodes.remove(value)
    scene.world.cycles_visibility.camera = False
    save('vulkan-world-camera-off', True)

    for name, amount, linked, visible in [
        ('isotropic', 0, False, True), ('anisotropic', .9, False, True),
        ('anisotropic-linked', 0, True, True), ('world-camera-off', 0, False, False),
    ]:
        bpy.ops.wm.open_mainfile(filepath=str(out / f'beauty-vulkan-{name}.blend'))
        aniso = bpy.data.materials['Receiver'].node_tree.nodes['Principled BSDF'].inputs['Anisotropic']
        assert abs(aniso.default_value - amount) < 1e-6 and aniso.is_linked == linked
        assert bpy.context.scene.world.cycles_visibility.camera == visible
    sys.exit(0)


save('constant')
save('constant-zstd', True)
obj.modifiers.new('Unported', 'SUBSURF')
save('modifier')
obj.modifiers.clear()
obj.visible_camera = False
save('visibility')
obj.visible_camera = True
layer_coll = bpy.context.view_layer.layer_collection.children[coll.name]
layer_coll.holdout = True
save('layer-holdout')

for name in ('constant', 'constant-zstd'):
    bpy.ops.wm.open_mainfile(filepath=str(out / f'beauty-{name}.blend'))
    scene = bpy.context.scene
    cam = scene.camera
    assert (scene.frame_current, cam.name) == (23, 'Saved View')
    deps = bpy.context.evaluated_depsgraph_get()
    corners = cam.data.view_frame(scene=scene)
    left, right = min(p.x for p in corners), max(p.x for p in corners)
    bottom, top = min(p.y for p in corners), max(p.y for p in corners)
    for x, y, hit in [(48, 32, True), (0, 0, False)]:
        direction = Vector((left + (right-left)*(x+.5)/96, top - (top-bottom)*(y+.5)/64, corners[0].z))
        got, _, _, _, obj, _ = scene.ray_cast(deps, cam.location, direction.normalized())
        assert got == hit and (not got or obj.name == 'Mesh')
