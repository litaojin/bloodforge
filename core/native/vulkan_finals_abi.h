#ifndef BF_VULKAN_FINALS_ABI_H
#define BF_VULKAN_FINALS_ABI_H

/* Linux little-endian, IEEE binary32; no Vulkan SDK or Scene internals here.
 * std430 array strides and std430 push offsets are fixed by finals.comp. */
#include <stddef.h>
#include <stdint.h>

#define BF_VKF_SIDE 256u
#define BF_VKF_SPP 64u
#define BF_VKF_DEPTH 2u
#define BF_VKF_TRIS 4096u
#define BF_VKF_NODES (2u*BF_VKF_TRIS-1u)
#define BF_VKF_MATS 512u
#define BF_VKF_REVISION 128u
#define BF_VKF_EMBEDDED_OFFSET 96u

typedef struct { float p[3]; uint32_t m; float ab[4], ac[4]; } VkfTri;
typedef struct { float lo[3]; uint32_t first; float hi[3]; uint32_t count, child[4]; } VkfNode;
typedef struct { float base_rough[4], emission_metal[4]; } VkfMat;
typedef struct { float position_active[4], power[4]; } VkfPoint;
typedef struct {
    float eye[4], right[4], up[4], forward[4], film[4], env_exposure[4], bg[4];
    uint32_t dims[4]; /* width, height, spp, tile start|end<<16 */
} VkfFrame;
typedef struct { float rgb[3]; uint32_t stats; } VkfPixel;
_Static_assert(sizeof(VkfTri)==48 && offsetof(VkfTri,m)==12 && offsetof(VkfTri,ab)==16 && offsetof(VkfTri,ac)==32, "triangle layout");
_Static_assert(sizeof(VkfNode)==48 && offsetof(VkfNode,first)==12 && offsetof(VkfNode,hi)==16 &&
               offsetof(VkfNode,count)==28 && offsetof(VkfNode,child)==32, "node layout");
_Static_assert(sizeof(VkfMat)==32 && offsetof(VkfMat,emission_metal)==16, "material layout");
_Static_assert(sizeof(VkfPoint)==32 && offsetof(VkfPoint,power)==16, "point layout");
_Static_assert(sizeof(VkfFrame)==128 && offsetof(VkfFrame,film)==64 && offsetof(VkfFrame,dims)==112, "push layout");
_Static_assert(sizeof(VkfPixel)==16 && offsetof(VkfPixel,stats)==12, "output layout");

/* Module owns device resources; inputs and output are borrowed until return. */
typedef void *VkfOpenV1(uint32_t software, uint8_t revision[BF_VKF_REVISION]);
typedef void VkfCloseV1(void *context);
typedef int VkfRenderV1(void *context, const VkfTri *, uint32_t, const VkfNode *, uint32_t,
                        const VkfMat *, uint32_t, const VkfFrame *, VkfPixel *);
/* Optional point extension. Same unlit ABI and module name; an old module
 * must never receive a lit packet or be opened for a job that requires one. */
typedef int VkfRenderPointV1(void *context, const VkfTri *, uint32_t, const VkfNode *, uint32_t,
                             const VkfMat *, uint32_t, const VkfFrame *, const VkfPoint *, VkfPixel *);
#ifdef BF_VULKAN_EMBEDDED
void *bf_vk_finals_open_embedded(uint32_t software, uint8_t revision[BF_VKF_REVISION], uint32_t *failure);
VkfCloseV1 bf_vk_finals_close_v1;
VkfRenderV1 bf_vk_finals_render_v1;
VkfRenderPointV1 bf_vk_finals_render_point_v1;
#endif
#endif
