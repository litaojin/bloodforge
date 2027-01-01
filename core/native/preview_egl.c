/* Optional Linux EGL device backend. EGL/GL are loaded only for a requested
 * backend. Keep the small ABI subset here so CPU builds need no EGL SDK. */
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include "preview_egl.h"

#ifdef __linux__
#include <dlfcn.h>
#include <float.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include "preview_material.h"

typedef void *EH;
typedef unsigned uint;
typedef unsigned char byte;
typedef void (*Proc)(void);

#define EGL_API(X) \
    X(Proc, GetProcAddress, (const char *)) \
    X(uint, Initialize, (EH, int *, int *)) \
    X(uint, Terminate, (EH)) \
    X(uint, BindAPI, (uint)) \
    X(uint, ChooseConfig, (EH, const int *, EH *, int, int *)) \
    X(EH, CreateContext, (EH, EH, EH, const int *)) \
    X(EH, CreatePbufferSurface, (EH, EH, const int *)) \
    X(uint, QuerySurface, (EH, EH, int, int *)) \
    X(uint, MakeCurrent, (EH, EH, EH, EH)) \
    X(uint, DestroySurface, (EH, EH)) \
    X(uint, DestroyContext, (EH, EH))
#define GL_API(X) \
    X(const byte *, GetString, (uint)) \
    X(uint, GetError, (void)) \
    X(uint, CreateShader, (uint)) \
    X(void, ShaderSource, (uint, int, const char *const *, const int *)) \
    X(void, CompileShader, (uint)) \
    X(void, GetShaderiv, (uint, uint, int *)) \
    X(void, GetShaderInfoLog, (uint, int, int *, char *)) \
    X(void, DeleteShader, (uint)) \
    X(uint, CreateProgram, (void)) \
    X(void, AttachShader, (uint, uint)) \
    X(void, LinkProgram, (uint)) \
    X(void, GetProgramiv, (uint, uint, int *)) \
    X(void, GetProgramInfoLog, (uint, int, int *, char *)) \
    X(void, UseProgram, (uint)) \
    X(int, GetUniformLocation, (uint, const char *)) \
    X(void, Uniform1f, (int, float)) \
    X(void, Uniform1i, (int, int)) \
    X(void, Uniform3fv, (int, int, const float *)) \
    X(void, Uniform4fv, (int, int, const float *)) \
    X(void, UniformMatrix4fv, (int, int, byte, const float *)) \
    X(void, GenVertexArrays, (int, uint *)) \
    X(void, BindVertexArray, (uint)) \
    X(void, GenBuffers, (int, uint *)) \
    X(void, BindBuffer, (uint, uint)) \
    X(void, BufferSubData, (uint, ptrdiff_t, ptrdiff_t, const void *)) \
    X(void, BufferData, (uint, ptrdiff_t, const void *, uint)) \
    X(void, VertexAttribPointer, (uint, int, uint, byte, int, const void *)) \
    X(void, EnableVertexAttribArray, (uint)) \
    X(void, GenTextures, (int, uint *)) \
    X(void, ActiveTexture, (uint)) \
    X(void, BindTexture, (uint, uint)) \
    X(void, TexParameteri, (uint, uint, int)) \
    X(void, TexImage2D, (uint, int, int, int, int, int, uint, uint, const void *)) \
    X(void, GenFramebuffers, (int, uint *)) \
    X(void, BindFramebuffer, (uint, uint)) \
    X(void, FramebufferTexture2D, (uint, uint, uint, uint, int)) \
    X(uint, CheckFramebufferStatus, (uint)) \
    X(void, DrawBuffer, (uint)) \
    X(void, ReadBuffer, (uint)) \
    X(void, PixelStorei, (uint, int)) \
    X(void, Enable, (uint)) \
    X(void, Viewport, (int, int, int, int)) \
    X(void, ClearColor, (float, float, float, float)) \
    X(void, ClearDepth, (double)) \
    X(void, DepthFunc, (uint)) \
    X(void, Clear, (uint)) \
    X(void, DrawArrays, (uint, int, int)) \
    X(void, DrawElements, (uint, int, uint, const void *)) \
    X(void, Finish, (void)) \
    X(void, ReadPixels, (int, int, int, int, uint, uint, void *))

enum {
    EGL_NONE=0x3038, EGL_WIDTH=0x3057, EGL_HEIGHT=0x3056,
    EGL_PLATFORM_DEVICE_EXT=0x313f, EGL_EXTENSIONS=0x3055, EGL_DRM_RENDER_NODE_FILE_EXT=0x3377,
    EGL_OPENGL_API=0x30a2, EGL_SURFACE_TYPE=0x3033, EGL_PBUFFER_BIT=1,
    EGL_RENDERABLE_TYPE=0x3040, EGL_OPENGL_BIT=8, EGL_RED_SIZE=0x3024,
    EGL_GREEN_SIZE=0x3023, EGL_BLUE_SIZE=0x3022, EGL_DEPTH_SIZE=0x3025,
    EGL_CONTEXT_MAJOR_VERSION=0x3098, EGL_CONTEXT_MINOR_VERSION=0x30fb,
    EGL_CONTEXT_OPENGL_PROFILE_MASK=0x30fd, EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT=1,
    GL_RENDERER=0x1f01, GL_VERSION=0x1f02, GL_VERTEX_SHADER=0x8b31, GL_FRAGMENT_SHADER=0x8b30,
    GL_COMPILE_STATUS=0x8b81, GL_LINK_STATUS=0x8b82, GL_FLOAT=0x1406, GL_UNSIGNED_BYTE=0x1401,
    GL_ARRAY_BUFFER=0x8892, GL_ELEMENT_ARRAY_BUFFER=0x8893, GL_STATIC_DRAW=0x88e4,
    GL_UNPACK_ALIGNMENT=0x0cf5, GL_PACK_ALIGNMENT=0x0d05,
    GL_TEXTURE_2D=0x0de1, GL_TEXTURE_MIN_FILTER=0x2801, GL_TEXTURE_MAG_FILTER=0x2800,
    GL_LINEAR=0x2601, GL_RGB=0x1907, GL_SRGB8=0x8c41, GL_DEPTH_TEST=0x0b71,
    GL_COLOR_BUFFER_BIT=0x4000, GL_DEPTH_BUFFER_BIT=0x0100, GL_TRIANGLES=4,
    GL_TEXTURE0=0x84c0, GL_TEXTURE1=0x84c1, GL_TEXTURE_WRAP_S=0x2802, GL_TEXTURE_WRAP_T=0x2803,
    GL_TEXTURE2=0x84c2, GL_TEXTURE_WRAP_R=0x8072, GL_TEXTURE_COMPARE_FUNC=0x884d,
    GL_CLAMP_TO_EDGE=0x812f, GL_TEXTURE_COMPARE_MODE=0x884c, GL_COMPARE_REF_TO_TEXTURE=0x884e,
    GL_TEXTURE_CUBE_MAP=0x8513, GL_TEXTURE_CUBE_MAP_POSITIVE_X=0x8515, GL_NEAREST=0x2600,
    GL_DEPTH_COMPONENT32F=0x8cac, GL_LESS=0x0201, GL_GREATER=0x0204, GL_GEQUAL=0x0206,
    GL_DEPTH_COMPONENT24=0x81a6, GL_DEPTH_COMPONENT=0x1902, GL_UNSIGNED_INT=0x1405,
    GL_FRAMEBUFFER=0x8d40, GL_FRAMEBUFFER_COMPLETE=0x8cd5, GL_DEPTH_ATTACHMENT=0x8d00,
    SHADOW_SIDE=2048, POINT_SHADOW_SIDE=512, POINT_SHADOW_FACES=6,
    // 240 MiB static VBO and at most one run per triangle.
    MAX_VERTICES=10*1024*1024-1, MAX_MODELS=4096
};

typedef struct { float xyz[3], uv[2]; byte rgb[4]; } Vertex;
_Static_assert(sizeof(Vertex)==24, "EGL vertex key has no padding");
typedef struct { uint image, first, count, model; } Run;
typedef struct { float matrix[16], lo[3], hi[3], tint[3]; Vertex *morph; uint first, count; } Model;
typedef struct {
    void *lib;
    EH display, context, surface;
    char identity[1024];
    int identity_len;
    int w, h, initialized, current, uploaded, matrix, textured;
    uint lit_program, depth_program;
    int light_matrix, depth_matrix, lit_model, lit_tint, depth_model, light_power, authored_light;
    double toward_light[3];
    float radiance[3];
    int has_point, point_position, point_power;
    float point[4], point_radiance[3];
    int point_shadow_dirty, point_near, point_depth_matrix, point_depth_model, point_depth_origin;
    uint point_depth_program, point_map, point_fbo;
    uint shadow_fbo, model_count, model_capacity;
    Model *models;
    int shadow_dirty;
    byte *row;
    Vertex *vertices;
    uint vbo, morph_count;
    Run *runs;
    uint count, capacity, nruns, run_capacity, images[BF_PREVIEW_TEXTURE_LIMIT+1];
    int indexed;
#define DECL_EGL(r, n, a) r (*egl##n) a;
    EGL_API(DECL_EGL)
#undef DECL_EGL
#define DECL_GL(r, n, a) r (*gl##n) a;
    GL_API(DECL_GL)
#undef DECL_GL
} Egl;

static const char vs[] =
    "layout(location=0) in vec3 position; layout(location=1) in vec2 uv;\n"
    "layout(location=2) in vec3 base; uniform mat4 camera, model; uniform vec3 tint;\n"
    "out vec3 world; out vec2 texcoord; flat out vec3 rgb;\n"
    "void main(){ vec4 p=vec4(position,1.0); if(INSTANCED) p=model*p;\n"
    " world=p.xyz; texcoord=vec2(uv.x,1.0-uv.y); rgb=INSTANCED ? base*tint : base; gl_Position=camera*p; }\n";
// Used both for the light camera and direct shading.
#define LIGHT_X 0.36
#define LIGHT_Y -0.25
static const char lit_header[] =
    "in vec3 world; in vec2 texcoord; flat in vec3 rgb; out vec4 pixel;\n"
    "uniform bool textured; uniform sampler2D albedo; uniform sampler2DShadow shadow;\n"
    "uniform mat4 lightMatrix; uniform vec3 lightPower;\n";
static const char lit_body[] =
    "vec3 linearize(vec3 v){ return mix(v/12.92,pow((v+0.055)/1.055,vec3(2.4)),greaterThan(v,vec3(0.04045))); }\n"
    "void main(){ vec3 n=normalize(cross(dFdx(world),dFdy(world)));\n"
    " float cosine=abs(dot(n,normalize(vec3(lightMatrix[0][2],lightMatrix[1][2],lightMatrix[2][2]))));\n"
    " vec3 q=(lightMatrix*vec4(world,1.0)).xyz*0.5+0.5;\n"
    " float visibility=texture(shadow,vec3(q.xy,q.z-(0.0004+0.0013*(1.0-cosine))));\n"
    " vec3 base=textured ? texture(albedo,texcoord).rgb : linearize(rgb);\n"
    " if(textured && INSTANCED) base*=linearize(rgb);\n"
    " vec3 lit=base*(0.39+0.61*cosine*visibility);\n"
    " if(AUTHORED_LIGHT) lit=min(base*(0.39+lightPower*(cosine*visibility)),vec3(1.0));\n";
static const char point_header[] =
    "uniform vec4 pointAndRange; uniform vec3 pointPower;\n"
    "uniform samplerCubeShadow pointShadow; uniform float pointNear;\n";
static const char point_body[] =
    " {\n"
    "  if(!AUTHORED_LIGHT) lit=base*0.39;\n"
    "  vec3 delta=pointAndRange.xyz-world; float distance2=dot(delta,delta);\n"
    "  float d=sqrt(distance2), range=pointAndRange.w;\n"
    "  if(range==0.0 || d<range){\n"
    "   float ratio=range>0.0 ? d/range : 0.0; float r2=ratio*ratio;\n"
    "   float cutoff=1.0-r2*r2;\n"
    "   float cosine=abs(dot(n,delta))/max(d,0.0001);\n"
    "   float weight=cosine*cutoff*cutoff/max(distance2,0.01);\n"
    "   vec3 axes=abs(delta); float faceDistance=max(max(axes.x,axes.y),axes.z);\n"
    "   float visibility=1.0;\n"
    "   if(faceDistance>pointNear){\n"
    "    float bias=0.003+0.02*(1.0-cosine);\n"
    "    float reference=pointNear/max(faceDistance*(1.0-bias),pointNear);\n"
    "    visibility=texture(pointShadow,vec4(-delta,reference));\n"
    "   }\n"
    "   lit=min(lit+base*pointPower*(weight*visibility),vec3(1.0));\n"
    "  }\n"
    " }\n";
static const char lit_output[] =
    " pixel=vec4(mix(lit*12.92,1.055*pow(lit,vec3(1.0/2.4))-0.055,greaterThan(lit,vec3(0.0031308))),1.0); }\n";
static const char depth_vs[] =
    "layout(location=0) in vec3 position; uniform mat4 camera, model;\n"
    "void main(){ vec4 p=vec4(position,1.0); if(INSTANCED) p=model*p; gl_Position=camera*p; }\n";
static const char depth_fs[] = "void main(){}\n";
static const char point_depth_vs[] =
    "layout(location=0) in vec3 position; uniform mat4 camera, model; uniform vec4 originNear;\n"
    "void main(){ vec4 p=vec4(position,1.0); if(INSTANCED) p=model*p;\n"
    " gl_Position=camera*vec4(p.xyz-originNear.xyz,1.0); }\n";
// Reciprocal face depth, independent of the far plane. Float reversed depth
// preserves relative precision even for large or omitted point ranges.
static const char point_depth_fs[] =
    "uniform vec4 originNear; void main(){ gl_FragDepth=originNear.w*gl_FragCoord.w; }\n";

static int has_shadow(const Egl *e) { return e->authored_light || !e->has_point; }

static uint compile(Egl *e, uint type, const char *source) {
    uint shader=e->glCreateShader(type);
    if (!shader) return 0;
    // Keep baked-scene shaders free of per-vertex transform branches.
    const char *parts[8]={"#version 330 core\n",
        e->model_count ? "#define INSTANCED true\n" : "#define INSTANCED false\n",
        e->authored_light ? "#define AUTHORED_LIGHT true\n" : "#define AUTHORED_LIGHT false\n"};
    int count=3;
    if (source) parts[count++]=source;
    else {
        // Preserve the exact baked/non-point shader source and its driver cache key.
        parts[count++]=lit_header;
        if (e->has_point) parts[count++]=point_header;
        parts[count++]=lit_body;
        if (e->has_point) parts[count++]=point_body;
        parts[count++]=lit_output;
    }
    e->glShaderSource(shader,count,parts,NULL);
    e->glCompileShader(shader);
    int ok=0;
    e->glGetShaderiv(shader,GL_COMPILE_STATUS,&ok);
    if (!ok) {
        char log[1024]={0};
        e->glGetShaderInfoLog(shader,sizeof(log),NULL,log);
        fprintf(stderr,"bloodforge EGL shader: %s\n",log);
        e->glDeleteShader(shader);
    }
    return ok ? shader : 0;
}

static uint program(Egl *e, const char *vertex, const char *fragment) {
    uint v=compile(e,GL_VERTEX_SHADER,vertex), f=compile(e,GL_FRAGMENT_SHADER,fragment);
    if (!v || !f) return 0; // context owns any remaining objects on failure
    uint p=e->glCreateProgram();
    if (!p) return 0;
    e->glAttachShader(p,v); e->glAttachShader(p,f);
    e->glDeleteShader(v); e->glDeleteShader(f);
    e->glLinkProgram(p);
    int ok=0;
    e->glGetProgramiv(p,GL_LINK_STATUS,&ok);
    if (!ok) {
        char log[1024]={0};
        e->glGetProgramInfoLog(p,sizeof(log),NULL,log);
        fprintf(stderr,"bloodforge EGL program: %s\n",log);
        return 0;
    }
    return p;
}

static int setup_shader(Egl *e) {
    e->lit_program=program(e,vs,NULL);
    if (!e->lit_program) return 0;
    if (has_shadow(e)) {
        e->depth_program=program(e,depth_vs,depth_fs);
        if (!e->depth_program) return 0;
        e->depth_matrix=e->glGetUniformLocation(e->depth_program,"camera");
        e->depth_model=e->glGetUniformLocation(e->depth_program,"model");
    }
    if (e->has_point) {
        e->point_depth_program=program(e,point_depth_vs,point_depth_fs);
        if (!e->point_depth_program) return 0;
        e->point_depth_matrix=e->glGetUniformLocation(e->point_depth_program,"camera");
        e->point_depth_model=e->glGetUniformLocation(e->point_depth_program,"model");
        e->point_depth_origin=e->glGetUniformLocation(e->point_depth_program,"originNear");
    }
    e->glUseProgram(e->lit_program);
    e->matrix=e->glGetUniformLocation(e->lit_program,"camera");
    e->textured=e->glGetUniformLocation(e->lit_program,"textured");
    e->light_matrix=e->glGetUniformLocation(e->lit_program,"lightMatrix");
    e->light_power=e->glGetUniformLocation(e->lit_program,"lightPower");
    e->point_position=e->glGetUniformLocation(e->lit_program,"pointAndRange");
    e->point_power=e->glGetUniformLocation(e->lit_program,"pointPower");
    e->lit_model=e->glGetUniformLocation(e->lit_program,"model");
    e->lit_tint=e->glGetUniformLocation(e->lit_program,"tint");
    e->glUniform1i(e->glGetUniformLocation(e->lit_program,"albedo"),0);
    e->glUniform1i(e->glGetUniformLocation(e->lit_program,"shadow"),1);
    if (e->has_point) {
        e->point_near=e->glGetUniformLocation(e->lit_program,"pointNear");
        int sampler=e->glGetUniformLocation(e->lit_program,"pointShadow");
        if (sampler<0 || e->point_near<0 || e->point_depth_matrix<0 || e->point_depth_origin<0 ||
            (e->model_count && e->point_depth_model<0)) return 0;
        e->glUniform1i(sampler,2);
    }
    return e->matrix>=0 && e->textured>=0 &&
           (!has_shadow(e) || (e->light_matrix>=0 && e->depth_matrix>=0 && (!e->model_count || e->depth_model>=0))) &&
           (!e->authored_light || e->light_power>=0) &&
           (!e->has_point || (e->point_position>=0 && e->point_power>=0)) &&
           (!e->model_count || (e->lit_model>=0 && e->lit_tint>=0));
}

static void release_display(Egl *e) {
    if (e->current) e->eglMakeCurrent(e->display,NULL,NULL,NULL);
    if (e->surface) e->eglDestroySurface(e->display,e->surface);
    if (e->context) e->eglDestroyContext(e->display,e->context);
    if (e->initialized) e->eglTerminate(e->display);
    e->display=e->surface=e->context=NULL;
    e->current=e->initialized=0;
}

uint32_t bf_egl_identity(uint64_t id,uint8_t *out,size_t capacity) {
    Egl *e=(Egl *)(uintptr_t)id;
    if (!e || !out || e->identity_len<=0 || (size_t)e->identity_len>=sizeof e->identity ||
        (size_t)e->identity_len>capacity) return 0;
    memcpy(out,e->identity,(size_t)e->identity_len);
    return (uint32_t)e->identity_len;
}

void bf_egl_close(uint64_t id) {
    Egl *e=(Egl *)(uintptr_t)id;
    if (!e) return;
    release_display(e);
    if (e->lib) dlclose(e->lib);
    for (uint i=0;i<e->model_count;++i) free(e->models[i].morph);
    free(e->row); free(e->vertices); free(e->runs); free(e->models); free(e);
}

static int has_extension(const char *list,const char *name) {
    if (!list) return 0;
    const size_t n=strlen(name);
    for (const char *s=list; (s=strstr(s,name)); s+=n)
        if ((s==list || s[-1]==' ') && (s[n]==' ' || !s[n])) return 1;
    return 0;
}

uint64_t bf_egl_open_with_status(uint32_t backend,uint32_t w,uint32_t h,BfEglOpenStatus *status) {
    *status=BF_EGL_OPEN_FAILED;
    if ((backend!=1 && backend!=2) || !w || !h || w>8192 || h>8192) return 0;
    Egl *e=calloc(1,sizeof *e);
    if (!e) return 0;
    const char *failure="libEGL.so.1 or required EGL entry points unavailable";
    *status=BF_EGL_OPEN_RUNTIME_UNAVAILABLE;
    e->lib=dlopen("libEGL.so.1",RTLD_NOW|RTLD_LOCAL);
    if (!e->lib) goto fail;
#define LOAD_EGL(r,n,a) if (!(e->egl##n=(r (*)a)dlsym(e->lib,"egl" #n))) goto fail;
    EGL_API(LOAD_EGL)
#undef LOAD_EGL
    *status=BF_EGL_OPEN_DEVICE_UNAVAILABLE;
    uint (*devices)(int,EH *,int *)=(uint (*)(int,EH *,int *))e->eglGetProcAddress("eglQueryDevicesEXT");
    const char *(*query)(EH,int)=(const char *(*)(EH,int))e->eglGetProcAddress("eglQueryDeviceStringEXT");
    EH (*platform)(uint,void *,const int *)=(EH (*)(uint,void *,const int *))e->eglGetProcAddress("eglGetPlatformDisplayEXT");
    EH choices[32];
    int count=0;
    failure="EGL device enumeration unavailable";
    if (!devices || !query || !platform || !devices(32,choices,&count) || count<0 || count>32) goto fail;
    const int pixels[]={EGL_SURFACE_TYPE,EGL_PBUFFER_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_BIT,
        EGL_RED_SIZE,8,EGL_GREEN_SIZE,8,EGL_BLUE_SIZE,8,EGL_DEPTH_SIZE,24,EGL_NONE};
    const int core[]={EGL_CONTEXT_MAJOR_VERSION,3,EGL_CONTEXT_MINOR_VERSION,3,
        EGL_CONTEXT_OPENGL_PROFILE_MASK,EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT,EGL_NONE};
    const int size[]={EGL_WIDTH,(int)w,EGL_HEIGHT,(int)h,EGL_NONE};
    failure=backend==1 ? "no accessible hardware EGL DRM render node" : "no EGL software device";
    for (int i=0;i<count;++i) {
        const char *ext=query(choices[i],EGL_EXTENSIONS);
        int software=has_extension(ext,"EGL_MESA_device_software");
        if (software!=(backend==2)) continue;
        const char *node=has_extension(ext,"EGL_EXT_device_drm_render_node") ? query(choices[i],EGL_DRM_RENDER_NODE_FILE_EXT) : NULL;
        struct stat st;
        if (!software && (!node || strncmp(node,"/dev/dri/renderD",16) || stat(node,&st) ||
                          !S_ISCHR(st.st_mode) || access(node,R_OK|W_OK))) continue;
        int major=0,minor=0,nconfigs=0;
        EH config=NULL;
        e->display=platform(EGL_PLATFORM_DEVICE_EXT,choices[i],NULL);
        if (!e->display || !e->eglInitialize(e->display,&major,&minor)) goto next_device;
        e->initialized=1;
        // An initialized EGL display need not support the requested GL context or pbuffer.
        failure="unable to create an EGL OpenGL 3.3 core pbuffer";
        if (!e->eglBindAPI(EGL_OPENGL_API) || !e->eglChooseConfig(e->display,pixels,&config,1,&nconfigs) ||
            nconfigs!=1) goto next_device;
        e->context=e->eglCreateContext(e->display,config,NULL,core);
        if (!e->context) goto next_device;
        e->surface=e->eglCreatePbufferSurface(e->display,config,size);
        if (!e->surface || !e->eglQuerySurface(e->display,e->surface,EGL_WIDTH,&e->w) ||
            !e->eglQuerySurface(e->display,e->surface,EGL_HEIGHT,&e->h) || e->w!=(int)w || e->h!=(int)h ||
            !e->eglMakeCurrent(e->display,e->surface,e->surface,e->context)) goto next_device;
        e->current=1;
        failure="required OpenGL entry points unavailable";
#define LOAD_GL(r,n,a) if (!(e->gl##n=(r (*)a)e->eglGetProcAddress("gl" #n))) goto next_device;
        GL_API(LOAD_GL)
#undef LOAD_GL
        const char *renderer=(const char *)e->glGetString(GL_RENDERER);
        const char *version=(const char *)e->glGetString(GL_VERSION);
        failure="EGL OpenGL renderer or version unavailable";
        if (!renderer || !version) goto next_device;
        failure="EGL hardware request did not obtain a hardware OpenGL renderer";
        if (backend==1 &&
            (strstr(renderer,"llvmpipe") || strstr(renderer,"softpipe") || strstr(renderer,"Software Rasterizer") ||
             strstr(renderer,"SwiftShader") || strstr(renderer,"lavapipe"))) goto next_device;
        failure="unable to initialize EGL OpenGL state";
        e->glPixelStorei(GL_UNPACK_ALIGNMENT,1);
        e->glPixelStorei(GL_PACK_ALIGNMENT,1);
        e->glViewport(0,0,e->w,e->h);
        e->glEnable(GL_DEPTH_TEST);
        e->glClearColor(28.f/255,32.f/255,40.f/255,1);
        if (e->glGetError()) goto next_device;
        failure="unable to allocate the EGL readback buffer";
        e->row=malloc((size_t)w*3);
        if (!e->row) { *status=BF_EGL_OPEN_FAILED; goto fail; }
        e->identity_len=snprintf(e->identity,sizeof e->identity,"%u/%d.%d/%s%c%s%c%s",
                                 backend,major,minor,version,0,renderer,0,node?node:"none");
        fprintf(stderr,"bloodforge stage: EGL %s %d.%d; OpenGL %s; renderer %s; DRM render node %s\n",
                backend==1?"hardware":"software",major,minor,version,renderer,node?node:"none");
        *status=BF_EGL_OPEN_OK;
        return (uintptr_t)e;
next_device:
        release_display(e);
    }
fail:
    fprintf(stderr,"bloodforge stage: %s\n",failure);
    bf_egl_close((uintptr_t)e);
    return 0;
}

uint64_t bf_egl_open(uint32_t backend,uint32_t w,uint32_t h) {
    BfEglOpenStatus status;
    return bf_egl_open_with_status(backend,w,h,&status);
}

static void *reserve(void *old,uint *capacity,uint size,uint limit,size_t stride) {
    if (size<=*capacity) return old;
    if (size>limit) return NULL;
    uint next=*capacity ? *capacity*2 : 256;
    if (next>limit) next=limit;
    if (next<size) next=size;
    void *p=realloc(old,(size_t)next*stride);
    if (p) *capacity=next;
    return p;
}

// Append the next model while staging, or update an existing transform.
uint32_t bf_egl_model(uint64_t id,uint32_t index,const double *rows,size_t n) {
    Egl *e=(Egl *)(uintptr_t)id;
    if (n!=12 || (e->uploaded ? index>=e->model_count : index!=e->model_count)) return 0;
    float matrix[16]={0};
    matrix[15]=1;
    for (uint j=0;j<3;++j) for (uint k=0;k<4;++k) {
        const double x=rows[4*j+k];
        if (!isfinite(x) || fabs(x)>1e13) return 0;
        matrix[4*k+j]=(float)x;
    }
    if (!e->uploaded) {
        if (!index && e->count) return 0; // do not mix staged coordinate conventions
        Model *models=reserve(e->models,&e->model_capacity,index+1,MAX_MODELS,sizeof *models);
        if (!models) return 0;
        e->models=models;
        e->models[index]=(Model){.first=e->count,.tint={1,1,1},.lo={FLT_MAX,FLT_MAX,FLT_MAX},.hi={-FLT_MAX,-FLT_MAX,-FLT_MAX}};
        ++e->model_count;
    }
    if (memcmp(e->models[index].matrix,matrix,sizeof matrix)) {
        memcpy(e->models[index].matrix,matrix,sizeof matrix);
        e->shadow_dirty=1;
        if (e->has_point) e->point_shadow_dirty=1;
    }
    return 1;
}

uint32_t bf_egl_triangle(uint64_t id,uint64_t scene,const double *a,size_t n,uint32_t rgb,uint32_t material) {
    Egl *e=(Egl *)(uintptr_t)id;
    if (e->uploaded || n!=15) return 0;
    for (size_t i=0;i<n;++i) if (!isfinite(a[i]) || fabs(a[i])>1e13) return 0;
    uint image=0;
    if (material) {
        const byte *pixels=NULL;
        int w=0,h=0;
        image=bf_preview_texture_view(scene,material,&pixels,&w,&h);
        if (!image || image>BF_PREVIEW_TEXTURE_LIMIT) return 0;
        if (!e->images[image]) {
            e->glGenTextures(1,&e->images[image]);
            e->glBindTexture(GL_TEXTURE_2D,e->images[image]);
            e->glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR);
            e->glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
            // Texture wrap defaults to repeat; the shader converts Blender V.
            e->glTexImage2D(GL_TEXTURE_2D,0,GL_SRGB8,w,h,0,GL_RGB,GL_UNSIGNED_BYTE,pixels);
            if (!e->images[image] || e->glGetError()) return 0;
        }
    }
    Vertex *v=reserve(e->vertices,&e->capacity,e->count+3,MAX_VERTICES,sizeof *v);
    if (!v) return 0;
    e->vertices=v;
    const uint model=e->model_count; // zero denotes baked world coordinates
    if (model && e->models[model-1].morph) return 0; // registered span is frozen
    if (!e->nruns || e->runs[e->nruns-1].image!=image || e->runs[e->nruns-1].model!=model) {
        Run *runs=reserve(e->runs,&e->run_capacity,e->nruns+1,MAX_VERTICES/3,sizeof *runs);
        if (!runs) return 0;
        e->runs=runs;
        e->runs[e->nruns++]=(Run){image,e->count,0,model};
    }
    for (size_t k=0;k<3;++k) {
        v[e->count++]=(Vertex){{(float)a[3*k],(float)a[3*k+1],(float)a[3*k+2]},
                               {(float)a[9+2*k],(float)a[10+2*k]},
                               {(byte)(rgb>>16),(byte)(rgb>>8),(byte)rgb,255}};
        if (model) {
            Model *m=&e->models[model-1];
            ++m->count;
            for (uint j=0;j<3;++j) {
                const float value=v[e->count-1].xyz[j];
                if (value<m->lo[j]) m->lo[j]=value;
                if (value>m->hi[j]) m->hi[j]=value;
            }
        }
    }
    e->runs[e->nruns-1].count+=3;
    return 1;
}

uint32_t bf_egl_sun(uint64_t id,const double *values,size_t n) {
    Egl *e=(Egl *)(uintptr_t)id;
    if (n!=6 || (e->uploaded && !e->authored_light)) return 0;
    double length=hypot(hypot(values[0],values[1]),values[2]);
    if (!(length>0 && isfinite(length))) return 0;
    double direction[3];
    float radiance[3];
    for (int i=0;i<3;++i) {
        if (!(values[3+i]>=0 && isfinite(values[3+i]))) return 0;
        direction[i]=values[i]/length;
        radiance[i]=(float)fmin(values[3+i],FLT_MAX/4);
    }
    if (!e->authored_light || memcmp(e->toward_light,direction,sizeof(direction)) ||
        memcmp(e->radiance,radiance,sizeof(radiance))) {
        memcpy(e->toward_light,direction,sizeof(direction));
        memcpy(e->radiance,radiance,sizeof(radiance));
        e->shadow_dirty=1;
        e->authored_light=1;
    }
    return 1;
}

uint32_t bf_egl_point(uint64_t id,const double *values,size_t n) {
    Egl *e=(Egl *)(uintptr_t)id;
    if (n!=7 || (e->uploaded && !e->has_point)) return 0;
    const double range=values[6];
    if (!(range>=0 && isfinite(range))) return 0;
    for (int i=0;i<3;++i) {
        if (!isfinite(values[i]) || fabs(values[i])>1e13 ||
            !(values[3+i]>=0 && isfinite(values[3+i]))) return 0;
    }
    // Zero denotes an omitted range. Keep a positive range positive in GLSL.
    const float point[4]={(float)values[0],(float)values[1],(float)values[2],
                         range==0 ? 0 : (float)fmin(fmax(range,FLT_MIN),FLT_MAX)};
    if (!e->has_point || memcmp(e->point,point,sizeof point)) {
        memcpy(e->point,point,sizeof point);
        e->point_shadow_dirty=1;
    }
    for (int i=0;i<3;++i) {
        e->point_radiance[i]=(float)fmin(values[3+i],FLT_MAX/128);
    }
    e->has_point=1;
    return 1;
}

static int light_projection(const Egl *e,float matrix[16]) {
    // Three perpendicular axes. Keep light-facing geometry nearest in Z.
    double axis[3][3]={{1,0,-LIGHT_X},{-LIGHT_X*LIGHT_Y,1+LIGHT_X*LIGHT_X,-LIGHT_Y},
                       {-LIGHT_X,-LIGHT_Y,-1}};
    if (e->authored_light) {
        double x=-e->toward_light[0], y=-e->toward_light[1], z=-e->toward_light[2];
        axis[2][0]=x; axis[2][1]=y; axis[2][2]=z;
        // Cross with a world axis that is not nearly parallel to the light.
        const int use_y=fabs(y)<.9;
        const double right[3]={use_y ? z : 0, use_y ? 0 : -z, use_y ? -x : y};
        memcpy(axis[0],right,sizeof(right));
        axis[1][0]=y*right[2]-z*right[1];
        axis[1][1]=z*right[0]-x*right[2];
        axis[1][2]=x*right[1]-y*right[0];
    }
    for (int j=0;j<3;++j) {
        double lo=e->count ? DBL_MAX : -1,hi=e->count ? -DBL_MAX : 1;
        for (uint i=0;!e->model_count && i<e->count;++i) {
            const float *p=e->vertices[i].xyz;
            const double x=axis[j][0]*p[0]+axis[j][1]*p[1]+axis[j][2]*p[2];
            if (x<lo) lo=x;
            if (x>hi) hi=x;
        }
        // Fit moving models from their local bounds, not a second vertex pass.
        for (uint i=0;i<e->model_count;++i) {
            const Model *m=&e->models[i];
            if (m->lo[0]>m->hi[0]) continue;
            for (uint corner=0;corner<8;++corner) {
                double p[3];
                for (uint k=0;k<3;++k) p[k]=(corner & (1u<<k)) ? m->hi[k] : m->lo[k];
                double x=0;
                for (uint k=0;k<3;++k) {
                    const double v=m->matrix[k]*p[0]+m->matrix[4+k]*p[1]+m->matrix[8+k]*p[2]+m->matrix[12+k];
                    if (fabs(v)>1e13) return 0;
                    x+=axis[j][k]*v;
                }
                if (x<lo) lo=x;
                if (x>hi) hi=x;
            }
        }
        const double inv=1/fmax((hi-lo)*.501, .00001);
        for (int k=0;k<3;++k) matrix[4*k+j]=(float)(axis[j][k]*inv);
        matrix[12+j]=(float)(-(hi+lo)*.5*inv);
    }
    matrix[3]=matrix[7]=matrix[11]=0;
    matrix[15]=1;
    return 1;
}

static int setup_shadow(Egl *e) {
    uint map=0;
    e->glActiveTexture(GL_TEXTURE1);
    e->glGenTextures(1,&map);
    e->glBindTexture(GL_TEXTURE_2D,map);
    e->glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR);
    e->glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    e->glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
    e->glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
    e->glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_COMPARE_MODE,GL_COMPARE_REF_TO_TEXTURE);
    e->glTexImage2D(GL_TEXTURE_2D,0,GL_DEPTH_COMPONENT24,SHADOW_SIDE,SHADOW_SIDE,0,GL_DEPTH_COMPONENT,GL_UNSIGNED_INT,NULL);
    e->glGenFramebuffers(1,&e->shadow_fbo);
    if (!map || !e->shadow_fbo) return 0;
    e->glBindFramebuffer(GL_FRAMEBUFFER,e->shadow_fbo);
    e->glFramebufferTexture2D(GL_FRAMEBUFFER,GL_DEPTH_ATTACHMENT,GL_TEXTURE_2D,map,0);
    e->glDrawBuffer(0); e->glReadBuffer(0); // GL_NONE for depth-only FBO
    return e->glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE;
}

static void attach_point_face(Egl *e,int face) {
    e->glFramebufferTexture2D(GL_FRAMEBUFFER,GL_DEPTH_ATTACHMENT,GL_TEXTURE_CUBE_MAP_POSITIVE_X+face,e->point_map,0);
}

static int setup_point_shadow(Egl *e) {
    // At most one 6 MiB cubemap per project context; freed with that context.
    e->glGenTextures(1,&e->point_map);
    e->glGenFramebuffers(1,&e->point_fbo);
    if (!e->point_map || !e->point_fbo) return 0;
    e->glActiveTexture(GL_TEXTURE2);
    e->glBindTexture(GL_TEXTURE_CUBE_MAP,e->point_map);
    const uint target=GL_TEXTURE_CUBE_MAP;
    e->glTexParameteri(target,GL_TEXTURE_MIN_FILTER,GL_NEAREST);
    e->glTexParameteri(target,GL_TEXTURE_MAG_FILTER,GL_NEAREST);
    e->glTexParameteri(target,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
    e->glTexParameteri(target,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
    e->glTexParameteri(target,GL_TEXTURE_WRAP_R,GL_CLAMP_TO_EDGE);
    e->glTexParameteri(target,GL_TEXTURE_COMPARE_MODE,GL_COMPARE_REF_TO_TEXTURE);
    e->glTexParameteri(target,GL_TEXTURE_COMPARE_FUNC,GL_GEQUAL);
    // Define the complete cube before testing framebuffer attachments. Some
    // drivers reject even a defined face while the other faces are missing.
    for (int face=0;face<POINT_SHADOW_FACES;++face)
        e->glTexImage2D(GL_TEXTURE_CUBE_MAP_POSITIVE_X+face,0,GL_DEPTH_COMPONENT32F,
                        POINT_SHADOW_SIDE,POINT_SHADOW_SIDE,0,GL_DEPTH_COMPONENT,GL_FLOAT,NULL);
    e->glBindFramebuffer(GL_FRAMEBUFFER,e->point_fbo);
    e->glDrawBuffer(0); e->glReadBuffer(0);
    for (int face=0;face<POINT_SHADOW_FACES;++face) {
        attach_point_face(e,face);
        if (e->glCheckFramebufferStatus(GL_FRAMEBUFFER)!=GL_FRAMEBUFFER_COMPLETE) return 0;
    }
    return !e->glGetError();
}

static uint vertex_hash(const Vertex *v) {
    uint64_t word[3];
    memcpy(word,v,sizeof word);
    uint64_t h=word[0]*UINT64_C(0x9e3779b185ebca87) ^ word[1]*UINT64_C(0xc2b2ae3d27d4eb4f) ^
               word[2]*UINT64_C(0x165667b19e3779f9);
    h=(h^(h>>33))*UINT64_C(0xff51afd7ed558ccd);
    return (uint)(h^(h>>33));
}

// Operate only on baked vertices. Map every corner to its first identical
// position/UV/color tuple before modifying the stream; runs and order stay as-is.
static uint *index_baked_vertices(Egl *e,uint *vertex_count) {
    if (e->model_count || e->count<12) return NULL;
    // MAX_VERTICES limits scratch to 64 MiB of slots plus 40 MiB of indices.
    // Require at least half the corners to reuse a vertex, keeping the table at
    // at most half load and reducing resident vertex+index bytes by at least 1/3.
    uint slots=1;
    while (slots<e->count) slots*=2;
    uint *table=calloc(slots,sizeof *table), *indices=malloc((size_t)e->count*sizeof *indices);
    if (!table || !indices) goto decline;
    const uint mask=slots-1, limit=e->count/2;
    uint unique=0;
    for (uint i=0;i<e->count;++i) {
        uint slot=vertex_hash(e->vertices+i)&mask;
        for (uint probes=0;;++probes,slot=(slot+1)&mask) {
            if (probes==64) goto decline;
            if (!table[slot]) {
                if (++unique>limit) goto decline;
                indices[i]=i;
                table[slot]=i+1;
                break;
            }
            const uint rep=table[slot]-1;
            if (!memcmp(e->vertices+rep,e->vertices+i,sizeof(Vertex))) {
                indices[i]=rep;
                break;
            }
        }
    }
    free(table);
    uint write=0;
    for (uint i=0;i<e->count;++i) {
        const uint rep=indices[i];
        if (rep==i) {
            e->vertices[write]=e->vertices[i];
            indices[i]=write++;
        } else indices[i]=indices[rep];
    }
    *vertex_count=write;
    return indices;

decline:
    free(table);
    free(indices);
    return NULL;
}

static void draw_triangles(const Egl *e,uint first,uint count) {
    if (e->indexed)
        e->glDrawElements(GL_TRIANGLES,(int)count,GL_UNSIGNED_INT,(void *)((uintptr_t)first*sizeof(uint)));
    else e->glDrawArrays(GL_TRIANGLES,(int)first,(int)count);
}

static void draw_depth_geometry(const Egl *e,int model_uniform) {
    if (!e->model_count) draw_triangles(e,0,e->count);
    else {
        for (uint i=0;i<e->nruns;++i) {
            const Run *r=&e->runs[i];
            if (!i || r->model!=e->runs[i-1].model)
                e->glUniformMatrix4fv(model_uniform,1,0,e->models[r->model-1].matrix);
            e->glDrawArrays(GL_TRIANGLES,(int)r->first,(int)r->count);
        }
    }
}

static void draw_shadow(Egl *e,const float p[16]) {
    e->glBindFramebuffer(GL_FRAMEBUFFER,e->shadow_fbo);
    e->glViewport(0,0,SHADOW_SIDE,SHADOW_SIDE);
    e->glUseProgram(e->depth_program);
    e->glUniformMatrix4fv(e->depth_matrix,1,0,p);
    e->glClear(GL_DEPTH_BUFFER_BIT);
    draw_depth_geometry(e,e->depth_model);
    e->glBindFramebuffer(GL_FRAMEBUFFER,0);
    e->glViewport(0,0,e->w,e->h);
    e->glActiveTexture(GL_TEXTURE0);
    e->glUseProgram(e->lit_program);
    e->glUniformMatrix4fv(e->light_matrix,1,0,p);
    if (e->authored_light) e->glUniform3fv(e->light_power,1,e->radiance);
}

static void draw_point_shadow(Egl *e) {
    // Right, up and forward axes in OpenGL cube sampling order. A 90 degree
    // projection needs no xy scaling.
    static const int axes[POINT_SHADOW_FACES][3][3]={
        {{0,0,-1},{0,-1,0},{1,0,0}}, {{0,0,1},{0,-1,0},{-1,0,0}},
        {{1,0,0},{0,0,1},{0,1,0}}, {{1,0,0},{0,0,-1},{0,-1,0}},
        {{1,0,0},{0,-1,0},{0,0,1}}, {{-1,0,0},{0,-1,0},{0,0,-1}}
    };
    const double range=e->point[3];
    const double near=range>0 ? fmax(1e-6,fmin(1e-3,range*.01)) : 1e-3;
    // Infinite far plane when omitted; a finite range bounds caster clipping.
    const double extra=range>near ? 2*near/(range-near) : 0;
    const float origin[4]={e->point[0],e->point[1],e->point[2],(float)near};
    e->glBindFramebuffer(GL_FRAMEBUFFER,e->point_fbo);
    e->glViewport(0,0,POINT_SHADOW_SIDE,POINT_SHADOW_SIDE);
    e->glUseProgram(e->point_depth_program);
    e->glUniform4fv(e->point_depth_origin,1,origin);
    e->glClearDepth(0);
    e->glDepthFunc(GL_GREATER);
    for (int face=0;face<POINT_SHADOW_FACES;++face) {
        attach_point_face(e,face);
        e->glClear(GL_DEPTH_BUFFER_BIT);
        if (range>0 && range<=near) continue;
        float p[16]={0};
        for (int k=0;k<3;++k) {
            p[4*k]=(float)axes[face][0][k];
            p[4*k+1]=(float)axes[face][1][k];
            p[4*k+2]=(float)((1+extra)*axes[face][2][k]);
            p[4*k+3]=(float)axes[face][2][k];
        }
        p[14]=(float)(-near*(2+extra));
        e->glUniformMatrix4fv(e->point_depth_matrix,1,0,p);
        draw_depth_geometry(e,e->point_depth_model);
    }
    e->glDepthFunc(GL_LESS);
    e->glClearDepth(1);
    e->glBindFramebuffer(GL_FRAMEBUFFER,0);
    e->glViewport(0,0,e->w,e->h);
    e->glActiveTexture(GL_TEXTURE0);
    e->glUseProgram(e->lit_program);
    e->glUniform1f(e->point_near,origin[3]);
    e->point_shadow_dirty=0;
}

uint32_t bf_egl_tint(uint64_t id,uint32_t index,uint32_t rgb) {
    Egl *e=(Egl *)(uintptr_t)id;
    if (index>=e->model_count) return 0;
    for (uint i=0;i<3;++i) e->models[index].tint[i]=((rgb>>(16-8*i))&255)/255.f;
    return 1;
}

// Freeze only deforming runs, whose corner order must stay unchanged.
// Subsequent updates replace XYZ in that subrange without changing UV or color.
uint32_t bf_egl_morph(uint64_t id,uint32_t index,const double *xyz,size_t n) {
    Egl *e=(Egl *)(uintptr_t)id;
    if (index>=e->model_count) return 0;
    Model *m=&e->models[index];
    if (!m->count || n!=(size_t)m->count*3) return 0;
    if (!e->uploaded) {
        if (m->morph || m->count>3000000-e->morph_count) return 0;
        m->morph=malloc(m->count*sizeof(Vertex));
        if (!m->morph) return 0;
        memcpy(m->morph,e->vertices+m->first,m->count*sizeof(Vertex));
        e->morph_count+=m->count;
        return 1;
    }
    if (!m->morph || e->indexed) return 0;
    for (size_t k=0;k<n;++k) if (!isfinite(xyz[k]) || fabs(xyz[k])>1e13) return 0;
    for (uint j=0;j<3;++j) { m->lo[j]=FLT_MAX; m->hi[j]=-FLT_MAX; }
    for (uint k=0;k<m->count;++k) for (uint j=0;j<3;++j) {
        float x=m->morph[k].xyz[j]=(float)xyz[k*3+j];
        if (x<m->lo[j]) m->lo[j]=x;
        if (x>m->hi[j]) m->hi[j]=x;
    }
    e->glBindBuffer(GL_ARRAY_BUFFER,e->vbo);
    e->glBufferSubData(GL_ARRAY_BUFFER,(ptrdiff_t)m->first*sizeof(Vertex),
                       (ptrdiff_t)m->count*sizeof(Vertex),m->morph);
    e->shadow_dirty=1;
    if (e->has_point) e->point_shadow_dirty=1;
    return !e->glGetError();
}

uint32_t bf_egl_upload(uint64_t id) {
    Egl *e=(Egl *)(uintptr_t)id;
    if (e->uploaded || !setup_shader(e)) return 0;
    if (e->has_point) {
        fputs(e->authored_light ? "bloodforge stage: lit preview uses one authored directional light and one authored point light with shadows; no transparency shading\n"
                               : "bloodforge stage: lit preview uses one authored point light with shadows; no transparency shading\n",stderr);
    } else {
        fputs(e->authored_light ? "bloodforge stage: lit preview uses one authored directional light; no transparency shading\n"
                               : "bloodforge stage: lit preview uses a fixed world-space light; no authored lighting or transparency shading\n",stderr);
    }
    float light[16];
    // Fit while the original unindexed positions are available.
    if (!light_projection(e,light)) return 0;
    uint vertex_count=e->count, vao=0,vbo=0;
    uint *indices=e->morph_count ? NULL : index_baked_vertices(e,&vertex_count);
    uint ebo=0;
    e->glGenVertexArrays(1,&vao); e->glBindVertexArray(vao);
    e->glGenBuffers(1,&vbo); e->glBindBuffer(GL_ARRAY_BUFFER,vbo);
    e->vbo=vbo;
    e->glBufferData(GL_ARRAY_BUFFER,(ptrdiff_t)vertex_count*sizeof(Vertex),e->vertices,GL_STATIC_DRAW);
    if (indices) {
        e->glGenBuffers(1,&ebo); e->glBindBuffer(GL_ELEMENT_ARRAY_BUFFER,ebo);
        e->glBufferData(GL_ELEMENT_ARRAY_BUFFER,(ptrdiff_t)e->count*sizeof(uint),indices,GL_STATIC_DRAW);
        free(indices);
        if (!ebo) return 0;
        e->indexed=1;
    }
    e->glVertexAttribPointer(0,3,GL_FLOAT,0,sizeof(Vertex),(void *)offsetof(Vertex,xyz));
    e->glVertexAttribPointer(1,2,GL_FLOAT,0,sizeof(Vertex),(void *)offsetof(Vertex,uv));
    e->glVertexAttribPointer(2,3,GL_UNSIGNED_BYTE,1,sizeof(Vertex),(void *)offsetof(Vertex,rgb));
    for (uint i=0;i<3;++i) e->glEnableVertexAttribArray(i);
    if (!vao || !vbo || e->glGetError()) return 0;
    // The shadow pass needs only the resident GL buffer and the fitted matrix.
    free(e->vertices); e->vertices=NULL;
    if (has_shadow(e)) {
        if (!setup_shadow(e)) return 0;
        draw_shadow(e,light);
    }
    e->shadow_dirty=0;
    if (e->has_point) {
        if (!setup_point_shadow(e)) return 0;
        draw_point_shadow(e);
    }
    // Complete preparation before starting the encoder or measuring frame zero.
    e->glFinish();
    e->uploaded=!e->glGetError();
    return e->uploaded;
}

uint32_t bf_egl_render(uint64_t id,const double *camera,size_t n,byte *rgb,size_t len) {
    Egl *e=(Egl *)(uintptr_t)id;
    if (!e->uploaded || n!=18 || len!=(size_t)e->w*e->h*3) return 0;
    const double near=camera[12],far=camera[13],hx=camera[14],hy=camera[15];
    if (!(near>0 && far>near && hx>0 && hy>0)) return 0;
    float p[16];
    for (int i=0;i<4;++i) {
        const double z=camera[8+i];
        const double col[]={ (camera[i]-camera[16]*z)/hx, (camera[4+i]-camera[17]*z)/hy,
                             (1+2*near/(far-near))*z-(i==3 ? 2*near*(far/(far-near)) : 0), z };
        for (int j=0;j<4;++j) {
            if (!isfinite(col[j]) || fabs(col[j])>1e20) return 0;
            p[4*i+j]=(float)col[j];
        }
    }
    if (e->shadow_dirty) {
        float light[16];
        if (!light_projection(e,light)) return 0;
        if (has_shadow(e)) draw_shadow(e,light);
        e->shadow_dirty=0;
    }
    if (e->has_point) {
        if (e->point_shadow_dirty) draw_point_shadow(e);
        e->glUniform4fv(e->point_position,1,e->point);
        e->glUniform3fv(e->point_power,1,e->point_radiance);
    }
    e->glUniformMatrix4fv(e->matrix,1,0,p);
    e->glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT);
    for (uint i=0;i<e->nruns;++i) {
        const Run *r=&e->runs[i];
        if (r->model && (!i || r->model!=e->runs[i-1].model)) {
            e->glUniformMatrix4fv(e->lit_model,1,0,e->models[r->model-1].matrix);
            e->glUniform3fv(e->lit_tint,1,e->models[r->model-1].tint);
        }
        e->glUniform1i(e->textured,r->image!=0);
        e->glBindTexture(GL_TEXTURE_2D,e->images[r->image]);
        draw_triangles(e,r->first,r->count);
    }
    e->glReadPixels(0,0,e->w,e->h,GL_RGB,GL_UNSIGNED_BYTE,rgb);
    if (e->glGetError()) return 0;
    const size_t stride=(size_t)e->w*3;
    for (int y=0;y<e->h/2;++y) {
        byte *lo=rgb+(size_t)y*stride,*hi=rgb+(size_t)(e->h-1-y)*stride;
        memcpy(e->row,lo,stride); memcpy(lo,hi,stride); memcpy(hi,e->row,stride);
    }
    return 1;
}
#else
uint64_t bf_egl_open(uint32_t backend,uint32_t w,uint32_t h) {
    (void)backend; (void)w; (void)h;
    fputs("bloodforge stage: optional EGL preview is implemented only on Linux\n",stderr);
    return 0;
}
void bf_egl_close(uint64_t id) { (void)id; }
uint32_t bf_egl_identity(uint64_t id,uint8_t *out,size_t n) { (void)id; (void)out; (void)n; return 0; }
uint32_t bf_egl_point(uint64_t id,const double *values,size_t n) {
    (void)id; (void)values; (void)n; return 0;
}
uint32_t bf_egl_sun(uint64_t id,const double *values,size_t n) {
    (void)id; (void)values; (void)n; return 0;
}
uint32_t bf_egl_model(uint64_t id,uint32_t index,const double *rows,size_t n) {
    (void)id; (void)index; (void)rows; (void)n; return 0;
}
uint32_t bf_egl_triangle(uint64_t id,uint64_t scene,const double *a,size_t n,uint32_t rgb,uint32_t material) {
    (void)id; (void)scene; (void)a; (void)n; (void)rgb; (void)material; return 0;
}
uint32_t bf_egl_morph(uint64_t id,uint32_t index,const double *xyz,size_t n) {
    (void)id; (void)index; (void)xyz; (void)n; return 0;
}
uint32_t bf_egl_tint(uint64_t id,uint32_t index,uint32_t rgb) {
    (void)id; (void)index; (void)rgb; return 0;
}
uint32_t bf_egl_upload(uint64_t id) { (void)id; return 0; }
uint32_t bf_egl_render(uint64_t id,const double *camera,size_t n,uint8_t *rgb,size_t len) {
    (void)id; (void)camera; (void)n; (void)rgb; (void)len; return 0;
}
#endif