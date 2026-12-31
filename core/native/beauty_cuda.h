/* Included once by beauty.c. One synchronous job per CLI process. */
#include <stdio.h>
#ifdef __linux__
#include <dlfcn.h>
#include <fcntl.h>
#include <sys/stat.h>
#include "cuda_abi.h"

static int cuda_fd = -1;
static void *cuda_module;
static CudaRenderV1 *cuda_launch;
static CudaLampsV1 *cuda_lamps;
static CudaTextureV1 *cuda_texture;
#endif

void bf_cuda_close(void) {
#ifdef __linux__
    cuda_launch=NULL;
    cuda_lamps=NULL;
    cuda_texture=NULL;
    if (cuda_module) dlclose(cuda_module);
    cuda_module=NULL;
    if (cuda_fd>=0) close(cuda_fd);
    cuda_fd=-1;
#endif
}

uint32_t bf_cuda_open(const uint8_t *uuid,size_t n,uint8_t *revision,size_t size,uint32_t lamps) {
#ifdef __linux__
    const char *visible=getenv("CUDA_VISIBLE_DEVICES");
    if (cuda_fd>=0 || size!=128 || n!=40 || !visible || strlen(visible)!=n || memcmp(uuid,visible,n)) {
        fprintf(stderr,"CUDA: set CUDA_VISIBLE_DEVICES to the single requested GPU UUID\n");
        return 0;
    }
    /* Never search the job directory or PATH. Hash and load the same open inode. */
    char path[4096], fdpath[64];
    const char file[]="bloodforge-cuda-v1.so";
    ssize_t len=readlink("/proc/self/exe",path,sizeof path);
    if (len<=0 || (size_t)len>=sizeof path) return 0;
    path[len]=0;
    char *slash=strrchr(path,'/');
    if (!slash || (size_t)(slash+1-path)+sizeof file>sizeof path) return 0;
    memcpy(slash+1,file,sizeof file);
    cuda_fd=open(path,O_RDONLY|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK);
    struct stat st;
    if (cuda_fd<0 || fstat(cuda_fd,&st) || !S_ISREG(st.st_mode) || st.st_size>16777216) {
        fprintf(stderr,"CUDA: missing or invalid adjacent bloodforge-cuda-v1.so\n");
        bf_cuda_close(); return 0;
    }
    snprintf(fdpath,sizeof fdpath,"/proc/self/fd/%d",cuda_fd);
    cuda_module=dlopen(fdpath,RTLD_NOW|RTLD_LOCAL);
    if (!cuda_module) {
        fprintf(stderr,"CUDA: cannot load module or dependencies: %s\n",dlerror());
        bf_cuda_close(); return 0;
    }
    CudaInitV1 *init=(CudaInitV1 *)dlsym(cuda_module,"bf_cuda_init_v1");
    cuda_launch=(CudaRenderV1 *)dlsym(cuda_module,"bf_cuda_render_v1");
    if (lamps==3) cuda_texture=(CudaTextureV1 *)dlsym(cuda_module,"bf_cuda_texture_v1");
    else if (lamps) cuda_lamps=(CudaLampsV1 *)dlsym(cuda_module,lamps==2?"bf_cuda_disk_v1":"bf_cuda_lamps_v1");
    if (!init || !cuda_launch || (lamps && !cuda_lamps && !cuda_texture)) {
        fprintf(stderr,"CUDA: incompatible module ABI\n");
        bf_cuda_close(); return 0;
    }
    if (!init(visible,(char *)revision)) { bf_cuda_close(); return 0; }
    return (uint32_t)cuda_fd+1;
#else
    fprintf(stderr,"CUDA: supported only on Linux\n");
    return 0;
#endif
}

uint32_t bf_cuda_render(uint64_t id,const double *a,size_t n,uint32_t w,uint32_t h,
                        uint32_t spp,uint32_t depth,uint8_t *rows,size_t size) {
#ifdef __linux__
    const Scene *s=(const Scene *)(uintptr_t)id;
    if (!cuda_launch || !s || !s->nn || !s->nt || !s->nm || s->any_hidden || s->motion ||
        s->nl>2 || (!!s->nx != !!cuda_texture) || (!cuda_texture && (!!s->nl != !!cuda_lamps)) ||
        !bf_beauty_validate_camera(a,n) || n!=47 || !w || !h || w>1920 || h>1920 || !spp || spp>2048 ||
        depth<2 || depth>32 || (uint64_t)w*h>1000000000ULL/spp/depth || size!=(8+12ULL*w)*h) return 0;
    for (unsigned i=0;i<s->nm;i++) if (s->mat[i].tex>s->nx) return 0;
    V *out=malloc(sizeof(V)*w*h);
    int ok=out && (cuda_texture ? cuda_texture(s->tri,s->nt,s->nodes,s->nn,s->mat,s->nm,s->lights,s->nl,
                                              s->tex,s->nx,s->srgb,a,w,h,spp,depth,out)
                  : s->nl ? cuda_lamps(s->tri,s->nt,s->nodes,s->nn,s->mat,s->nm,s->lights,s->nl,a,w,h,spp,depth,out)
                         : cuda_launch(s->tri,s->nt,s->nodes,s->nn,s->mat,s->nm,a,w,h,spp,depth,out));
    for (unsigned y=0;ok && y<h;y++) {
        uint8_t *row=rows+(size_t)y*(8+12*w);
        le32(row,y); le32(row+4,12*w);
        for (unsigned x=0;x<w;x++) {
            V p=out[y*w+x];
            if (!isfinite(p.x) || !isfinite(p.y) || !isfinite(p.z)) { ok=0; break; }
            le_float(row+8+4*x,p.z);
            le_float(row+8+4*(w+x),p.y);
            le_float(row+8+4*(2*w+x),p.x);
        }
    }
    free(out);
    return ok;
#else
    return 0;
#endif
}
