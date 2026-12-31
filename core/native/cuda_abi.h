/* V1: borrowed flat arrays, 47 doubles, row-major linear RGB. No Scene pointers
 * cross the ABI. Bump both exported names for layout or convention changes. */
#ifdef __cplusplus
extern "C" {
#define BF_ASSERT static_assert
#else
#define BF_ASSERT _Static_assert
#endif
BF_ASSERT(sizeof(Tri)==64 && sizeof(Node)==36 && sizeof(Mat)==36 && sizeof(V)==12,"CUDA V1 layout");
BF_ASSERT(sizeof(Light)==68,"CUDA lamps extension layout");
#undef BF_ASSERT
typedef int CudaInitV1(const char *uuid,char revision[128]);
typedef int CudaRenderV1(const Tri *,uint32_t,const Node *,uint32_t,const Mat *,uint32_t,
                         const double *,uint32_t,uint32_t,uint32_t,uint32_t,V *);
extern CudaInitV1 bf_cuda_init_v1;
extern CudaRenderV1 bf_cuda_render_v1;
/* Optional extension, so old modules can still resume unlit jobs. */
typedef int CudaLampsV1(const Tri *,uint32_t,const Node *,uint32_t,const Mat *,uint32_t,
                        const Light *,uint32_t,const double *,uint32_t,uint32_t,uint32_t,uint32_t,V *);
extern CudaLampsV1 bf_cuda_lamps_v1;
extern CudaLampsV1 bf_cuda_disk_v1;
/* Stage RGB8 images and the host's 256-entry sRGB transfer table. */
typedef int CudaTextureV1(const Tri *,uint32_t,const Node *,uint32_t,const Mat *,uint32_t,
                          const Light *,uint32_t,const Tex *,uint32_t,const float *,
                          const double *,uint32_t,uint32_t,uint32_t,uint32_t,V *);
extern CudaTextureV1 bf_cuda_texture_v1;
#ifdef __cplusplus
}
#endif
