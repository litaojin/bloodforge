#ifndef BF_PREVIEW_VULKAN_H
#define BF_PREVIEW_VULKAN_H

#include <stdint.h>

/* Optional same-directory module, versioned independently of the core CLI.
 * Triangle-list vertices: NDC x/y (top is -1), reverse depth [0,1], linear
 * UNORM gray code [0,1]. Output is tightly packed, top-first RGB8.
 * info is NUL-terminated printable device identity on success, operation on error. */
#define BF_VULKAN_MODULE "bloodforge-vulkan-v1.so"
#define BF_VULKAN_RENDER "bf_vulkan_draw_v1"
#define BF_VULKAN_INFO 320
#define BF_VULKAN_MAX_FLOATS (1000000u * 3u * 4u)
enum { BF_VK_OK = 0, BF_VK_MODULE_MISSING, BF_VK_NO_DEVICE, BF_VK_FAILED,
       BF_VK_MODULE_LOAD_FAILED, BF_VK_MODULE_BAD_ABI };
typedef uint32_t (*BfVulkanDraw)(uint32_t backend, uint32_t width, uint32_t height,
    const float *vertices, uint64_t count, uint8_t *rgb, uint64_t rgb_size, char *info);

#endif
