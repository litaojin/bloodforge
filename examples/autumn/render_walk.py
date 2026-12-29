"""Render a continuous indoor camera arc directly from the read-only Blender master."""
import argparse
import importlib.util
import math
from pathlib import Path
import sys
import time

import numpy as np

STAGE_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(STAGE_ROOT))
from stage import beauty
from stage.beauty_materials import material_spec
from stage.blend_scene import read_blend
from stage.denoise import denoise_hdr
from stage.scene import local_matrix, look_at, world_matrices

POSITIONS = np.asarray([[-2.65,-2.25,1.57],[-1.65,-3.30,1.56],[.12,-3.55,1.52],
                        [2.10,-2.96,1.50],[3.50,-1.65,1.50],[3.74,-.30,1.53]])
TARGETS = np.asarray([[.90,2.27,1.43],[.82,2.15,1.40],[.93,2.22,1.43],
                      [1.0,2.12,1.41],[.96,2.0,1.35],[.72,1.70,1.29]])


def evaluate(points, t):
    f = t*(len(points)-1)
    i = min(int(f),len(points)-2)
    a,b,c,d = [points[k] for k in (max(i-1,0),i,i+1,min(len(points)-1,i+2))]
    u = f-i
    return .5*((2*b)+(-a+c)*u+(2*a-5*b+4*c-d)*u*u+(-a+3*b-3*c+d)*u*u*u)


def camera_pose(t):
    # Subtle ease at the two ends; most of the arc travels at a steady pace.
    t = .75*t + .25*t*t*(3-2*t)
    pos,target = evaluate(POSITIONS,t),evaluate(TARGETS,t)
    return np.asarray(local_matrix(pos,look_at(pos,target),[1,1,1]))


def scene_definition(mi, data, camera, args):
    worlds = {name:np.asarray(m) for name,m in world_matrices(data,0).items()}
    definition={'type':'scene','integrator':{'type':'path','max_depth':8},
                'sensor':beauty._sensor(mi,camera,camera_pose(0),args.width,args.height)}
    world = data['world']
    definition['environment']={'type':'constant','radiance':beauty._rgb([.57,.68,.83])}
    if args.fog:
        beauty._add_fog(mi,definition,world.get('fog'),camera_pose(0))
    materials = data['materials']
    authored_wood = ('walnut','oak','cedar')
    wood_names=set()
    for name,mat in materials.items():
        if any(token in name.lower() for token in authored_wood) and not mat.get('texture'):
            base = np.asarray(mat['base_color'][:3]);
            mat['base_color']=[1,1,1,1]
            mat['wood']={'light':np.minimum(1,base*1.45).tolist(),'dark':(base*.62).tolist(),'scale':7.5}
            wood_names.add(name)
        if not mat.get('transmission'):
            mat['double_sided'] = True  # native open timber panels are visible from either side
        if 'lightly reflective glazing' in name.lower():
            mat['ior'] = 1.21
    specs={}
    for i,node in enumerate(data['nodes']):
        name=node['name']; matrix=worlds[name]
        if node.get('light',{}).get('intensity',0)>0:
            light=dict(node['light'])
            if light['type']=='area':
                # Native rectangular emitter shapes are directly visible in Mitsuba.
                # Replace the imported fill emitters by unobtrusive light proxies.
                power=light['intensity']*math.prod(light['size'])
                light={'type':'point','color':light['color'],'intensity':min(8.,power*.28)}
                if 'overcast entering' in name.lower():
                    continue
            definition[f'light_{i}']=beauty._light(mi,light,matrix)
        for j,prim in enumerate(node.get('mesh',{}).get('primitives',())):
            if not len(prim['triangles']):
                continue
            mat=prim.get('material')
            if mat not in specs:
                specs[mat]=material_spec(materials.get(mat,{}),data['textures'],args.output)
            if mat in wood_names and 'uv' not in prim:
                # Stage native reader retains the object-local mesh positions.
                p=np.asarray(prim['positions']); px,py,pz=np.ptp(p,axis=0)
                lower=mat.lower()
                if 'plank' in lower or 'longitudinal' in lower:
                    axes=(0,1) if 'plank' in lower else (1,0)
                elif pz>max(px,py)*.6:
                    axes=(0 if px>py else 1,2)
                else:
                    axes=(0,1)
                prim={**prim,'uv':p[:,axes]*.36}
            bsdf,emission=specs[mat]
            definition[f'mesh_{i}_{j}']=beauty._mesh(mi,name,prim,matrix,bsdf,emission)
    for i,(xyz,rgb,power) in enumerate((([-2.65,-2.55,2.85],[1,.80,.59],10.),([2.75,-2.45,2.88],[1,.84,.66],8.),([.1,2.24,2.7],[1,.81,.59],5.5))):
        definition[f'walk_fill_{i}']={'type':'point','position':xyz,'intensity':beauty._rgb(np.asarray(rgb)*power)}
    return definition


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path); parser.add_argument('output',type=Path)
    parser.add_argument('--count',type=int,default=80); parser.add_argument('--width',type=int,default=480)
    parser.add_argument('--height',type=int,default=270); parser.add_argument('--spp',type=int,default=12)
    parser.add_argument('--fog',action='store_true')
    parser.add_argument('--indices',type=int,nargs='*'); args=parser.parse_args()
    assert importlib.util.find_spec('bpy') is None
    start=time.monotonic(); args.output.mkdir(parents=True,exist_ok=False)
    data=read_blend(args.source)
    camera={'yfov':math.radians(47),'znear':.06,'zfar':1000.}
    mi=beauty._mitsuba()
    definition=scene_definition(mi,data,camera,args)
    scene=mi.load_dict(definition); params=mi.traverse(scene)
    print('prepared',round(time.monotonic()-start,2),'seconds',mi.variant(),flush=True)
    positions=[camera_pose(i/(args.count-1))[:3,3] for i in range(args.count)]
    for i,p in enumerate(positions):
        assert -4.49<p[0]<4.49 and -5.25<p[1]<3.0-.055*p[0]**2 and 1.3<p[2]<1.8
        for direction in ([1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1]):
            ray=mi.Ray3f(mi.Point3f(*map(float,p)),mi.Vector3f(*direction)); ray.maxt=.22
            assert not bool(scene.ray_test(ray)[0]),(i,p,direction)
    for index in args.indices if args.indices is not None else range(args.count):
        t=index/(args.count-1)
        sensor=mi.load_dict(beauty._sensor(mi,camera,camera_pose(t),args.width,args.height))
        before=time.monotonic()
        frame=mi.render(scene,sensor=sensor,spp=args.spp,seed=17)
        traced=time.monotonic()
        beauty._display_image(denoise_hdr(frame),.58).save(args.output/f'frame_{index:04d}.png')
        print('frame',index,'trace',round(traced-before,2),'filter',round(time.monotonic()-traced,2),'elapsed',round(time.monotonic()-start,2),flush=True)


if __name__=='__main__':
    main()
