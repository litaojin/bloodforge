"""Validate a render-only look sidecar without silently changing GLB exports."""
import json
import math

from stage.scene import check_fields, normalize, numeric, safe_asset, vector


def obj(value, label):
    if not isinstance(value, dict):
        raise ValueError(f'{label}: expected an object')
    return value


def value(x, label, low, high):
    if not numeric(x) or not low <= x <= high:
        raise ValueError(f'{label}: expected a finite number in [{low}, {high}]')
    return x


def color(x, label, length=3, maxval=1):
    return [value(v, label, 0, maxval) for v in vector(x, length, label)]


def apply_look(scene, path):
    with path.open(encoding='utf-8') as stream:
        look = obj(json.load(stream), 'look')
    check_fields(look, {'version','textures','materials','lights','world'}, 'look')
    if look.get('version', 1) != 1:
        raise ValueError('unrecognized look version')
    textures = dict(scene['textures'])
    for name, rel in obj(look.get('textures', {}), 'textures').items():
        if name in textures:
            raise ValueError(f'duplicate texture: {name}')
        path2 = safe_asset(path.resolve().parent, rel)
        mime = {'.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg'}.get(path2.suffix.lower())
        if not mime or path2.stat().st_size > 32 * 1024 * 1024:
            raise ValueError(f'{name}: expected PNG/JPEG up to 32 MiB')
        textures[name] = {'mime':mime,'data':path2.read_bytes()}
    materials = dict(scene['materials'])
    texture_keys = {'texture','normal_texture','metallic_roughness_texture','occlusion_texture'}
    for name, patch in obj(look.get('materials', {}), 'materials').items():
        if name not in materials:
            raise ValueError(f'unknown material: {name}')
        patch = obj(patch, f'material {name}')
        check_fields(patch, texture_keys | {'base_color','metallic','roughness','emissive','emissive_strength','transmission','ior','thin_walled','wood'}, name)
        for key, x in patch.items():
            label = f'{name}.{key}'
            if key in texture_keys:
                if not isinstance(x, str) or x not in textures:
                    raise ValueError(f'{label}: unknown texture {x!r}')
            elif key in ('base_color','emissive'):
                color(x, label, 4 if key == 'base_color' else 3)
            elif key in ('metallic','roughness','transmission'):
                value(x,label,0,1)
            elif key == 'ior':
                value(x,label,1.0001,5)
            elif key == 'emissive_strength':
                value(x,label,0,1e6)
            elif key == 'thin_walled':
                if type(x) is not bool:
                    raise ValueError(f'{label}: expected a boolean')
            elif key == 'wood':
                check_fields(obj(x,label), {'light','dark','scale'},label)
                for field in ('light','dark'):
                    color(x[field],f'{label}.{field}')
                value(x.get('scale',1),label,.01,100)
        materials[name] = {**materials[name], **patch}
    nodes = list(scene['nodes'])
    names = {node['name'] for node in nodes}
    if not isinstance(look.get('lights', []), list):
        raise ValueError('lights must be a list')
    for node in look.get('lights', []):
        check_fields(obj(node,'light node'),{'name','translation','rotation','light'},'light node')
        name = node['name']
        if not isinstance(name, str) or not name or name in names:
            raise ValueError(f'look light must have a unique name: {name!r}')
        names.add(name)
        light = {'color':[1,1,1], 'intensity':1, **obj(node['light'],name)}
        check_fields(light,{'type','color','intensity','size'},name)
        if light.get('type') != 'area':
            raise ValueError(f'{name}: the look supports additional area lights only')
        color(light['color'],name)
        value(light['intensity'],name,0,1e6)
        for x in vector(light['size'],2,name):
            value(x,name,.001,1e4)
        nodes.append({'name':name,'translation':vector(node.get('translation',[0,0,0]),3,name),
                      'rotation':normalize(vector(node.get('rotation',[0,0,0,1]),4,name)), 'light':light})
    world = dict(obj(look.get('world',{}),'world'))
    check_fields(world,{'ambient','fog'},'world')
    if 'ambient' in world:
        color(world['ambient'],'ambient',maxval=1e6)
    if 'fog' in world:
        fog = obj(world['fog'],'fog')
        check_fields(fog,{'density','color','min','max'},'fog')
        value(fog['density'],'fog.density',0,1000)
        color(fog['color'],'fog.color')
        low,high = (vector(fog[k],3,f'fog.{k}') for k in ('min','max'))
        if any(a >= b or not math.isfinite(b-a) for a,b in zip(low,high)):
            raise ValueError('fog: min must be below max on every axis')
    return {**scene,'nodes':nodes,'materials':materials,'textures':textures}, world
