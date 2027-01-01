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
    BF_CAP_COLOR_VIDEO
};

uint32_t bf_probe_vulkan_compute(uint32_t software);
uint32_t bf_capability_probe(uint32_t probe, uint32_t software, uint8_t *detail, size_t size);

enum {
    BF_ENCODE_VERIFIED=0, BF_ENCODE_NOT_FOUND, BF_ENCODE_TIMED_OUT,
    BF_ENCODE_FAILED, BF_ENCODE_PROBE_FAILED, BF_ENCODE_TOO_LARGE
};
uint32_t bf_capability_encoder(void);

#endif
