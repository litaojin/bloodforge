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
#define BF_VKF_TEXTURES 256u
#define BF_VKF_TEXELS (1024u*1024u)

typedef struct { float p[3]; uint32_t m; float ab[4], ac[4]; } VkfTri;
typedef struct { float lo[3]; uint32_t first; float hi[3]; uint32_t count, child[4]; } VkfNode;
typedef struct { float base_rough[4], emission_metal[4]; } VkfMat;
typedef struct { float position_active[4], power[4]; } VkfPoint;
/* Directional pipelines: incident.xyz is the unit +Z axis
 * of the evaluated lamp transform (toward the light). Both w lanes reserved. */
typedef struct { float incident[4], power[4]; } VkfDirectional;
/* Mixed extension: prepend a directional record to the point scene block
 * (solid or textured). Legacy layouts and descriptor bindings are unchanged. */
typedef struct { VkfDirectional directional; VkfPoint point; } VkfMixed;
/* Analytic disk: center and area, unit +Z (toward light), normalized emitted
 * RGB, and two full-diameter world-space spans. Other w lanes are reserved. */
typedef struct { float center_area[4], incident[4], power[4], span_u[4], span_v[4]; } VkfDisk;
typedef struct { VkfDirectional directional; VkfDisk disk; } VkfDiskDirectional;
typedef struct {
    float eye[4], right[4], up[4], forward[4], film[4], env_exposure[4], bg[4];
    uint32_t dims[4]; /* width, height, spp, tile start|end<<16 */
} VkfFrame;
typedef struct { float rgb[3]; uint32_t stats; } VkfPixel;
/* Texture extension: m low 16 bits = material, high 16 = one-based texture
 * (zero for solid). ab.w/ac.w = first corner UV. */
typedef struct { VkfTri tri; float uv_tail[4]; } VkfTexTri;
typedef struct { const uint8_t *rgb; uint32_t width, height; } VkfImage;
typedef struct {
    /* Appended after the pipeline-specific light packet. */
    uint32_t counts[4]; /* material count, texture count, reserved */
    VkfMat mats[BF_VKF_MATS];
    uint32_t images[BF_VKF_TEXTURES][4]; /* atlas word offset, width, height, reserved */
    float srgb[256];
    uint32_t atlas[]; /* one RGB8 texel per word, R in low byte */
} VkfTextureData;
_Static_assert(sizeof(VkfTri)==48 && offsetof(VkfTri,m)==12 && offsetof(VkfTri,ab)==16 && offsetof(VkfTri,ac)==32, "triangle layout");
_Static_assert(sizeof(VkfNode)==48 && offsetof(VkfNode,first)==12 && offsetof(VkfNode,hi)==16 &&
               offsetof(VkfNode,count)==28 && offsetof(VkfNode,child)==32, "node layout");
_Static_assert(sizeof(VkfMat)==32 && offsetof(VkfMat,emission_metal)==16, "material layout");
_Static_assert(sizeof(VkfPoint)==32 && offsetof(VkfPoint,power)==16, "point layout");
_Static_assert(sizeof(VkfDirectional)==32 && offsetof(VkfDirectional,power)==16, "directional layout");
_Static_assert(sizeof(VkfMixed)==64 && offsetof(VkfMixed,point)==32, "mixed light layout");
_Static_assert(sizeof(VkfDisk)==80 && offsetof(VkfDisk,incident)==16 && offsetof(VkfDisk,power)==32 &&
               offsetof(VkfDisk,span_u)==48 && offsetof(VkfDisk,span_v)==64, "disk light layout");
_Static_assert(sizeof(VkfDiskDirectional)==112 && offsetof(VkfDiskDirectional,disk)==32, "disk and directional layout");
_Static_assert(sizeof(VkfFrame)==128 && offsetof(VkfFrame,film)==64 && offsetof(VkfFrame,dims)==112, "push layout");
_Static_assert(sizeof(VkfPixel)==16 && offsetof(VkfPixel,stats)==12, "output layout");
_Static_assert(sizeof(VkfTexTri)==64 && offsetof(VkfTexTri,uv_tail)==48, "texture triangle layout");
_Static_assert(offsetof(VkfTextureData,counts)==0 && offsetof(VkfTextureData,mats)==16 &&
               offsetof(VkfTextureData,images)==16400 && offsetof(VkfTextureData,srgb)==20496 &&
               offsetof(VkfTextureData,atlas)==21520, "texture storage layout");

/* Module owns device resources; inputs and output are borrowed until return. */
typedef void *VkfOpenV1(uint32_t software, uint8_t revision[BF_VKF_REVISION]);
typedef void VkfCloseV1(void *context);
typedef int VkfRenderV1(void *context, const VkfTri *, uint32_t, const VkfNode *, uint32_t,
                        const VkfMat *, uint32_t, const VkfFrame *, VkfPixel *);
/* Optional point extension. Same unlit ABI and module name; an old module
 * must never receive a lit packet or be opened for a job that requires one. */
typedef int VkfRenderPointV1(void *context, const VkfTri *, uint32_t, const VkfNode *, uint32_t,
                             const VkfMat *, uint32_t, const VkfFrame *, const VkfPoint *, VkfPixel *);
/* Extension owns a packed copy of images and LUT by the time open returns. */
typedef void *VkfOpenTextureV1(uint32_t software, uint8_t revision[BF_VKF_REVISION],
                               const VkfImage *, uint32_t, const float srgb[256]);
typedef int VkfRenderTextureV1(void *context, const VkfTexTri *, uint32_t, const VkfNode *, uint32_t,
                               const VkfMat *, uint32_t, const VkfFrame *, const VkfPoint *, VkfPixel *);
/* Both directional symbols are required before opening the device. Existing
 * v1 entry points, contexts, and point/texture packets keep their semantics. */
typedef int VkfRenderDirectionalV1(void *context, const VkfTri *, uint32_t, const VkfNode *, uint32_t,
                                   const VkfMat *, uint32_t, const VkfFrame *, const VkfDirectional *, VkfPixel *);
/* Combined extension: the VkfOpenTextureV1 signature is reused, but the
 * render symbol takes directional data instead of point data. The first 32
 * bytes of the texture storage block carry VkfDirectional for this pipeline. */
typedef int VkfRenderDirectionalTextureV1(void *context, const VkfTexTri *, uint32_t, const VkfNode *, uint32_t,
                                          const VkfMat *, uint32_t, const VkfFrame *, const VkfDirectional *, VkfPixel *);
/* The matching open/render pair is required before opening the device. Mixed
 * output uses stats bit 30 as the ninth shadow-count bit (up to 4*spp). */
typedef int VkfRenderMixedV1(void *context, const VkfTri *, uint32_t, const VkfNode *, uint32_t,
                             const VkfMat *, uint32_t, const VkfFrame *, const VkfMixed *, VkfPixel *);
typedef int VkfRenderMixedTextureV1(void *context, const VkfTexTri *, uint32_t, const VkfNode *, uint32_t,
                                    const VkfMat *, uint32_t, const VkfFrame *, const VkfMixed *, VkfPixel *);
/* Disk uses a separate open/render pair and the existing single-light stats. */
typedef int VkfRenderDiskV1(void *context, const VkfTri *, uint32_t, const VkfNode *, uint32_t,
                            const VkfMat *, uint32_t, const VkfFrame *, const VkfDisk *, VkfPixel *);
typedef int VkfRenderDiskTextureV1(void *context, const VkfTexTri *, uint32_t, const VkfNode *, uint32_t,
                                   const VkfMat *, uint32_t, const VkfFrame *, const VkfDisk *, VkfPixel *);
/* Combined disk and directional uses the same nine shadow bits as VkfMixed. */
typedef int VkfRenderDiskDirectionalV1(void *context, const VkfTri *, uint32_t, const VkfNode *, uint32_t,
                                       const VkfMat *, uint32_t, const VkfFrame *, const VkfDiskDirectional *, VkfPixel *);
typedef int VkfRenderDiskDirectionalTextureV1(void *context, const VkfTexTri *, uint32_t, const VkfNode *, uint32_t,
                                              const VkfMat *, uint32_t, const VkfFrame *, const VkfDiskDirectional *, VkfPixel *);
#endif
