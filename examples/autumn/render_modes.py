"""Autumn review renders: direct .blend -> static EGL buffers -> three camera-matched previews."""
import argparse
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import sys
import time

import moderngl as gl
import numpy as np
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from camera_path import camera_pose
from stage.blend_scene import read_blend
from stage.scene import world_matrices, local_matrix, look_at

VS = '''#version 330
uniform mat4 vp;
in vec3 xyz; in vec3 surface; in vec3 base; in vec3 emissive; in float wood;
out vec3 pos, local, albedo, emission; out float grain;
void main(){ gl_Position=vp*vec4(xyz,1); pos=xyz;local=surface;albedo=base;emission=emissive;grain=wood; }
'''
FS = '''#version 330
uniform int mode; uniform bool transparent;
uniform vec3 eye; uniform mat4 light_vp; uniform sampler2D shadow_map;
in vec3 pos, local, albedo, emission; in float grain;
out vec4 rgba;
float shadeShadow(vec3 n, vec3 l) {
 vec4 p=light_vp*vec4(pos,1.0); vec3 q=p.xyz/p.w*0.5+0.5;
 if(p.w<=0 || q.x<.015 || q.x>.985 || q.y<.015 || q.y>.985 || q.z>1. || q.z<0.) return 1.;
 float z=q.z-max(.00023,.00135*(1.-max(dot(n,l),0.))); float s=0.;
 for(int x=-1;x<=1;x++) for(int y=-1;y<=1;y++) s+=step(z,texture(shadow_map,q.xy+vec2(x,y)/1024.).r);
 return mix(.70,1.,s/9.);
}
void main(){
 vec3 result;
 vec3 v=normalize(eye-pos);
 vec3 n=normalize(cross(dFdx(pos),dFdy(pos)));
 if(dot(n,v)<0.) n=-n;
 if(transparent){float f=.045+.22*pow(1.-abs(dot(n,v)),4.); rgba=vec4(.61,.71,.79,f);return;}
 if(mode==0){
  vec3 key=normalize(vec3(-.45,-.6,1.)); float f=.52+.37*max(0.,dot(n,key));
  vec3 c=pos.y>3.4?vec3(.40,.51,.53):vec3(.41,.52,.64);
  if(abs(n.z)>.97&&abs(pos.z)<.08&&pos.y<3.1){vec2 grid=abs(fract(pos.xy+.5)-.5)/max(fwidth(pos.xy),vec2(.001)); f=mix(f*.71,f,clamp(min(grid.x,grid.y),0.,1.));}
  result=c*f;
 } else if(mode==1){
  vec3 d=normalize(vec3(-.38,-.5,.92));
  float ambient=.34+.14*max(n.z,0.); result=vec3(.84,.85,.84)*(ambient+.36*max(0.,dot(n,d)));
 } else {
  vec3 k=vec3(-2.65,-2.9,3.28)-pos, l=normalize(k);
  float dist=dot(k,k), direct=max(dot(n,l),0.);
  vec3 d=normalize(vec3(-.4,-.65,.70));
  vec3 diffuse=.46*vec3(.73,.88,1.)+.12*max(n.z,0.) + vec3(1.,.73,.47)*direct*shadeShadow(n,l)*min(.83,8./(dist+4.));
  float outside=smoothstep(2.65,6.,pos.y);
  diffuse+=mix(.13,.49,outside)*max(dot(n,d),0.)*vec3(1.0,.91,.75);
  vec3 c=albedo;
  if(grain>.5){vec3 p=local; float u=p.x + .16*p.z, w=p.y;
   if(grain>1.5){u=p.y+.12*p.z;w=p.x;}
   float t=sin(u*79.+1.7*sin(w*3.7+u*4.)+.64*sin(w*10.+u*18.));
   float vis=1.-smoothstep(.18,.86,fwidth(u)*79.); c*=1.+.18*t*vis+.105*sin(u*23.+sin(w*2.));}
  result=c*diffuse+min(emission,vec3(2.5))*.76;
  result+=.020*pow(max(dot(n,normalize(l+v)),0.),36.);
  float haze=outside*(1.-exp(-.0036*length(pos-eye)));
  result=mix(result,vec3(.45,.56,.68),haze);
 }
 rgba=vec4(pow(clamp(result,0.,1.),vec3(1./2.2)),1.);
}
'''
DEPTH_VS='''#version 330
uniform mat4 vp; in vec3 xyz; void main(){gl_Position=vp*vec4(xyz,1.);}
'''
DEPTH_FS='''#version 330
void main(){}
'''


def projection(fovy, aspect, near, far):
    f=1/math.tan(math.radians(fovy)/2)
    return np.array([[f/aspect,0,0,0],[0,f,0,0],[0,0,-(far+near)/(far-near),-(2*far*near)/(far-near)],[0,0,-1,0]])


def uni_matrix(program,key,matrix):
    program[key].write(np.ascontiguousarray(matrix.T,dtype='f4').tobytes())


def mesh_arrays(data):
    world={key:np.asarray(value) for key,value in world_matrices(data,0).items()}
    v, i, glass, boxes = [], [], [], []
    offset=0
    for node in data['nodes']:
        name=node['name']; m=world[name]
        for p in node.get('mesh',{}).get('primitives',[]):
            if not len(p['triangles']):continue
            local=np.asarray(p['positions'],dtype='f4'); xyz=local @ m[:3,:3].T + m[:3,3]
            matname=p.get('material') or ''
            mat=data['materials'].get(matname,{})
            part=np.empty((len(local),13),dtype='f4'); part[:,:3]=xyz; part[:,3:6]=local
            part[:,6:9]=mat.get('base_color',[.52,.52,.52])[:3]
            part[:,9:12]=np.asarray(mat.get('emissive',[0,0,0]))*mat.get('emissive_strength',1)
            wood=any(k in matname.lower() for k in ('oak','walnut','cedar'))
            part[:,12]=(2 if 'longitudinal' in matname else 1) if wood else 0
            tri=np.asarray(p['triangles'],dtype='u4').ravel();
            if mat.get('transmission',0)>.4:
                glass.append((part,tri,np.mean(xyz,axis=0)));continue
            if name.startswith(('Waterfall desk | solid','Chair backrest | moulded','Chair seat | upholstered')):
                boxes.append((xyz.min(axis=0),xyz.max(axis=0)))
            v.append(part); i.append(tri+offset); offset+=len(part)
    return np.concatenate(v),np.concatenate(i),glass,boxes


def decorate(img,t,pts,boxes):
    draw=ImageDraw.Draw(img,'RGBA'); fontpath='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
    mono='/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf'
    small=ImageFont.truetype(mono,12); large=ImageFont.truetype(fontpath,19)
    draw.rounded_rectangle((14,14,194,62),radius=7,fill=(9,22,32,224))
    draw.text((25,21),'LAYOUT / CAMERA',font=large,fill='#caedf0')
    draw.text((25,44),f'WALKTHROUGH    {t*5:04.1f}s',font=small,fill='#94b3c5')
    w,h=img.size; mx,my=w-162,h-159
    draw.rounded_rectangle((mx-8,my-11,w-13,h-14),radius=8,fill=(12,22,32,224),outline=(105,150,174,160))
    def xy(p):return mx+67+13.7*p[0],my+58-12.3*p[1]
    shell=[(-4.65,-5.45),(4.65,-5.45)]+[(x,3.08-.055*x*x) for x in np.linspace(4.65,-4.65,30)]
    draw.line([xy(p) for p in shell+[shell[0]]],fill=(104,144,160,230),width=2)
    for mn,mx1 in boxes:
        draw.rectangle([xy((mn[0],mx1[1])),xy((mx1[0],mn[1]))],fill=(145,153,173,170))
    draw.line([xy(p) for p in pts],fill=(87,192,229,215),width=2)
    pose=camera_pose(t); p=pose[:3,3]; q=p-pose[:3,2]*.65
    draw.line([xy(p),xy(q)],fill='#ffe8a8',width=2)
    x,y=xy(p); draw.ellipse((x-3,y-3,x+3,y+3),fill='#ffd66e')
    return img


def main():
    arg=argparse.ArgumentParser(description=__doc__);arg.add_argument('source',type=Path);arg.add_argument('out',type=Path)
    arg.add_argument('--count',type=int,default=120);arg.add_argument('--width',type=int,default=1280);arg.add_argument('--height',type=int,default=720)
    arg.add_argument('--indices',type=int,nargs='*'); args=arg.parse_args()
    assert importlib.util.find_spec('bpy') is None
    start=time.monotonic(); args.out.mkdir(exist_ok=False,parents=True)
    modes=('layout','clay','color')
    for mode in modes:(args.out/mode).mkdir()
    data=read_blend(args.source)
    source_report=data['blend_report']; opened=time.monotonic()
    verts,faces,panes,boxes=mesh_arrays(data); ntri=len(faces)//3
    ctx=gl.create_standalone_context(backend='egl',require=330)
    program=ctx.program(vertex_shader=VS,fragment_shader=FS)
    vertices,index=ctx.buffer(verts.tobytes()),ctx.buffer(faces.tobytes())
    opaque=ctx.vertex_array(program,[(vertices,'3f 3f 3f 3f 1f','xyz','surface','base','emissive','wood')],index)
    transparent=[]
    for v,i,center in panes:
        va=ctx.vertex_array(program,[(ctx.buffer(v.tobytes()),'3f 3f 3f 3f 1f','xyz','surface','base','emissive','wood')],ctx.buffer(i.tobytes()))
        transparent.append((va,center))
    del data,verts,faces,panes
    sun=ctx.program(vertex_shader=DEPTH_VS,fragment_shader=DEPTH_FS)
    shadow=ctx.depth_texture((1024,1024)); shadow.compare_func='';shadow.repeat_x=False;shadow.repeat_y=False;shadow.filter=(gl.NEAREST,gl.NEAREST)
    shadow_frame=ctx.framebuffer(depth_attachment=shadow)
    sp=[-2.65,-2.9,3.28]; target=[.25,1.4,.25]
    light_vp=projection(102,1,.07,22)@np.linalg.inv(np.asarray(local_matrix(sp,look_at(sp,target),[1,1,1])))
    sun_vao=ctx.vertex_array(sun,[(vertices,'3f 40x','xyz')],index)
    ctx.enable(gl.DEPTH_TEST);shadow_frame.use();shadow_frame.clear(depth=1.)
    uni_matrix(sun,'vp',light_vp);sun_vao.render(gl.TRIANGLES)
    shadow.use(0);program['shadow_map'].value=0
    uni_matrix(program,'light_vp',light_vp)
    size=(args.width,args.height)
    fbo=ctx.framebuffer(color_attachments=[ctx.renderbuffer(size,components=3,samples=4)],depth_attachment=ctx.depth_renderbuffer(size,samples=4))
    resolve=ctx.simple_framebuffer(size,components=3)
    paths=[camera_pose(x)[:3,3] for x in np.linspace(0,1,80)]
    prepared=time.monotonic();times={m:[] for m in modes}
    print(ctx.info['GL_RENDERER'],'triangles',ntri,'read',round(opened-start,3),'prepare',round(prepared-opened,3),flush=True)
    bg=[(.105,.125,.155),(.58,.62,.65),(.66,.73,.80)]
    p=projection(47,args.width/args.height,.06,1000)
    for frame in args.indices if args.indices is not None else range(args.count):
        t=frame/(args.count-1); pose=camera_pose(t); eye=pose[:3,3]
        assert -4.49<eye[0]<4.49 and -5.25<eye[1]<3.0-.055*eye[0]**2 and 1.3<eye[2]<1.8
        uni_matrix(program,'vp',p@np.linalg.inv(pose));program['eye'].value=tuple(eye)
        for k,mode in enumerate(modes):
            a=time.monotonic();fbo.use();fbo.clear(*bg[k],depth=1.)
            program['mode'].value=k;program['transparent'].value=False
            opaque.render(gl.TRIANGLES)
            if mode=='color':
                ctx.enable(gl.BLEND);ctx.blend_func=(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA);program['transparent'].value=True
                fbo.depth_mask=False
                for va,_ in sorted(transparent,key=lambda item:-np.linalg.norm(item[1]-eye)):
                    va.render(gl.TRIANGLES)
                fbo.depth_mask=True; ctx.disable(gl.BLEND)
            ctx.copy_framebuffer(resolve,fbo); pixels=resolve.read(components=3,alignment=1)
            b=time.monotonic();
            img=Image.frombytes('RGB',size,pixels).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            if mode=='layout':decorate(img,t,paths,boxes)
            img.save(args.out/mode/f'frame_{frame:04d}.png',compress_level=2)
            times[mode].append([b-a,time.monotonic()-b]);
        if frame % 20 == 0:print('frame',frame,'seconds',round(time.monotonic()-start,2),flush=True)
    with args.source.open('rb') as stream:sha=hashlib.file_digest(stream,'sha256').hexdigest()
    report={'backend':ctx.info['GL_RENDERER'],'width':args.width,'height':args.height,'frames':len(times['layout']),'sha256':sha,'triangles':ntri,'native_report':source_report,'seconds':{'read':opened-start,'prep':prepared-opened,'all':time.monotonic()-start,'modes':{mode:{'raster_readback_total':float(np.sum(np.asarray(ts)[:,0])),'median':float(np.median(np.asarray(ts)[:,0])),'raster_p95':float(np.quantile(np.asarray(ts)[:,0],.95)),'png_total':float(np.sum(np.asarray(ts)[:,1]))} for mode,ts in times.items()}}}
    (args.out/'receipt.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report['seconds'],indent=2),flush=True)


if __name__=='__main__':main()
