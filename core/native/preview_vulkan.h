#ifndef BF_PREVIEW_VULKAN_H
#define BF_PREVIEW_VULKAN_H

#include <stdint.h>
#include "preview_material.h"

/* Raster ABI shared by the embedded renderer and the legacy test module.
 * Triangle-list vertices: NDC x/y (top is -1), reverse depth [0,1], linear
 * UNORM gray code [0,1]. Output is tightly packed, top-first RGB8.
 * info is NUL-terminated printable device identity on success, operation on error. */
#define BF_VULKAN_MODULE "bloodforge-vulkan-v1.so"
#define BF_VULKAN_INFO 320
#define BF_VULKAN_MAX_FLOATS (1000000u * 3u * 4u)
#define BF_VULKAN_COLOR_STRIDE 8u
#define BF_VULKAN_NORMAL_STRIDE 6u
#define BF_VULKAN_COLOR_MAX_FLOATS (1000000u * 3u * BF_VULKAN_COLOR_STRIDE)
enum { BF_VK_OK = 0, BF_VK_MODULE_MISSING, BF_VK_NO_DEVICE, BF_VK_FAILED,
       BF_VK_MODULE_LOAD_FAILED, BF_VK_MODULE_BAD_ABI, BF_VK_MODULE_NO_SESSION, BF_VK_MODULE_NO_COLOR,
       /* Outstanding driver work may race ordinary process-exit destructors. */
       BF_VK_QUARANTINED, BF_VK_MODULE_NO_COLOR_SESSION, BF_VK_NO_DRIVER, BF_VK_MODULE_NO_DEPTH_SESSION,
       BF_VK_MODULE_NO_IDS_SESSION, BF_VK_LOADER_UNAVAILABLE, BF_VK_MODULE_NO_NORMALS_SESSION };
enum { BF_VK_LIT_NOT_EMBEDDED = 25 };
typedef uint32_t (*BfVulkanDraw)(uint32_t backend, uint32_t width, uint32_t height,
    const float *vertices, uint64_t count, uint8_t *rgb, uint64_t rgb_size, char *info);
/* A session is serial, fixed-size and bound to one device. Discard it after any failed draw. */
typedef uint32_t (*BfVulkanSessionOpen)(uint32_t backend, uint32_t width, uint32_t height,
    void **session, char *info);
typedef uint32_t (*BfVulkanSessionDraw)(void *session, const float *vertices, uint64_t count,
    uint8_t *rgb, uint64_t rgb_size, char *info);
typedef void (*BfVulkanSessionClose)(void *session);

/* Same xyz as Clay, then RGB24 as an exact float, then (u/z, v/z, 1/z)
 * scaled per triangle, and a flat 1-based packed image ID (0 = RGB24).
 * Sparse, 0-based image array; texels are top-first sRGB bytes. The module
 * copies all borrowed data before submitting any commands. */
typedef struct { const uint8_t *rgb; uint32_t w, h; } BfVulkanColorImage;
/* The Color session copies immutable images on open, and uses the same draw
 * and close ABI as Clay. Future frames must only reference staged image IDs. */
typedef uint32_t (*BfVulkanColorSessionOpen)(uint32_t backend, uint32_t width, uint32_t height,
    const BfVulkanColorImage *images, uint32_t image_count, void **session, char *info);
typedef uint32_t (*BfVulkanColor)(uint32_t backend, uint32_t width, uint32_t height,
    const float *vertices, uint64_t count, const BfVulkanColorImage *images, uint32_t image_count,
    uint8_t *rgb, uint64_t rgb_size, char *info);

uint32_t bf_vulkan_draw_v1(uint32_t, uint32_t, uint32_t, const float *, uint64_t, uint8_t *, uint64_t, char *);
uint32_t bf_vulkan_color_v1(uint32_t, uint32_t, uint32_t, const float *, uint64_t,
    const BfVulkanColorImage *, uint32_t, uint8_t *, uint64_t, char *);
uint32_t bf_vulkan_session_open_v1(uint32_t, uint32_t, uint32_t, void **, char *);
uint32_t bf_vulkan_session_draw_v1(void *, const float *, uint64_t, uint8_t *, uint64_t, char *);
uint32_t bf_vulkan_color_session_open_v1(uint32_t, uint32_t, uint32_t,
    const BfVulkanColorImage *, uint32_t, void **, char *);
uint32_t bf_vulkan_depth_session_open_v1(uint32_t, uint32_t, uint32_t, void **, char *);
/* Same D32 visibility as linear depth; outputs uint32 clipped triangle keys. */
uint32_t bf_vulkan_depth_keys_session_open_v1(uint32_t, uint32_t, uint32_t, void **, char *);
uint32_t bf_vulkan_ids_session_open_v1(uint32_t, uint32_t, uint32_t, void **, char *);
/* NDC x/y, reverse depth, signed winding normal XYZ. Draw returns top-first RGB f32le. */
uint32_t bf_vulkan_normals_session_open_v1(uint32_t, uint32_t, uint32_t, void **, char *);
void bf_vulkan_session_close_v1(void *);
#ifdef BF_VULKAN_EMBEDDED
/* CLI-only cancellation state for Blender lit MP4 publication. */
uint32_t bf_vulkan_lit_cancelled(void);
uint32_t bf_vulkan_embedded_lit_open(uint32_t, uint32_t, uint32_t, const float *, uint64_t, void **, char *);
uint32_t bf_vulkan_embedded_lit_draw(void *, const float *, uint64_t, uint8_t *, uint64_t, char *);
#endif

#endif
