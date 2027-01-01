#ifndef BF_PREVIEW_EGL_H
#define BF_PREVIEW_EGL_H

#include <stdint.h>

typedef enum {
    BF_EGL_OPEN_OK, BF_EGL_OPEN_RUNTIME_UNAVAILABLE, BF_EGL_OPEN_DEVICE_UNAVAILABLE, BF_EGL_OPEN_FAILED
} BfEglOpenStatus;

uint64_t bf_egl_open(uint32_t backend, uint32_t w, uint32_t h);
uint64_t bf_egl_open_with_status(uint32_t backend, uint32_t w, uint32_t h, BfEglOpenStatus *status);

#endif