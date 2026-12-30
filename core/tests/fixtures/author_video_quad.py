"""Neutral saved 5.2 fold whose nonplanar quad overlaps in dominant projection."""
import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

assert bpy.app.version == (5, 2, 3)
out = Path(sys.argv[-1]).resolve(strict=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
for screen in bpy.data.screens:
    for area in screen.areas:
        for space in area.spaces:
            if space.type == 'FILE_BROWSER' and space.params:
                space.params.directory = b' ' * 1281
                space.params.directory = b'/'
s = bpy.context.scene
s.sequence_editor_clear()
s.render.filepath = ' ' * 1023
s.render.filepath = '/'
W, H = 200, 140
s.render.resolution_x, s.render.resolution_y = W, H
s.render.resolution_percentage = 100
s.render.fps = 4
s.frame_start = s.frame_end = 10


def add(name, data):
    obj = bpy.data.objects.new(name, data)
    s.collection.objects.link(obj)
    return obj


def mesh(name, verts, color):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], [(0,1,2,3)])
    obj = add(name, data)
    mat = bpy.data.materials.new(name+' paint')
    mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value = (*color, 1)
    data.materials.append(mat)
    return obj


cam = add('Fixed Camera', bpy.data.cameras.new('Fixed Lens'))
cam.location.z = 5
s.camera = cam
mesh('Folded Quad', [(-1,-.72,0),(1,.75,.05),(-1,.87,0),(.76,-.57,.013)], (.02,.04,.94))
mesh('Depth Witness', [(-.72,-.52,.017),(.67,-.52,.017),(.67,.52,.017),(-.72,.52,.017)], (.94,.03,.02))
s.frame_set(10)
path = out/'video-folded-quad.blend'
bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, relative_remap=False)
bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
s = bpy.context.scene
cam = s.camera
q = cam.matrix_world.to_quaternion()
o = cam.matrix_world.translation
corners = cam.data.view_frame(scene=s)
x0,x1 = min(c.x for c in corners),max(c.x for c in corners)
y0,y1 = min(c.y for c in corners),max(c.y for c in corners)
trees = {}
for name in ('Folded Quad', 'Depth Witness'):
    obj=s.objects[name]; data=obj.data; data.calc_loop_triangles()
    tris = [tuple(t.vertices) for t in data.loop_triangles]
    if name == 'Folded Quad':
        assert tris == [(0,1,3),(1,2,3)], tris
    trees[name] = BVHTree.FromPolygons([obj.matrix_world@v.co for v in data.vertices], tris, all_triangles=True)

rays={}
for y in range(H):
    for x in range(W):
        ray=q@Vector((x0+(x+.5)*(x1-x0)/W,y1-(y+.5)*(y1-y0)/H,corners[0].z)).normalized()
        hit=[]
        for name,tree in trees.items():
            p,n,i,z=tree.ray_cast(o,ray)
            if i is not None: hit.append((z,name,n))
        if not hit: continue
        hit.sort()
        name=hit[0][1]
        if len(hit)==2 and hit[1][0]-hit[0][0]>.005:
            rays[x,y]=name
selected={}
for (x,y),name in rays.items():
    if all(rays.get((x+dx,y+dy))==name for dx in (-2,-1,0,1,2) for dy in (-2,-1,0,1,2)):
        selected.setdefault(name,[]).append([x,y])
for name in trees:
    points=selected[name]
    assert len(points)>20, (name,len(points))
    selected[name]=[points[len(points)*i//8] for i in range(1,8)]
(out/'video-folded-quad-oracle.json').write_text(json.dumps(dict(width=W,height=H,witnesses=selected),separators=(',',':'))+'\n')
