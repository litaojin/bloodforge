/* Included once by beauty.c. Scene stays private to the SDK-free core. */
#include "vulkan_finals_abi.h"
#include "capabilities.h"

#ifdef __linux__
#ifdef BF_VULKAN_EMBEDDED
#include "vulkan_embed_revision.h"
#else
static int vkf_fd=-1;
static void *vkf_module;
#endif
static void *vkf_context;
static VkfCloseV1 *vkf_close;
static VkfRenderV1 *vkf_render;
static VkfRenderPointV1 *vkf_render_point;
#endif

void bf_vk_finals_close(void) {
#ifdef __linux__
    if (vkf_context) vkf_close(vkf_context);
#ifndef BF_VULKAN_EMBEDDED
    if (vkf_module) dlclose(vkf_module);
    if (vkf_fd>=0) close(vkf_fd);
    vkf_fd=-1; vkf_module=NULL;
#endif
    vkf_context=NULL; vkf_close=NULL; vkf_render=NULL; vkf_render_point=NULL;
#endif
}

static uint32_t vk_finals_open(uint32_t software,uint32_t point,uint8_t *revision,size_t size,
                               uint32_t *failure) {
    *failure=BF_CAP_BACKEND_UNAVAILABLE;
#ifdef __linux__
    if (vkf_context || size!=BF_VKF_REVISION || software>1 || point>1) return 0;
#ifdef BF_VULKAN_EMBEDDED
    vkf_context=bf_vk_finals_open_embedded(software,revision,failure);
    if (!vkf_context) return 0;
    vkf_close=bf_vk_finals_close_v1;
    vkf_render=bf_vk_finals_render_v1;
    vkf_render_point=bf_vk_finals_render_point_v1;
    memcpy(revision+BF_VKF_EMBEDDED_OFFSET,bf_vk_embed_revision,sizeof bf_vk_embed_revision);
    return UINT32_MAX; /* No module file descriptor in the embedded build. */
#else
    char path[4096], fdpath[64];
    const char file[]="bloodforge-vulkan-finals-v1.so";
    ssize_t len=readlink("/proc/self/exe",path,sizeof path);
    if (len<=0 || (size_t)len>=sizeof path) return 0;
    path[len]=0;
    char *slash=strrchr(path,'/');
    if (!slash || (size_t)(slash+1-path)+sizeof file>sizeof path) return 0;
    memcpy(slash+1,file,sizeof file);
    vkf_fd=open(path,O_RDONLY|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK);
    struct stat st;
    if (vkf_fd<0 || fstat(vkf_fd,&st) || !S_ISREG(st.st_mode) || st.st_size<=0 || st.st_size>16777216) {
        fprintf(stderr,"Vulkan finals: missing or invalid adjacent %s\n",file);
        goto failed;
    }
    /* The checkpoint hashes this same open inode. Install modules by rename. */
    snprintf(fdpath,sizeof fdpath,"/proc/self/fd/%d",vkf_fd);
    vkf_module=dlopen(fdpath,RTLD_NOW|RTLD_LOCAL);
    if (!vkf_module) {
        fprintf(stderr,"Vulkan finals: cannot load module or dependencies: %s\n",dlerror());
        goto failed;
    }
    VkfOpenV1 *init=(VkfOpenV1 *)dlsym(vkf_module,"bf_vk_finals_open_v1");
    vkf_close=(VkfCloseV1 *)dlsym(vkf_module,"bf_vk_finals_close_v1");
    vkf_render=(VkfRenderV1 *)dlsym(vkf_module,"bf_vk_finals_render_v1");
    if (!init || !vkf_close || !vkf_render) {
        fprintf(stderr,"Vulkan finals: incompatible module ABI\n");
        goto failed;
    }
    if (point) {
        vkf_render_point=(VkfRenderPointV1 *)dlsym(vkf_module,"bf_vk_finals_render_point_v1");
        if (!vkf_render_point) {
            fprintf(stderr,"Vulkan finals: adjacent module does not support point lights; rebuild vulkan-finals-module\n");
            goto failed;
        }
    }
    *failure=BF_CAP_DEVICE_UNAVAILABLE;
    vkf_context=init(software,revision);
    if (!vkf_context) goto failed;
    return (uint32_t)vkf_fd+1;
failed:
    bf_vk_finals_close();
#endif
#else
    (void)software; (void)point; (void)revision; (void)size;
    fprintf(stderr,"Vulkan finals: optional module is supported only on Linux\n");
#endif
    return 0;
}

uint32_t bf_vk_finals_open(uint32_t software,uint32_t point,uint8_t *revision,size_t size) {
    uint32_t failure;
    return vk_finals_open(software,point,revision,size,&failure);
}

/* SDK-free adapter for a scene-free compute probe. This uses the same loader,
 * device tier and shader/fence/readback path as project finals. */
uint32_t bf_probe_vulkan_compute(uint32_t software) {
#ifdef __linux__
    uint8_t revision[BF_VKF_REVISION];
    uint32_t failure;
    if (!vk_finals_open(software,0,revision,sizeof revision,&failure)) return failure;
    const VkfTri tri={.p={10,10,1},.ab={1,0,0},.ac={0,1,0}};
    const VkfNode node={.lo={10,10,1},.hi={11,11,1},.count=1};
    const VkfMat mat={.base_rough={1,1,1,1}};
    const VkfFrame frame={.right={1,0,0},.up={0,1,0},.forward={0,0,1},
                          .film={.01f,100,.5f,.5f},.bg={.125f,.25f,.5f},.dims={1,1,1}};
    VkfPixel pixel={0};
    const int ok=vkf_render(vkf_context,&tri,1,&node,1,&mat,1,&frame,&pixel);
    bf_vk_finals_close();
    return ok && pixel.stats==1 && pixel.rgb[0]==.125f && pixel.rgb[1]==.25f && pixel.rgb[2]==.5f
        ? BF_CAP_VERIFIED : BF_CAP_PROBE_FAILED;
#else
    (void)software;
    return BF_CAP_BACKEND_UNAVAILABLE;
#endif
}

uint32_t bf_vk_finals_admit(uint64_t id,const double *a,size_t n,uint32_t w,uint32_t h,
                            uint32_t spp,uint32_t depth) {
    const Scene *s=(const Scene *)(uintptr_t)id;
    if (!s || !s->nt || s->nt>BF_VKF_TRIS || !s->nn || s->nn>BF_VKF_NODES ||
        !s->nm || s->nm>BF_VKF_MATS || s->nl>1 || (s->nl && s->lights[0].kind!=0) ||
        s->nx || s->any_hidden || s->motion ||
        !w || w>BF_VKF_SIDE || !h || h>BF_VKF_SIDE || !spp || spp>BF_VKF_SPP || depth!=BF_VKF_DEPTH ||
        !bf_beauty_validate_camera(a,n) || a[32]!=0 || a[46]!=0) return 0;
    for (uint32_t i=0;i<s->nm;i++) if (s->mat[i].tex) return 0;
    return 1;
}

#ifdef __linux__
static void vkf_xyz(float *out,V x) { out[0]=x.x; out[1]=x.y; out[2]=x.z; }
#endif

uint32_t bf_vk_finals_render(uint64_t id,const double *a,size_t n,uint32_t w,uint32_t h,
                             uint32_t spp,uint32_t depth,uint8_t *rows,size_t size) {
#ifdef __linux__
    if (!vkf_context || !bf_vk_finals_admit(id,a,n,w,h,spp,depth) || size!=(8+12ULL*w)*h) return 0;
    const Scene *s=(const Scene *)(uintptr_t)id;
    VkfTri *tris=calloc(s->nt,sizeof *tris);
    VkfNode *nodes=calloc(s->nn,sizeof *nodes);
    VkfMat *mats=calloc(s->nm,sizeof *mats);
    VkfPixel *out=malloc((size_t)w*h*sizeof *out);
    int ok=tris && nodes && mats && out;
    if (!ok) goto done;
    for (uint32_t i=0;i<s->nt;i++) {
        const Tri *t=&s->tri[i];
        vkf_xyz(tris[i].p,t->p); vkf_xyz(tris[i].ab,t->ab); vkf_xyz(tris[i].ac,t->ac);
        tris[i].m=t->m;
    }
    for (uint32_t i=0;i<s->nn;i++) {
        const Node *b=&s->nodes[i];
        vkf_xyz(nodes[i].lo,b->lo); vkf_xyz(nodes[i].hi,b->hi);
        nodes[i].first=b->first; nodes[i].count=b->count; nodes[i].child[0]=b->right;
    }
    for (uint32_t i=0;i<s->nm;i++) {
        const Mat *m=&s->mat[i];
        vkf_xyz(mats[i].base_rough,m->base); vkf_xyz(mats[i].emission_metal,m->emission);
        mats[i].base_rough[3]=m->rough; mats[i].emission_metal[3]=m->metal;
    }
    VkfFrame frame={.right={0,0,0,(float)a[16]}, .up={0,0,0,(float)a[17]},
                    .film={(float)a[12],(float)a[13],(float)a[14],(float)a[15]},
                    .env_exposure={0,0,0,(float)a[18]}, .dims={w,h,spp,0}};
    vkf_xyz(frame.eye,from(a)); vkf_xyz(frame.right,from(a+3)); vkf_xyz(frame.up,from(a+6));
    vkf_xyz(frame.forward,from(a+9)); vkf_xyz(frame.env_exposure,from(a+19)); vkf_xyz(frame.bg,from(a+33));
    if (s->nl) {
        VkfPoint point={.position_active={0,0,0,1}};
        vkf_xyz(point.position_active,s->lights[0].p);
        vkf_xyz(point.power,s->lights[0].power);
        ok=vkf_render_point && vkf_render_point(vkf_context,tris,s->nt,nodes,s->nn,mats,s->nm,&frame,&point,out);
    } else ok=vkf_render(vkf_context,tris,s->nt,nodes,s->nn,mats,s->nm,&frame,out);
    for (uint32_t y=0;ok && y<h;y++) {
        uint8_t *row=rows+(size_t)y*(8+12*w);
        le32(row,y); le32(row+4,12*w);
        for (uint32_t x=0;x<w;x++) {
            const float *rgb=out[y*w+x].rgb;
            if (!isfinite(rgb[0]) || !isfinite(rgb[1]) || !isfinite(rgb[2])) { ok=0; break; }
            le_float(row+8+4*x,rgb[2]);
            le_float(row+8+4*(w+x),rgb[1]);
            le_float(row+8+4*(2*w+x),rgb[0]);
        }
    }
done:
    free(out); free(mats); free(nodes); free(tris);
    return ok;
#else
    (void)id; (void)a; (void)n; (void)w; (void)h; (void)spp; (void)depth; (void)rows; (void)size;
    return 0;
#endif
}
