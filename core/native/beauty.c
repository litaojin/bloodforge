/* In-process CPU path tracer. Blood validates and translates saved SDNA;
 * only explicit CUDA loads an adjacent module. Slices at the FFI boundary are borrowed only. */
#if defined(__linux__) && !defined(_GNU_SOURCE)
#define _GNU_SOURCE
#endif
#include <float.h>
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include "preview_material.h"
#include "vulkan_finals_abi.h"
#if defined(__linux__) || defined(__APPLE__)
#define BEAUTY_PTHREAD 1
#include <pthread.h>
#include <unistd.h>
#ifdef __linux__
#include <sched.h>
#endif
#endif

/* Counts all live stb heap requests, including headers, output, and both
 * blocks during a realloc. 336 MiB also accommodates the Adam7 pass buffer
 * for a full-size RGBA16 texture (128 MiB raw + 128 MiB image + 64 MiB pass). */
#define BEAUTY_DECODE_BUDGET ((size_t)336 * 1024 * 1024)
typedef union DecodeBlock DecodeBlock;
union DecodeBlock {
   max_align_t align;
   struct { size_t bytes; DecodeBlock *next, **link; } heap;
};
#include "beauty_trace.h"
typedef struct {
   size_t remaining;
   DecodeBlock *blocks;
   DecodeWork *work;
   int work_exhausted, alloc_failed;
} DecodeBudget;
static _Thread_local DecodeBudget *decode_budget;

static int decode_charge_pixels(DecodeBudget *budget, size_t pixels) {
   DecodeWork *work = budget->work;
   if (!work) return 1;
   if (pixels > work->pixel_work_left) {
      budget->work_exhausted = 1;
      return 0;
   }
   work->pixel_work_left -= pixels;
   return 1;
}

static void *decode_alloc(size_t bytes) {
   DecodeBudget *budget = decode_budget;
   if (!budget || bytes > SIZE_MAX - sizeof(DecodeBlock)) return NULL;
   size_t total = bytes + sizeof(DecodeBlock);
   if (total > budget->remaining) return NULL;
   DecodeBlock *block = malloc(total);
   if (!block) {
      budget->alloc_failed = 1;
      return NULL;
   }
   budget->remaining -= total;
   block->heap.bytes = bytes;
   block->heap.next = budget->blocks;
   block->heap.link = &budget->blocks;
   if (budget->blocks) budget->blocks->heap.link = &block->heap.next;
   budget->blocks = block;
   return block + 1;
}

static void decode_detach(DecodeBlock *block) {
   if (!block->heap.link) return;
   *block->heap.link = block->heap.next;
   if (block->heap.next) block->heap.next->heap.link = block->heap.link;
   block->heap.link = NULL;
   block->heap.next = NULL;
   decode_budget->remaining += sizeof *block + block->heap.bytes;
}

static void decode_free(void *ptr) {
   if (!ptr) return;
   DecodeBlock *block = (DecodeBlock *)ptr - 1;
   decode_detach(block);
   free(block);
}

static void *decode_realloc(void *ptr, size_t bytes) {
   void *next = decode_alloc(bytes);
   if (next && ptr) {
      size_t old = ((DecodeBlock *)ptr - 1)->heap.bytes;
      memcpy(next, ptr, old < bytes ? old : bytes);
      decode_free(ptr);
   }
   return next;
}

#define STBI_MALLOC(size) decode_alloc(size)
#define STBI_REALLOC(ptr, size) decode_realloc(ptr, size)
#define STBI_FREE(ptr) decode_free(ptr)
#define STB_IMAGE_STATIC
#define STB_IMAGE_IMPLEMENTATION
#define STBI_NO_FAILURE_STRINGS
#define STBI_NO_STDIO
#define STBI_ONLY_PNG
#define STBI_ONLY_JPEG
#define STBI_MAX_DIMENSIONS 8192
/* Charge each entropy scan using its padded image area, including scans that
 * fail. A progressive JPEG can traverse the same blocks many times. */
#define STBI_JPEG_SCAN_BUDGET(w, h) decode_charge_pixels(decode_budget, (size_t)(w) * (h))
/* stb_image 2.30, upstream 5c205738c191bcb0abc65c4febfa9bd25ff35234;
 * the bundled header includes its license text. */
#include "vendor/stb_image.h"


static int grow(void **ptr,uint32_t *capacity,uint32_t need,uint32_t cap,size_t stride) {
    if (need<=*capacity) return 1;
    if (need>cap) return 0;
    uint32_t next=*capacity?*capacity*2:32;
    if (next>cap) next=cap;
    if (next<need) next=need;
    void *p=realloc(*ptr,(size_t)next*stride);
    if (!p) return 0;
    *ptr=p; *capacity=next; return 1;
}

uint64_t bf_beauty_new(void) {
    Scene *s=calloc(1,sizeof *s);
    if (!s) return 0;
    for (int i=0;i<256;++i) {
        float c=i/255.f;
        s->srgb[i]=c<=.04045f?c/12.92f:powf((c+.055f)/1.055f,2.4f);
    }
    return (uintptr_t)s;
}
uint64_t bf_beauty_new_video(void) {
    uint64_t id = bf_beauty_new();
    Scene *s = (Scene *)(uintptr_t)id;
    if (s) {
        s->limited_decode_work = 1;
        s->decode_work = (DecodeWork){TEXTURE_LIMIT, 128u*1024*1024, 128u*1024*1024};
    }
    return id;
}
uint64_t bf_beauty_new_finals(uint32_t motion_limit) {
    uint64_t id = bf_beauty_new_video();
    Scene *s = (Scene *)(uintptr_t)id;
    if (s) {
        s->strict_decode = 1;
        s->motion_limit = motion_limit;
    }
    return id;
}
/* Synchronous stage jobs rebuild every frame, retaining storage and immutable images. */
void bf_beauty_project_reset(uint64_t id) {
    Scene *s=(Scene *)(uintptr_t)id;
    s->nt=s->nn=s->nm=s->nl=0;
    s->tint_textures=1;
}
void bf_beauty_free(uint64_t id) {
    Scene *s=(Scene *)(uintptr_t)id;
    if (!s) return;
    for (uint32_t i=0;i<s->nx;++i) stbi_image_free(s->tex[i].rgb);
    free(s->hidden); free(s->motion); free(s->tri); free(s->nodes); free(s->mat); free(s);
}
/* Finals-only statuses, outside the range of valid texture IDs. */
#define BEAUTY_TEXTURE_WORK_EXHAUSTED UINT32_MAX
#define BEAUTY_TEXTURE_ALLOC_FAILED (UINT32_MAX - 1)
#define BEAUTY_TEXTURE_ATLAS_EXCEEDED (UINT32_MAX - 2)
static uint32_t beauty_texture_bounded(uint64_t id,const uint8_t *src,size_t n,size_t limit,int vulkan) {
   Scene *s=(Scene *)(uintptr_t)id;
   int w,h;
   if (!s || !src || decode_budget || n<8 || n>32u*1024*1024 ||
       (!s->strict_decode && s->nx>=TEXTURE_LIMIT)) return 0;
   if (memcmp(src,"\x89PNG\r\n\x1a\n",8) && !(src[0]==255 && src[1]==216 && src[2]==255)) return 0;
   DecodeWork *work = s->limited_decode_work ? &s->decode_work : NULL;
   /* Reserve the full packed length before even asking stb for dimensions.
    * Do not refund work on error; retained texture quotas are separate. */
   if (work) {
      if (!work->attempts_left || n > work->bytes_left)
         return s->strict_decode ? BEAUTY_TEXTURE_WORK_EXHAUSTED : 0;
      --work->attempts_left;
      work->bytes_left -= n;
   }
   if (s->nx>=TEXTURE_LIMIT) return 0;
   DecodeBudget budget = {.remaining = limit, .work = work};
   decode_budget = &budget;
   unsigned char *rgb = NULL;
   uint32_t fatal = 0;
   if (stbi_info_from_memory(src,(int)n,&w,&h,NULL) && w>0 && h>0) {
      uint64_t pixels=(uint64_t)w*h;
      if (vulkan && s->texels+pixels>BF_VKF_TEXELS) {
         fatal = BEAUTY_TEXTURE_ATLAS_EXCEEDED;
      } else if (w<=STBI_MAX_DIMENSIONS && h<=STBI_MAX_DIMENSIONS &&
                 pixels<=16u*1024*1024 && pixels<=TEXELS_LIMIT-s->texels &&
                 decode_charge_pixels(&budget,(size_t)pixels)) {
         int decoded_w,decoded_h;
         rgb = stbi_load_from_memory(src,(int)n,&decoded_w,&decoded_h,NULL,3);
         if (rgb && (decoded_w!=w || decoded_h!=h)) rgb = NULL;
      }
   }
   /* Real heap failure is transient, unlike an unsupported input or a
    * deterministic per-image cap. Never publish a finals fallback for it. */
   if (s->strict_decode) {
      if (budget.alloc_failed) fatal = BEAUTY_TEXTURE_ALLOC_FAILED;
      else if (budget.work_exhausted) fatal = BEAUTY_TEXTURE_WORK_EXHAUSTED;
   }
   if (rgb && !fatal) decode_detach((DecodeBlock *)rgb - 1);
   /* Reclaim any scratch left by a decoder error before ending this scope. */
   while (budget.blocks) decode_free(budget.blocks + 1);
   decode_budget = NULL;
   if (fatal || !rgb) return fatal;
   s->texels+=(uint32_t)w*h;
   s->tex[s->nx++]=(Tex){rgb,w,h};
   return s->nx;
}
static uint32_t beauty_texture(uint64_t id,const uint8_t *src,size_t n,size_t limit) {
   return beauty_texture_bounded(id,src,n,limit,0);
}
uint32_t bf_beauty_texture(uint64_t id,const uint8_t *src,size_t n) {
   return beauty_texture(id,src,n,BEAUTY_DECODE_BUDGET);
}
uint32_t bf_vk_finals_texture(uint64_t id,const uint8_t *src,size_t n) {
   return beauty_texture_bounded(id,src,n,BEAUTY_DECODE_BUDGET,1);
}
uint32_t bf_beauty_material(uint64_t id,const double *a,size_t n,uint32_t tex) {
    Scene *s=(Scene *)(uintptr_t)id;
    if (n!=8 || tex>s->nx || !bounded(a,n,1e6) ||
        !grow((void **)&s->mat,&s->cm,s->nm+1,MATERIAL_LIMIT,sizeof *s->mat)) return 0;
    s->mat[s->nm++]=(Mat){from(a),from(a+3),fmaxf(.045f,sat((float)a[6])),sat((float)a[7]),tex};
    return s->nm;
}
/* 1 added, 2 degenerate, 3 refit budget exhausted, 4 invalid world pose,
 * 0 other failure. */
uint32_t bf_beauty_triangle(uint64_t id,const double *a,size_t n,uint32_t m) {
    Scene *s=(Scene *)(uintptr_t)id;
    if (n!=15 || !m || m>s->nm || !bounded(a+9,6,1e12)) return 0;
    const uint32_t track=s->active_track;
    const uint32_t translate=s->active_translate;
    if (!bounded(a,9,translate?2e13:1e13)) return 0;
    V p, ab, ac;
    if (translate) {
        /* Translation may cancel a large scaled local origin. Check the
         * actual world corners over the full timeline, before narrowing. */
        for (unsigned j=0;j<3;++j) for (unsigned k=j;k<9;k+=3) {
            if (a[k]+s->motion_extrema[j]<-1e13 || a[k]+s->motion_extrema[j+3]>1e13) return 4;
        }
        /* Translation cancels out of the edges. Form them in double, not
         * by subtracting two independently rounded float32 corners. */
        ab=v((float)(a[3]-a[0]),(float)(a[4]-a[1]),(float)(a[5]-a[2]));
        ac=v((float)(a[6]-a[0]),(float)(a[7]-a[1]),(float)(a[8]-a[2]));
        /* Populated by motion_frame before the initial build or any refit. */
        p=v(0,0,0);
    } else {
        p=from(a);
        ab=sub(from(a+3),p);
        ac=sub(from(a+6),p);
    }
    V normal=cross(ab,ac);
    float magnitude=dot(normal,normal);
    if (!isfinite(magnitude)) return 0;
    if (magnitude<1e-30f) return 2;
    if (s->motion_limit && s->nt>=s->motion_limit) return 3;
    uint32_t cap=s->motion_limit && s->motion_limit<TRI_LIMIT?s->motion_limit:TRI_LIMIT;
    if (!grow((void **)&s->tri,&s->ct,s->nt+1,cap,sizeof *s->tri)) return 0;
    Tri t={p,ab,ac,{0},m-1};
    for (unsigned i=0;i<6;++i) t.uv[i]=(float)a[9+i];
    if (s->motion_limit) {
        if (!grow((void **)&s->motion,&s->cmotion,s->nt+1,cap,sizeof *s->motion)) return 0;
        s->motion[s->nt]=(MotionTri){{a[0],a[1],a[2]},track,translate};
    }
    s->tri[s->nt++]=t; return 1;
}

/* Select the pose track for the next mesh's triangle submissions. */
uint32_t bf_beauty_motion_mesh(uint64_t id,uint32_t track,const double *extrema,size_t n,uint32_t translate) {
    Scene *s=(Scene *)(uintptr_t)id;
    if (!s->motion_limit || s->nn || s->hidden || n!=6 || !bounded(extrema,n,1e13) ||
        track>4096 || (translate && !track)) return 0;
    if (track) {
        if (track!=s->tracks+1) return 0;
        memcpy(s->motion_extrema,extrema,sizeof s->motion_extrema);
        s->tracks=track;
    }
    s->active_track=track;
    s->active_translate=translate;
    return 1;
}
uint32_t bf_beauty_light(uint64_t id,const double *a,size_t n,uint32_t kind,uint32_t disk,uint32_t normalize) {
    Scene *s=(Scene *)(uintptr_t)id;
    if (s->nl>=LIGHT_LIMIT || n!=15 || !bounded(a,n,1e13) || (kind!=0 && kind!=1 && kind!=4)) return 0;
    V u=from(a+6), w=from(a+9);
    V plane=cross(u,w);
    float area=sqrtf(dot(plane,plane))*(disk?PI/4:1);
    if (kind==4 && (!isfinite(area) || area<=1e-12f)) return 0;
    V z=unit(from(a+3));
    V normal=kind==4?scale(unit(plane),dot(plane,z)<0?-1:1):z;
    float power_scale=kind==4?1/(PI*(normalize?area:1)):kind==0?1/(PI*(normalize?4:1)):1;
    Light light={from(a),normal,u,w,scale(from(a+12),power_scale),area,(uint8_t)kind,(uint8_t)disk};
    s->lights[s->nl++]=light; return 1;
}

static V centroid(const Tri *t) { return add(t->p,scale(add(t->ab,t->ac),1.f/3)); }
static uint32_t build(Scene *s,uint32_t start,uint32_t end,uint32_t depth) {
    if (!grow((void **)&s->nodes,&s->cn,s->nn+1,2u*TRI_LIMIT,sizeof *s->nodes)) return UINT32_MAX;
    uint32_t idx=s->nn++;
    V lower=v(FLT_MAX,FLT_MAX,FLT_MAX), upper=scale(lower,-1), a=lower,b=upper;
    for (uint32_t i=start;i<end;++i) {
        const Tri *t=&s->tri[i]; V q=add(t->p,t->ab), r=add(t->p,t->ac), c=centroid(t);
        lower=lo(lower,lo(t->p,lo(q,r))); upper=hi(upper,hi(t->p,hi(q,r)));
        a=lo(a,c); b=hi(b,c);
    }
    /* Expand by one float ULP, also giving planar bounds a nonzero interval. */
    lower=v(nextafterf(lower.x,-INFINITY),nextafterf(lower.y,-INFINITY),nextafterf(lower.z,-INFINITY));
    upper=v(nextafterf(upper.x,INFINITY),nextafterf(upper.y,INFINITY),nextafterf(upper.z,INFINITY));
    if (end-start<=LEAF || depth>=BUILD_DEPTH) {
        s->nodes[idx]=(Node){lower,upper,start,end-start,0}; return idx;
    }
    V d=sub(b,a); unsigned k=d.x>=d.y && d.x>=d.z?0:d.y>=d.z?1:2;
    float pivot=axis(a,k)+.5f*axis(d,k);
    uint32_t l=start,r=end;
    while (l<r) {
        if (axis(centroid(&s->tri[l]),k)<pivot) ++l;
        else {
            --r;
            Tri t=s->tri[l]; s->tri[l]=s->tri[r]; s->tri[r]=t;
            if (s->motion_limit) {
                MotionTri m=s->motion[l]; s->motion[l]=s->motion[r]; s->motion[r]=m;
            }
        }
    }
    if (l-start<(end-start)/32 || end-l<(end-start)/32 || l==start || l==end) l=start+(end-start)/2;
    const uint32_t left=build(s,start,l,depth+1);
    if (left==UINT32_MAX) return UINT32_MAX;
    const uint32_t right=build(s,l,end,depth+1);
    if (right==UINT32_MAX) return UINT32_MAX;
    s->nodes[idx]=(Node){lower,upper,left,0,right}; return idx;
}

static void refit(Scene *s) {
    /* Preorder build assigns both child indices after the parent. Tight leaf
     * bounds and a bottom-up union keep even secondary rays in the same pose. */
    for (uint32_t i=s->nn;i>0;--i) {
        Node *node=&s->nodes[i-1];
        if (!node->count) {
            const Node *a=&s->nodes[node->first], *b=&s->nodes[node->right];
            node->lo=lo(a->lo,b->lo); node->hi=hi(a->hi,b->hi);
            continue;
        }
        V lower=v(FLT_MAX,FLT_MAX,FLT_MAX), upper=scale(lower,-1);
        for (uint32_t j=node->first;j<node->first+node->count;++j) {
            if (s->any_hidden && triangle_hidden(s,j)) continue;
            const Tri *t=&s->tri[j];
            V q=add(t->p,t->ab), r=add(t->p,t->ac);
            lower=lo(lower,lo(t->p,lo(q,r))); upper=hi(upper,hi(t->p,hi(q,r)));
        }
        if (lower.x>upper.x) { node->lo=lower; node->hi=upper; continue; }
        node->lo=v(nextafterf(lower.x,-INFINITY),nextafterf(lower.y,-INFINITY),nextafterf(lower.z,-INFINITY));
        node->hi=v(nextafterf(upper.x,INFINITY),nextafterf(upper.y,INFINITY),nextafterf(upper.z,INFINITY));
    }
}

/* Restore origins from immutable data and replace the whole visibility lookup
 * before traversal. Sparse probes and resumed frames have no prior-frame dependency. */
uint32_t bf_beauty_motion_frame(uint64_t id,const double *offset,size_t n,const uint8_t *hidden,size_t nhidden) {
    Scene *s=(Scene *)(uintptr_t)id;
    if (!s->motion_limit || n!=3*(size_t)s->tracks || !bounded(offset,n,1e13) ||
        (nhidden && nhidden!=s->tracks)) return 0;
    if (nhidden && !s->hidden) {
        s->hidden=calloc((size_t)s->tracks+1,1);
        if (!s->hidden) return 0;
    }
    s->any_hidden=0;
    if (s->hidden) {
        /* Lookup zero is reserved for untracked, always visible triangles. */
        for (uint32_t j=0;j<s->tracks;++j) {
            uint8_t value=nhidden?hidden[j]:0;
            s->hidden[j+1]=value;
            s->any_hidden|=value;
        }
    }
    for (uint32_t i=0;i<s->nt;++i) {
        const MotionTri *m=&s->motion[i];
        if (!m->translate) continue;
        const double *d=offset+3*(m->track-1);
        s->tri[i].p=v((float)(m->origin[0]+d[0]),(float)(m->origin[1]+d[1]),(float)(m->origin[2]+d[2]));
    }
    refit(s);
    return 1;
}

static uint8_t srgb_channel(float x) {
    x=x<=.0031308f?12.92f*x:1.055f*powf(x,1/2.4f)-.055f;
    return (uint8_t)(sat(x)*255+.5f);
}
static uint8_t channel(float x) {
    /* Fixed Reinhard + standard sRGB. No Blender view-transform simulation. */
    if (!isfinite(x)) return x>0?255:0;
    x=fmaxf(0,x);
    return srgb_channel(x/(1+x));
}
static uint32_t preview_pack_rgb(V base) {
    return ((uint32_t)srgb_channel(base.x)<<16) | ((uint32_t)srgb_channel(base.y)<<8) | srgb_channel(base.z);
}
uint32_t bf_preview_linear_rgb(const double *base,size_t n) {
    return n==3?preview_pack_rgb(v((float)base[0],(float)base[1],(float)base[2])):0;
}
uint32_t bf_preview_base_rgb(uint64_t id,uint32_t material,double u,double y) {
    const Scene *s=(const Scene *)(uintptr_t)id;
    const Mat *m=&s->mat[material-1];
    // The supported direct graph replaces Base Color; it does not tint the image.
    V base=m->tex?sample_uv(s,&s->tex[m->tex-1],(float)(u-floor(u)),(float)(y-floor(y))):m->base;
    return preview_pack_rgb(base);
}
uint32_t bf_preview_image_view(uint64_t id, uint32_t index, const uint8_t **rgb, int *w, int *h) {
    const Scene *s = (const Scene *)(uintptr_t)id;
    if (!s || !index || index > s->nx) return 0;
    const Tex *tex = &s->tex[index-1];
    *rgb = tex->rgb; *w = tex->w; *h = tex->h;
    return index;
}
uint32_t bf_preview_texture_view(uint64_t id, uint32_t material, const uint8_t **rgb, int *w, int *h) {
    const Scene *s = (const Scene *)(uintptr_t)id;
    if (!s || !material || material > s->nm) return 0;
    return bf_preview_image_view(id, s->mat[material-1].tex, rgb, w, h);
}
typedef struct {
    const Scene *scene;
    const double *camera;
    uint8_t *rgb;
    uint32_t w,h,spp,depth;
    V eye,right,up,forward;
    Environment env,background;
    float gain;
    int linear;
    _Atomic int invalid_radiance;
#if BEAUTY_PTHREAD
    _Atomic uint32_t next_row;
#endif
} RenderJob;

static void le32(uint8_t *dst,uint32_t x) {
    dst[0]=(uint8_t)x; dst[1]=(uint8_t)(x>>8); dst[2]=(uint8_t)(x>>16); dst[3]=(uint8_t)(x>>24);
}

static void le_float(uint8_t *dst,float x) {
    uint32_t bits;
    memcpy(&bits,&x,sizeof bits);
    le32(dst,bits);
}

static void render_rows(RenderJob *job,uint32_t first,uint32_t end) {
    const double *a=job->camera;
    const uint32_t w=job->w,h=job->h,spp=job->spp,depth=job->depth;
    const V eye=job->eye,right=job->right,up=job->up,forward=job->forward;
    const float gain=job->gain;
    uint8_t *rgb=job->rgb;
    for (uint32_t y=first;y<end;++y) {
        uint8_t *row=job->linear?rgb+(size_t)y*(8+12*w):NULL;
        if (row) { le32(row,y); le32(row+4,12*w); }
        for (uint32_t x=0;x<w;++x) {
            V sum=v(0,0,0);
            uint32_t rng=hash(y*w+x);
            for (uint32_t j=0;j<spp;++j) {
                float sx=(2*(x+sample(&rng))/w-1)*(float)a[14]+(float)a[16];
                float sy=(1-2*(y+sample(&rng))/h)*(float)a[15]+(float)a[17];
                V d=add(forward,add(scale(right,sx),scale(up,sy)));
                float length=sqrtf(dot(d,d));
                if (length<=0) continue;
                Ray r=ray(eye,scale(d,1/length),(float)a[12]*length,(float)a[13]*length);
                sum=add(sum,path(job->scene,r,depth,&job->env,&job->background,&rng));
            }
            if (row) {
                V value=scale(sum,gain);
                if (!isfinite(value.x) || !isfinite(value.y) || !isfinite(value.z)) {
                    atomic_store_explicit(&job->invalid_radiance,1,memory_order_relaxed);
                    return;
                }
                le_float(row+8+4*x,value.z);
                le_float(row+8+4*(w+x),value.y);
                le_float(row+8+4*(2*w+x),value.x);
            } else {
                size_t i=3*((size_t)y*w+x);
                rgb[i]=channel(gain*sum.x); rgb[i+1]=channel(gain*sum.y); rgb[i+2]=channel(gain*sum.z);
            }
        }
    }
}

#if BEAUTY_PTHREAD
static uint32_t available_threads(void) {
#ifdef __linux__
    cpu_set_t mask;
    if (sched_getaffinity(0,sizeof mask,&mask)==0) {
        int count=CPU_COUNT(&mask);
        if (count>0) return count>THREAD_LIMIT?THREAD_LIMIT:(uint32_t)count;
    }
#endif
    long count=sysconf(_SC_NPROCESSORS_ONLN);
    return count<=0?1:count>THREAD_LIMIT?THREAD_LIMIT:(uint32_t)count;
}

static void *render_worker(void *arg) {
    RenderJob *job=arg;
    for (;;) {
        /* The queue only assigns disjoint rows; scene and camera are read-only. */
        uint32_t row=atomic_fetch_add_explicit(&job->next_row,ROW_BATCH,memory_order_relaxed);
        if (row>=job->h) return NULL;
        uint32_t end=row+ROW_BATCH;
        render_rows(job,row,end<job->h?end:job->h);
    }
}
#endif

uint32_t bf_beauty_prepare(uint64_t id) {
    Scene *s=(Scene *)(uintptr_t)id;
    if (s->nt && !s->nn) {
        if (build(s,0,s->nt,0)==UINT32_MAX) { s->nn=0; return 0; }
        /* Partition once using valid poses for every triangle, even hidden
         * ones, then tighten the first frame just as for subsequent frames. */
        if (s->any_hidden) refit(s);
    }
    return 1;
}

uint32_t bf_beauty_validate_camera(const double *a,size_t n) {
    return n==47 && bounded(a,n,1e13) && a[12]>0 && a[13]>a[12];
}

static uint32_t render(uint64_t id,const double *a,size_t n,uint32_t w,uint32_t h,
                       uint32_t spp,uint32_t depth,uint32_t threads,uint8_t *rgb,size_t size,int linear) {
    Scene *s=(Scene *)(uintptr_t)id;
    uint64_t pixels=(uint64_t)w*h;
    if (!w || !h || !spp || spp>2048 || depth<2 || depth>32 || threads>THREAD_LIMIT ||
        pixels>UINT64_C(1000000000)/spp/depth || size!=(linear?12*pixels+8*(uint64_t)h:3*pixels) ||
        !bf_beauty_validate_camera(a,n)) return 0;
    if (!bf_beauty_prepare(id)) return 0;
    RenderJob job={.scene=s,.camera=a,.rgb=rgb,.w=w,.h=h,.spp=spp,.depth=depth,.linear=linear,
        .eye=from(a),.right=from(a+3),.up=from(a+6),.forward=from(a+9),
        .env=environment(a+19),.background=environment(a+33),.gain=exp2f((float)a[18])/(float)spp};
    atomic_init(&job.invalid_radiance,0);
#if BEAUTY_PTHREAD
    if (!threads) threads=available_threads();
    uint32_t batches=(h+ROW_BATCH-1)/ROW_BATCH;
    if (threads>batches) threads=batches;
    if (threads>1) {
        pthread_t workers[THREAD_LIMIT-1];
        uint32_t started=0;
        atomic_init(&job.next_row,0);
        /* If creation fails, the caller and any started workers drain the same queue. */
        while (started<threads-1 && pthread_create(&workers[started],NULL,render_worker,&job)==0) ++started;
        render_worker(&job);
        /* Only this caller joins, exactly once per valid joinable worker. A broken
         * join invariant cannot safely return the borrowed scene/buffers to Blood. */
        for (uint32_t i=0;i<started;++i) if (pthread_join(workers[i],NULL)!=0) abort();
        return !atomic_load_explicit(&job.invalid_radiance,memory_order_relaxed);
    }
#endif
    render_rows(&job,0,h);
    return !atomic_load_explicit(&job.invalid_radiance,memory_order_relaxed);
}

uint32_t bf_beauty_render(uint64_t id,const double *a,size_t n,uint32_t w,uint32_t h,
                          uint32_t spp,uint32_t depth,uint32_t threads,uint8_t *rgb,size_t size) {
    return render(id,a,n,w,h,spp,depth,threads,rgb,size,0);
}

uint32_t bf_beauty_render_linear(uint64_t id,const double *a,size_t n,uint32_t w,uint32_t h,
                                 uint32_t spp,uint32_t depth,uint32_t threads,uint8_t *rows,size_t size) {
    return render(id,a,n,w,h,spp,depth,threads,rows,size,1);
}

#include "beauty_cuda.h"
#include "beauty_vulkan_finals.h"
