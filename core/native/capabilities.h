#ifndef BF_CAPABILITIES_H
#define BF_CAPABILITIES_H

#include <stddef.h>
#include <stdint.h>

/* Private native probe contract, independent of how each backend is packaged.
 * Keep these values in sync with capabilities.blood. */
enum {
    BF_CAP_VERIFIED=0, BF_CAP_BACKEND_UNAVAILABLE, BF_CAP_DEVICE_UNAVAILABLE,
    BF_CAP_PROBE_FAILED, BF_CAP_TIMED_OUT, BF_CAP_WORKER_FAILED, BF_CAP_PLATFORM_UNSUPPORTED
};
enum {
    BF_CAP_EGL=0, BF_CAP_CLAY_STILL, BF_CAP_COLOR_STILL, BF_CAP_CLAY_VIDEO, BF_CAP_COMPUTE,
    BF_CAP_COLOR_VIDEO, BF_CAP_LAYOUT_VIDEO, BF_CAP_LINEAR_DEPTH, BF_CAP_OBJECT_IDS
};

/* Successful Layout workers return top-first RGB8 for the shared safe frame. */
#define BF_CAP_LAYOUT_SIDE 16u
#define BF_CAP_LAYOUT_BYTES (3u * BF_CAP_LAYOUT_SIDE * BF_CAP_LAYOUT_SIDE)

uint32_t bf_probe_vulkan_compute(uint32_t software);
uint32_t bf_capability_probe(uint32_t probe, uint32_t software, uint8_t *detail, size_t size,
    uint8_t *layout_rgb, size_t layout_size);

enum {
    BF_ENCODE_VERIFIED=0, BF_ENCODE_NOT_FOUND, BF_ENCODE_TIMED_OUT,
    BF_ENCODE_FAILED, BF_ENCODE_PROBE_FAILED, BF_ENCODE_TOO_LARGE
};
uint32_t bf_capability_encoder(void);

#endif
