/* Device selection regression without a GPU or vendor EGL library:
 * cc -std=c11 -Wall -Wextra -Werror core/tests/egl_device_check.c -lm -o /path/to/check
 */
#define dlopen fake_dlopen
#define dlsym fake_dlsym
#define dlclose fake_dlclose
#define stat fake_stat
#define access fake_access
#include "../native/preview_egl.c"
#undef dlopen
#undef dlsym
#undef dlclose
#undef stat
#undef access
#include <assert.h>

static int ids[3];
static EH display;
static int initialized, context, surface, current, attempts, closed;
static int failed_device, exhaust;
enum { INIT, CONFIG, CONTEXT, SURFACE, SIZE, CURRENT, ENTRY_POINT, SOFTWARE, GL_ERROR };

static int rejects(int where) { return display==&ids[0] && failed_device==where; }
static void clean(void) { assert(!initialized && !context && !surface && !current); }

static uint devices(int max,EH *out,int *count) {
    assert(max>=3);
    for (int i=0;i<3;++i) out[i]=&ids[i];
    *count=3;
    return 1;
}
static const char *query(EH device,int attr) {
    if (device==&ids[2]) {
        assert(attr==EGL_EXTENSIONS);
        return "EGL_MESA_device_software";
    }
    return attr==EGL_EXTENSIONS ? "EGL_EXT_device_drm_render_node" : "/dev/dri/renderD128";
}
static EH platform(uint attr,EH device,const int *options) {
    clean();
    assert(attr==EGL_PLATFORM_DEVICE_EXT && !options && attempts<2 && device==&ids[attempts]);
    ++attempts;
    return display=device;
}
static uint initialize(EH d,int *major,int *minor) {
    assert(d==display);
    if (rejects(INIT)) return 0;
    *major=1; *minor=5;
    return initialized=1;
}
static uint terminate(EH d) {
    assert(d==display && initialized && !current && !surface && !context);
    initialized=0;
    return 1;
}
static uint bind_api(uint api) { return api==EGL_OPENGL_API; }
static uint choose(EH d,const int *attrs,EH *config,int max,int *count) {
    assert(d==display && initialized && max==1 && attrs[0]==EGL_SURFACE_TYPE && attrs[1]==EGL_PBUFFER_BIT);
    *config=d;
    *count=!rejects(CONFIG) && !(exhaust && d==&ids[1]);
    return 1;
}
static EH create_context(EH d,EH config,EH share,const int *attrs) {
    assert(d==display && config==d && !share && attrs[1]==3 && attrs[3]==3);
    if (rejects(CONTEXT)) return NULL;
    context=1;
    return d;
}
static EH create_surface(EH d,EH config,const int *attrs) {
    assert(d==display && config==d && attrs[1]==64 && attrs[3]==64);
    if (rejects(SURFACE)) return NULL;
    surface=1;
    return d;
}
static uint query_surface(EH d,EH s,int attr,int *size) {
    assert(d==display && s==d && surface);
    *size=attr==EGL_HEIGHT && rejects(SIZE) ? 63 : 64;
    return 1;
}
static uint make_current(EH d,EH draw,EH read,EH c) {
    assert(d==display && initialized);
    if (draw) {
        assert(draw==d && read==d && c==d && surface && context && !current);
        if (rejects(CURRENT)) return 0;
        current=1;
    } else {
        assert(!read && !c && current);
        current=0;
    }
    return 1;
}
static uint destroy_surface(EH d,EH s) { assert(d==display && s==d && surface && !current); surface=0; return 1; }
static uint destroy_context(EH d,EH c) { assert(d==display && c==d && context && !current); context=0; return 1; }
static const byte *get_string(uint name) {
    assert(current);
    const char *value=name==GL_VERSION ? "3.3 core" : rejects(SOFTWARE) ? "llvmpipe" : "test hardware";
    return (const byte *)value;
}
static uint get_error(void) { return rejects(GL_ERROR); }
static void pixel_store(uint attr,int value) { assert(current && value==1 && (attr==GL_PACK_ALIGNMENT || attr==GL_UNPACK_ALIGNMENT)); }
static void viewport(int x,int y,int w,int h) { assert(current && !x && !y && w==64 && h==64); }
static void enable(uint cap) { assert(current && cap==GL_DEPTH_TEST); }
static void clear_color(float r,float g,float b,float a) { assert(current && r>0 && g>0 && b>0 && a==1); }
static void unused(void) { assert(!"unexpected GL call"); }
static Proc get_proc(const char *name, int gl);
static Proc get_proc_address(const char *name) { return get_proc(name,1); }
static Proc get_proc(const char *name,int gl) {
#define HANDLE(symbol, f) if (!strcmp(name,#symbol)) return (Proc)f
    if (gl) {
        HANDLE(eglQueryDevicesEXT,devices); HANDLE(eglQueryDeviceStringEXT,query);
        HANDLE(eglGetPlatformDisplayEXT,platform);
        assert(current && !strncmp(name,"gl",2));
        if (rejects(ENTRY_POINT) && !strcmp(name,"glReadPixels")) return NULL;
        HANDLE(glGetString,get_string); HANDLE(glGetError,get_error); HANDLE(glPixelStorei,pixel_store);
        HANDLE(glViewport,viewport); HANDLE(glEnable,enable); HANDLE(glClearColor,clear_color);
        return unused;
    }
    HANDLE(eglGetProcAddress,get_proc_address); HANDLE(eglInitialize,initialize); HANDLE(eglTerminate,terminate);
    HANDLE(eglBindAPI,bind_api); HANDLE(eglChooseConfig,choose); HANDLE(eglCreateContext,create_context);
    HANDLE(eglCreatePbufferSurface,create_surface); HANDLE(eglQuerySurface,query_surface); HANDLE(eglMakeCurrent,make_current);
    HANDLE(eglDestroySurface,destroy_surface); HANDLE(eglDestroyContext,destroy_context);
#undef HANDLE
    return NULL;
}
void *fake_dlopen(const char *name,int flags) { assert(!strcmp(name,"libEGL.so.1") && flags==(RTLD_NOW|RTLD_LOCAL)); return ids; }
void *fake_dlsym(void *lib,const char *name) { assert(lib==ids); return (void *)get_proc(name,0); }
int fake_dlclose(void *lib) { assert(lib==ids); clean(); ++closed; return 0; }
int fake_stat(const char *path,struct fake_stat *result) {
    assert(!strcmp(path,"/dev/dri/renderD128"));
    result->st_mode=0020000; // character device
    return 0;
}
int fake_access(const char *path,int mode) { assert(!strcmp(path,"/dev/dri/renderD128") && mode==(R_OK|W_OK)); return 0; }
uint32_t bf_preview_texture_view(uint64_t id,uint32_t material,const uint8_t **pixels,int *w,int *h) {
    (void)id; (void)material; (void)pixels; (void)w; (void)h;
    assert(!"device selection must not read scene textures");
    return 0;
}
int main(void) {
    for (failed_device=INIT;failed_device<=GL_ERROR;++failed_device) {
        attempts=closed=0;
        uint64_t id=bf_egl_open(1,64,64);
        if (!id) {
            fprintf(stderr,"did not reach the usable second device (first device failure stage %d)\n",failed_device);
            return 1;
        }
        assert(attempts==2 && display==&ids[1] && current && !closed);
        bf_egl_close(id);
        assert(closed==1);
    }
    attempts=closed=0;
    failed_device=SOFTWARE;
    exhaust=1;
    assert(!bf_egl_open(1,64,64));
    assert(attempts==2 && closed==1);
    puts("EGL selection retries nine failure stages and rejects software fallback");
    return 0;
}
