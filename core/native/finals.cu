/* Optional Linux SM89 project finals module. One device, one job, one stream. */
#include <cuda_runtime.h>
#include <nvml.h>
#include <cfloat>
#include <cstdio>
#include <cstring>
#include <unistd.h>
#include "preview_material.h"
__device__ static unsigned long long ray_counts[2];
#include "beauty_trace.h"
#include "cuda_abi.h"

#define CUDA_OK(call) do { cudaError_t e=(call); if (e!=cudaSuccess) { \
    fprintf(stderr,"CUDA %s: %s\n",#call,cudaGetErrorString(e)); return 0; } } while (0)
#define NVML_OK(call) do { nvmlReturn_t e=(call); if (e!=NVML_SUCCESS) { \
    fprintf(stderr,"CUDA %s: %s\n",#call,nvmlErrorString(e)); return 0; } } while (0)

/* Check before creating a context. This is admission, not a scheduler lease. */
static int idle_device(const char *uuid,char *driver) {
    NVML_OK(nvmlInit_v2());
    struct Shutdown { ~Shutdown() { nvmlShutdown(); } } shutdown;
    NVML_OK(nvmlSystemGetDriverVersion(driver,NVML_SYSTEM_DRIVER_VERSION_BUFFER_SIZE));
    nvmlDevice_t device;
    NVML_OK(nvmlDeviceGetHandleByUUID(uuid,&device));
    // A just-completed writer can remain in the previous utilization sample.
    for (int i=0;i<11;i++) {
        nvmlUtilization_t usage;
        NVML_OK(nvmlDeviceGetUtilizationRates(device,&usage));
        unsigned count=0;
        nvmlReturn_t status=nvmlDeviceGetComputeRunningProcesses(device,&count,nullptr);
        if (status==NVML_ERROR_INSUFFICIENT_SIZE || count) break;
        NVML_OK(status);
        if (!usage.gpu && !usage.memory) return 1;
        if (i<10) usleep(100000);
    }
    fprintf(stderr,"CUDA: requested GPU is busy\n");
    return 0;
}

__global__ void render_kernel(const Scene *,const double *,unsigned,unsigned,unsigned,unsigned,V *);

extern "C" int bf_cuda_init_v1(const char *uuid,char revision[128]) {
    char driver[NVML_SYSTEM_DRIVER_VERSION_BUFFER_SIZE]={};
    if (!idle_device(uuid,driver)) return 0;
    int count=0, runtime=0;
    CUDA_OK(cudaGetDeviceCount(&count));
    if (count!=1) { fprintf(stderr,"CUDA: expected exactly one visible device\n"); return 0; }
    cudaDeviceProp props{};
    CUDA_OK(cudaGetDeviceProperties(&props,0));
    char actual[41]="GPU-";
    int pos=4;
    for (int i=0;i<16;i++) {
        if (i==4 || i==6 || i==8 || i==10) actual[pos++]='-';
        pos+=snprintf(actual+pos,3,"%02x",(unsigned char)props.uuid.bytes[i]);
    }
    if (strcmp(actual,uuid) || props.major!=8 || props.minor!=9) {
        fprintf(stderr,"CUDA: device UUID mismatch or unsupported architecture (requires SM89)\n");
        return 0;
    }
    CUDA_OK(cudaSetDevice(0));
    CUDA_OK(cudaRuntimeGetVersion(&runtime));
    cudaFuncAttributes attributes{};
    CUDA_OK(cudaFuncGetAttributes(&attributes,render_kernel));
    int n=snprintf(revision,128,"sm89:%s:%d",driver,runtime);
    if (n<0 || n>=128) return 0;
    fprintf(stderr,"CUDA device=%s uuid=%s pci=%04x:%02x:%02x runtime=%s\n",
            props.name,actual,props.pciDomainID,props.pciBusID,props.pciDeviceID,revision);
    return 1;
}

__global__ void render_kernel(const Scene *s,const double *a,unsigned w,unsigned h,unsigned spp,unsigned depth,V *out) {
    unsigned id=blockIdx.x*blockDim.x+threadIdx.x;
    if (id>=w*h) return;
    unsigned x=id%w,y=id/w,rng=hash(id);
    V eye=from(a),right=from(a+3),up=from(a+6),forward=from(a+9),sum=v(0,0,0);
    Environment env=environment(a+19),bg=environment(a+33);
    for (unsigned j=0;j<spp;j++) {
        float sx=(2*(x+sample(&rng))/w-1)*(float)a[14]+(float)a[16];
        float sy=(1-2*(y+sample(&rng))/h)*(float)a[15]+(float)a[17];
        V d=add(forward,add(scale(right,sx),scale(up,sy)));
        float length=sqrtf(dot(d,d));
        if (length<=0) continue;
        Ray r=ray(eye,scale(d,1/length),(float)a[12]*length,(float)a[13]*length);
        sum=add(sum,path(s,r,depth,&env,&bg,&rng));
    }
    out[id]=scale(sum,exp2f((float)a[18])/spp);
}

template<class T> struct Buffer {
    T *p=nullptr;
    ~Buffer() { if (p) cudaFree(p); }
    int upload(const T *src,size_t n) {
        CUDA_OK(cudaMalloc(&p,n*sizeof(T)));
        if (src) CUDA_OK(cudaMemcpy(p,src,n*sizeof(T),cudaMemcpyHostToDevice));
        return 1;
    }
};

extern "C" int bf_cuda_render_v1(const Tri *tri,uint32_t nt,const Node *nodes,uint32_t nn,
                                 const Mat *mat,uint32_t nm,const double *a,uint32_t w,uint32_t h,
                                 uint32_t spp,uint32_t depth,V *out) {
    return bf_cuda_lamps_v1(tri,nt,nodes,nn,mat,nm,nullptr,0,a,w,h,spp,depth,out);
}

extern "C" int bf_cuda_lamps_v1(const Tri *tri,uint32_t nt,const Node *nodes,uint32_t nn,
                                const Mat *mat,uint32_t nm,const Light *lights,uint32_t nl,
                                const double *a,uint32_t w,uint32_t h,uint32_t spp,uint32_t depth,V *out) {
    if (nl>2 || (nl && !lights)) return 0;
    for (uint32_t i=0;i<nl;i++) if (lights[i].kind>1) return 0;
    return bf_cuda_disk_v1(tri,nt,nodes,nn,mat,nm,lights,nl,a,w,h,spp,depth,out);
}

extern "C" int bf_cuda_disk_v1(const Tri *tri,uint32_t nt,const Node *nodes,uint32_t nn,
                               const Mat *mat,uint32_t nm,const Light *lights,uint32_t nl,
                               const double *a,uint32_t w,uint32_t h,uint32_t spp,uint32_t depth,V *out) {
    return bf_cuda_texture_v1(tri,nt,nodes,nn,mat,nm,lights,nl,nullptr,0,nullptr,a,w,h,spp,depth,out);
}

extern "C" int bf_cuda_texture_v1(const Tri *tri,uint32_t nt,const Node *nodes,uint32_t nn,
                                  const Mat *mat,uint32_t nm,const Light *lights,uint32_t nl,
                                  const Tex *tex,uint32_t nx,const float *srgb,
                                  const double *a,uint32_t w,uint32_t h,uint32_t spp,uint32_t depth,V *out) {
    if (nt>TRI_LIMIT || nn>2*nt || nm>MATERIAL_LIMIT || w>1920 || h>1920 || nl>2 || (nl && !lights)) return 0;
    if (nx>TEXTURE_LIMIT || (nx && (!tex || !srgb))) return 0;
    for (uint32_t i=0;i<nm;i++) if (mat[i].tex>nx) return 0;
    size_t pixels=0;
    for (uint32_t i=0;i<nx;i++) {
        if (!tex[i].rgb || tex[i].w<=0 || tex[i].h<=0 || size_t(tex[i].w)*tex[i].h>TEXELS_LIMIT-pixels) return 0;
        pixels+=size_t(tex[i].w)*tex[i].h;
    }
    size_t bytes=nt*sizeof(Tri)+nn*sizeof(Node)+nm*sizeof(Mat)+sizeof(Scene)+47*sizeof(double)+w*h*sizeof(V)+3*pixels;
    if (bytes>size_t(640)*1024*1024) return 0;
    Buffer<Tri> t;
    Buffer<Node> n;
    Buffer<Mat> m;
    Buffer<Scene> scene;
    Buffer<double> cam;
    Buffer<V> rgb;
    if (!t.upload(tri,nt) || !n.upload(nodes,nn) || !m.upload(mat,nm)) return 0;
    Scene packet{};
    Buffer<unsigned char> atlas;
    if (nx) {
        if (!atlas.upload(nullptr,3*pixels)) return 0;
        memcpy(packet.srgb,srgb,sizeof packet.srgb);
        packet.tint_textures=1;
        packet.nx=nx;
        size_t offset=0;
        for (uint32_t i=0;i<nx;i++) {
            size_t count=3*size_t(tex[i].w)*tex[i].h;
            CUDA_OK(cudaMemcpy(atlas.p+offset,tex[i].rgb,count,cudaMemcpyHostToDevice));
            packet.tex[i]={atlas.p+offset,tex[i].w,tex[i].h};
            offset+=count;
        }
    }
    packet.tri=t.p; packet.nt=nt;
    packet.nodes=n.p; packet.nn=nn;
    packet.mat=m.p; packet.nm=nm;
    for (uint32_t i=0;i<nl;i++) {
        if (lights[i].kind>1 && !(lights[i].kind==4 && lights[i].disk==1)) return 0;
        packet.lights[i]=lights[i];
    }
    packet.nl=nl;
    if (!scene.upload(&packet,1) || !cam.upload(a,47) || !rgb.upload(nullptr,w*h)) return 0;
    unsigned long long rays[2]={};
    CUDA_OK(cudaMemcpyToSymbol(ray_counts,rays,sizeof rays));
    render_kernel<<<(w*h+127)/128,128>>>(scene.p,cam.p,w,h,spp,depth,rgb.p);
    CUDA_OK(cudaGetLastError());
    CUDA_OK(cudaDeviceSynchronize());
    CUDA_OK(cudaMemcpyFromSymbol(rays,ray_counts,sizeof rays));
    CUDA_OK(cudaMemcpy(out,rgb.p,w*h*sizeof(V),cudaMemcpyDeviceToHost));
    fprintf(stderr,"CUDA triangles=%u nodes=%u primary=%llu secondary=%llu buffers=%zu\n",nt,nn,rays[0],rays[1],bytes);
    return rays[0]==(unsigned long long)w*h*spp;
}
