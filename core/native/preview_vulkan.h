#ifndef BF_PREVIEW_VULKAN_H
#define BF_PREVIEW_VULKAN_H

#include <stdint.h>
#include "preview_material.h"

/* Optional same-directory module, versioned independently of the core CLI.
 * Triangle-list vertices: NDC x/y (top is -1), reverse depth [0,1], linear
 * UNORM gray code [0,1]. Output is tightly packed, top-first RGB8.
 * info is NUL-terminated printable device identity on success, operation on error. */
#define BF_VULKAN_MODULE "bloodforge-vulkan-v1.so"
#define BF_VULKAN_RENDER "bf_vulkan_draw_v1"
#define BF_VULKAN_COLOR "bf_vulkan_color_v1"
#define BF_VULKAN_SESSION_OPEN "bf_vulkan_session_open_v1"
#define BF_VULKAN_COLOR_SESSION_OPEN "bf_vulkan_color_session_open_v1"
/* Uses existing serial draw/close ABI with 4 bytes/pixel (top-first f32le).
 * Vertex xy = NDC, z = numerator / metres, w = frame-wide numerator. */
#define BF_VULKAN_DEPTH_SESSION_OPEN "bf_vulkan_depth_session_open_v1"
/* Same 4-word stride as Clay: x, y, reverse depth (f32), then mesh ID (u32).
 * The draw ABI counts 32-bit words; only the last word changes interpretation.
 * Output is top-first u32le, with zero reserved for background. */
#define BF_VULKAN_IDS_SESSION_OPEN "bf_vulkan_ids_session_open_v1"
/* Six float32 words: NDC x/y, reverse depth, then the original face's
 * signed camera-space normal (XYZ). Output is top-first RGB f32le. */
#define BF_VULKAN_NORMALS_SESSION_OPEN "bf_vulkan_normals_session_open_v1"
/* World-space XYZ and RGB24-as-float. Open uploads and renders the shadow
 * map; draw takes a 16-float column-major GL-style camera matrix. Optional
 * update replaces the same-size packet and refits/renders the shadow map.
 * Rejected input leaves the last good pose drawable; a Vulkan failure during
 * refresh makes the session unusable (close it; quarantine still applies). */
#define BF_VULKAN_LIT_SESSION_OPEN "bf_vulkan_lit_session_open_v1"
#define BF_VULKAN_LIT_SUN_SESSION_OPEN "bf_vulkan_lit_sun_session_open_v1"
#define BF_VULKAN_LIT_POINT_SESSION_OPEN "bf_vulkan_lit_point_session_open_v1"
#define BF_VULKAN_LIT_MIXED_SESSION_OPEN "bf_vulkan_lit_mixed_session_open_v1"
/* Texture-session wire layout, but requires the seven-double point packet. */
#define BF_VULKAN_LIT_POINT_TEXTURE_SESSION_OPEN "bf_vulkan_lit_point_texture_session_open_v1"
#define BF_VULKAN_LIT_TEXTURE_SESSION_OPEN "bf_vulkan_lit_texture_session_open_v1"
/* Same texture ABI, but RGB24 on textured corners is a tint, not ignored. */
#define BF_VULKAN_PROJECT_LIT_TEXTURE_SESSION_OPEN "bf_vulkan_project_lit_texture_session_open_v1"
#define BF_VULKAN_LIT_SESSION_DRAW "bf_vulkan_lit_session_draw_v1"
#define BF_VULKAN_LIT_SESSION_UPDATE "bf_vulkan_lit_session_update_v1"
#define BF_VULKAN_LIT_POINT_SESSION_UPDATE "bf_vulkan_lit_point_session_update_v1"
#define BF_VULKAN_LIT_MIXED_SESSION_UPDATE "bf_vulkan_lit_mixed_session_update_v1"
#define BF_VULKAN_SESSION_DRAW "bf_vulkan_session_draw_v1"
#define BF_VULKAN_SESSION_CLOSE "bf_vulkan_session_close_v1"
#define BF_VULKAN_INFO 320
#define BF_VULKAN_MAX_FLOATS (1000000u * 3u * 4u)
#define BF_VULKAN_COLOR_STRIDE 8u
#define BF_VULKAN_NORMAL_STRIDE 6u
#define BF_VULKAN_LIT_TEXTURE_STRIDE 7u
#define BF_VULKAN_COLOR_MAX_FLOATS (1000000u * 3u * BF_VULKAN_COLOR_STRIDE)
enum { BF_VK_OK = 0, BF_VK_MODULE_MISSING, BF_VK_NO_DEVICE, BF_VK_FAILED,
       BF_VK_MODULE_LOAD_FAILED, BF_VK_MODULE_BAD_ABI, BF_VK_MODULE_NO_SESSION, BF_VK_MODULE_NO_COLOR,
       /* Outstanding driver work may race ordinary process-exit destructors. */
       BF_VK_QUARANTINED, BF_VK_MODULE_NO_COLOR_SESSION, BF_VK_MODULE_NO_DEPTH_SESSION,
       BF_VK_MODULE_NO_IDS_SESSION, BF_VK_MODULE_NO_NORMALS_SESSION, BF_VK_MODULE_NO_LIT_SESSION };
typedef uint32_t (*BfVulkanDraw)(uint32_t backend, uint32_t width, uint32_t height,
    const float *vertices, uint64_t count, uint8_t *rgb, uint64_t rgb_size, char *info);
/* A session is serial, fixed-size and bound to one device. Discard it after any failed draw. */
typedef uint32_t (*BfVulkanSessionOpen)(uint32_t backend, uint32_t width, uint32_t height,
    void **session, char *info);
typedef uint32_t (*BfVulkanLitSessionOpen)(uint32_t backend, uint32_t width, uint32_t height,
    const float *vertices, uint64_t count, void **session, char *info);
/* Same as lit open, but with the six-double saved Sun packet: world-space
 * XYZ toward source, then linear RGB radiance. Borrowed only during open. */
typedef uint32_t (*BfVulkanLitSunSessionOpen)(uint32_t backend, uint32_t width, uint32_t height,
    const float *vertices, uint64_t count, const double *sun, void **session, char *info);
/* Seven doubles: world XYZ, linear RGB radiance, and range (zero = omitted).
 * Initial solid geometry; draw and close share the lit session ABI. */
typedef uint32_t (*BfVulkanLitPointSessionOpen)(uint32_t backend, uint32_t width, uint32_t height,
    const float *vertices, uint64_t count, const double *point, void **session, char *info);
typedef uint32_t (*BfVulkanSessionDraw)(void *session, const float *vertices, uint64_t count,
    uint8_t *rgb, uint64_t rgb_size, char *info);
typedef void (*BfVulkanSessionClose)(void *session);
typedef uint32_t (*BfVulkanLitSessionUpdate)(void *session, const float *vertices, uint64_t count, char *info);
/* Same point packet as open. Count 0 keeps resident geometry. A nonempty
 * replacement keeps the original vertex count and image table; it redraws
 * the cube, as does a change to the effective position or range. */
typedef uint32_t (*BfVulkanLitPointSessionUpdate)(void *session, const float *vertices, uint64_t count,
    const double *point, char *info);
/* Six directional doubles followed by seven point doubles, as at mixed
 * open. The range remains static. Count 0 keeps resident geometry; a full
 * replacement keeps its size and image table and refreshes both maps. */
typedef uint32_t (*BfVulkanLitMixedSessionUpdate)(void *session, const float *vertices, uint64_t count,
    const double *lights, char *info);

/* Same xyz as Clay, then RGB24 as an exact float, then (u/z, v/z, 1/z)
 * scaled per triangle, and a flat 1-based packed image ID (0 = RGB24).
 * Sparse, 0-based image array; texels are top-first sRGB bytes. The module
 * copies all borrowed data before submitting any commands. */
typedef struct { const uint8_t *rgb; uint32_t w, h; } BfVulkanColorImage;
/* Lit vertex = existing XYZ/RGB24 followed by corner U/V and flat image ID
 * (0 = solid). The optional Sun and sparse Color image table are borrowed. */
typedef uint32_t (*BfVulkanLitTextureSessionOpen)(uint32_t backend, uint32_t width, uint32_t height,
    const float *vertices, uint64_t count, const double *sun,
    const BfVulkanColorImage *images, uint32_t image_count, void **session, char *info);
/* The Color session copies immutable images on open, and uses the same draw
 * and close ABI as Clay. Future frames must only reference staged image IDs. */
typedef uint32_t (*BfVulkanColorSessionOpen)(uint32_t backend, uint32_t width, uint32_t height,
    const BfVulkanColorImage *images, uint32_t image_count, void **session, char *info);
typedef uint32_t (*BfVulkanColor)(uint32_t backend, uint32_t width, uint32_t height,
    const float *vertices, uint64_t count, const BfVulkanColorImage *images, uint32_t image_count,
    uint8_t *rgb, uint64_t rgb_size, char *info);

#endif
