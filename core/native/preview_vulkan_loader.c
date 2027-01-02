#define _POSIX_C_SOURCE 200809L
#include "preview_vulkan.h"

#ifdef __linux__
#include <dlfcn.h>
#include <errno.h>
#include <limits.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

typedef struct {
    void *module, *session;
    BfVulkanSessionDraw draw;
    BfVulkanSessionClose close;
} LoadedRasterSession;

/* The CLI runs one serial Vulkan render, without fallback. */
#ifdef BF_VULKAN_EMBEDDED
#include "vulkan_runtime.h"
#define mark_quarantined() bf_vk_quarantine()
#define is_quarantined() bf_vk_is_quarantined()
#define RESOLVE(module, type, name) (name)
static void close_module(void *module) { (void)module; }
static uint32_t open_module(void **out) { *out = NULL; return BF_VK_OK; }
#else
static int quarantined;
#define mark_quarantined() (quarantined = 1)
#define is_quarantined() quarantined
#define RESOLVE(module, type, name) ((type)dlsym(module, #name))
static void close_module(void *module) { dlclose(module); }

static uint32_t open_module(void **out)
{
    char path[PATH_MAX];
    ssize_t len = readlink("/proc/self/exe", path, sizeof(path) - 1);
    if (len <= 0 || (size_t)len >= sizeof(path) - 1) return BF_VK_MODULE_LOAD_FAILED;
    path[len] = '\0';
    char *name = strrchr(path, '/');
    if (!name || (size_t)(name + 1 - path) + sizeof(BF_VULKAN_MODULE) > sizeof(path))
        return BF_VK_MODULE_LOAD_FAILED;
    memcpy(name + 1, BF_VULKAN_MODULE, sizeof(BF_VULKAN_MODULE));
    void *module = dlopen(path, RTLD_NOW | RTLD_LOCAL);
    if (!module) {
        // dlopen can fail for a missing dependency even if the module is present.
        struct stat entry;
        if (lstat(path, &entry) < 0 && errno == ENOENT) return BF_VK_MODULE_MISSING;
        return BF_VK_MODULE_LOAD_FAILED;
    }
    *out = module;
    return BF_VK_OK;
}

#endif

/* The caller checks the one-based index; duplicate references are free. */
static uint32_t collect_color_image(uint64_t scene, uint32_t index, BfVulkanColorImage *images,
    uint32_t *image_count, uint8_t *info)
{
    BfVulkanColorImage *image = &images[index-1];
    if (image->rgb) return BF_VK_OK;
    int w, h;
    if (!bf_preview_image_view(scene, index, &image->rgb, &w, &h)) {
        snprintf((char *)info, BF_VULKAN_INFO, "missing decoded Color texture");
        return BF_VK_FAILED;
    }
    image->w = (uint32_t)w;
    image->h = (uint32_t)h;
    if (*image_count < index) *image_count = index;
    return BF_VK_OK;
}

static void release_module(void *module, uint32_t status)
{
    if (status == BF_VK_QUARANTINED) mark_quarantined();
    if (!is_quarantined()) close_module(module);
}
#endif

uint32_t bf_vulkan_clay(uint32_t backend, uint32_t width, uint32_t height,
    const float *vertices, uint64_t count, uint8_t *rgb, uint64_t rgb_size,
    uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    if (info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    void *module = NULL;
    uint32_t status = open_module(&module);
    if (status != BF_VK_OK) return status;
    BfVulkanDraw draw = RESOLVE(module, BfVulkanDraw, bf_vulkan_draw_v1);
    status = draw ? draw(backend, width, height, vertices, count, rgb, rgb_size,
                         (char *)info) : BF_VK_MODULE_BAD_ABI;
    release_module(module, status);
    return status;
#else
    (void)backend; (void)width; (void)height; (void)vertices; (void)count;
    (void)rgb; (void)rgb_size; (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}

uint32_t bf_vulkan_color(uint32_t backend, uint32_t width, uint32_t height, uint64_t scene,
    const float *vertices, uint64_t count, uint8_t *rgb, uint64_t rgb_size,
    uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    if (info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    if ((count && !vertices) || count > BF_VULKAN_COLOR_MAX_FLOATS || count % (3 * BF_VULKAN_COLOR_STRIDE)) {
        snprintf((char *)info, BF_VULKAN_INFO, "invalid Color vertex layout");
        return BF_VK_FAILED;
    }
    BfVulkanColorImage images[BF_PREVIEW_TEXTURE_LIMIT] = {0};
    uint32_t image_count = 0;
    for (uint64_t i = 7; i < count; i += BF_VULKAN_COLOR_STRIDE) {
        const float value = vertices[i];
        if (value == 0) continue;
        if (!(value >= 1 && value <= BF_PREVIEW_TEXTURE_LIMIT) || value != (uint32_t)value) {
            snprintf((char *)info, BF_VULKAN_INFO, "invalid Color image ID");
            return BF_VK_FAILED;
        }
        uint32_t status = collect_color_image(scene, (uint32_t)value, images, &image_count, info);
        if (status != BF_VK_OK) return status;
    }
    void *module = NULL;
    uint32_t status = open_module(&module);
    if (status != BF_VK_OK) return status;
    BfVulkanColor draw = RESOLVE(module, BfVulkanColor, bf_vulkan_color_v1);
    status = draw ? draw(backend, width, height, vertices, count, images, image_count,
                         rgb, rgb_size, (char *)info) : BF_VK_MODULE_NO_COLOR;
    release_module(module, status);
    return status;
#else
    (void)backend; (void)width; (void)height; (void)scene; (void)vertices; (void)count;
    (void)rgb; (void)rgb_size; (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}

#ifdef __linux__
/* A non-null image table chooses Color, including untextured Color clips.
 * This discovery adapter can be replaced by built-in entry points. */
typedef enum { OPEN_CLAY, OPEN_DEPTH, OPEN_IDS, OPEN_NORMALS, OPEN_DEPTH_KEYS } RasterSessionKind;

static uint32_t raster_open(uint32_t backend, uint32_t width, uint32_t height,
    const BfVulkanColorImage *images, uint32_t image_count, RasterSessionKind kind, uint64_t *handle, uint8_t *info)
{
    *handle = 0;
    void *module = NULL;
    uint32_t status = open_module(&module);
    if (status != BF_VK_OK) return status;
    BfVulkanSessionOpen open = NULL;
    BfVulkanColorSessionOpen open_color = NULL;
    if (images) open_color = RESOLVE(module, BfVulkanColorSessionOpen, bf_vulkan_color_session_open_v1);
    else if (kind == OPEN_IDS) open = RESOLVE(module, BfVulkanSessionOpen, bf_vulkan_ids_session_open_v1);
    else if (kind == OPEN_NORMALS) open = RESOLVE(module, BfVulkanSessionOpen, bf_vulkan_normals_session_open_v1);
    else if (kind == OPEN_DEPTH) open = RESOLVE(module, BfVulkanSessionOpen, bf_vulkan_depth_session_open_v1);
    else if (kind == OPEN_DEPTH_KEYS) open = RESOLVE(module, BfVulkanSessionOpen, bf_vulkan_depth_keys_session_open_v1);
    else open = RESOLVE(module, BfVulkanSessionOpen, bf_vulkan_session_open_v1);
    BfVulkanSessionDraw draw = RESOLVE(module, BfVulkanSessionDraw, bf_vulkan_session_draw_v1);
    BfVulkanSessionClose close = RESOLVE(module, BfVulkanSessionClose, bf_vulkan_session_close_v1);
    if ((!open && !open_color) || !draw || !close) {
        close_module(module);
        return images ? BF_VK_MODULE_NO_COLOR_SESSION : kind == OPEN_IDS ? BF_VK_MODULE_NO_IDS_SESSION :
            kind == OPEN_NORMALS ? BF_VK_MODULE_NO_NORMALS_SESSION :
            (kind == OPEN_DEPTH || kind == OPEN_DEPTH_KEYS) ? BF_VK_MODULE_NO_DEPTH_SESSION : BF_VK_MODULE_NO_SESSION;
    }
    LoadedRasterSession *loaded = malloc(sizeof(*loaded));
    if (!loaded) {
        close_module(module);
        snprintf((char *)info, BF_VULKAN_INFO, "unable to allocate a loaded %s session",
                 images ? "Color" : kind == OPEN_IDS ? "object IDs" : kind == OPEN_NORMALS ? "camera normals" :
                 (kind == OPEN_DEPTH || kind == OPEN_DEPTH_KEYS) ? "linear depth" : "Clay");
        return BF_VK_FAILED;
    }
    *loaded = (LoadedRasterSession){ .module = module, .draw = draw, .close = close };
    status = open_color ? open_color(backend, width, height, images, image_count, &loaded->session, (char *)info)
                        : open(backend, width, height, &loaded->session, (char *)info);
    if (status != BF_VK_OK) {
        free(loaded);
        release_module(module, status);
        return status;
    }
    *handle = (uint64_t)(uintptr_t)loaded;
    return status;
}
#endif

uint32_t bf_vulkan_open(uint32_t backend, uint32_t width, uint32_t height, uint64_t *handle,
    uint64_t handles, uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    if (handles != 1 || info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    return raster_open(backend, width, height, NULL, 0, OPEN_CLAY, handle, info);
#else
    (void)backend; (void)width; (void)height; (void)handle; (void)handles;
    (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}

uint32_t bf_vulkan_depth_open(uint32_t backend, uint32_t width, uint32_t height, uint32_t keys, uint64_t *handle,
    uint64_t handles, uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    if (handles != 1 || info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    return raster_open(backend, width, height, NULL, 0, keys ? OPEN_DEPTH_KEYS : OPEN_DEPTH, handle, info);
#else
    (void)backend; (void)width; (void)height; (void)keys; (void)handle; (void)handles;
    (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}

uint32_t bf_vulkan_ids_open(uint32_t backend, uint32_t width, uint32_t height, uint64_t *handle,
    uint64_t handles, uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    if (handles != 1 || info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    return raster_open(backend, width, height, NULL, 0, OPEN_IDS, handle, info);
#else
    (void)backend; (void)width; (void)height; (void)handle; (void)handles;
    (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}

uint32_t bf_vulkan_normals_open(uint32_t backend, uint32_t width, uint32_t height, uint64_t *handle,
    uint64_t handles, uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    if (handles != 1 || info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    return raster_open(backend, width, height, NULL, 0, OPEN_NORMALS, handle, info);
#else
    (void)backend; (void)width; (void)height; (void)handle; (void)handles;
    (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}

uint32_t bf_vulkan_color_open(uint32_t backend, uint32_t width, uint32_t height, uint64_t scene,
    const uint32_t *ids, uint64_t count, uint64_t *handle, uint64_t handles, uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    if (handles != 1 || info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    *handle = 0;
    if (count > BF_PREVIEW_TEXTURE_LIMIT || (count && !ids)) {
        snprintf((char *)info, BF_VULKAN_INFO, "invalid Color image table");
        return BF_VK_FAILED;
    }
    BfVulkanColorImage images[BF_PREVIEW_TEXTURE_LIMIT] = {0};
    uint32_t image_count = 0;
    for (uint64_t i = 0; i < count; ++i) {
        const uint32_t index = ids[i];
        if (index < 1 || index > BF_PREVIEW_TEXTURE_LIMIT) {
            snprintf((char *)info, BF_VULKAN_INFO, "invalid Color image ID");
            return BF_VK_FAILED;
        }
        uint32_t status = collect_color_image(scene, index, images, &image_count, info);
        if (status != BF_VK_OK) return status;
    }
    return raster_open(backend, width, height, images, image_count, OPEN_CLAY, handle, info);
#else
    (void)backend; (void)width; (void)height; (void)scene; (void)ids; (void)count;
    (void)handle; (void)handles; (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}

uint32_t bf_vulkan_frame(uint64_t handle, const float *vertices, uint64_t count,
    uint8_t *rgb, uint64_t rgb_size, uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    LoadedRasterSession *loaded = (LoadedRasterSession *)(uintptr_t)handle;
    if (!loaded || !loaded->draw || info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    uint32_t status = loaded->draw(loaded->session, vertices, count, rgb, rgb_size, (char *)info);
    if (status == BF_VK_QUARANTINED) mark_quarantined();
    return status;
#else
    (void)handle; (void)vertices; (void)count; (void)rgb; (void)rgb_size;
    (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}

uint32_t bf_vulkan_lit_open(uint32_t backend, uint32_t width, uint32_t height,
    const float *vertices, uint64_t count, uint64_t *handle, uint64_t handles, uint8_t *info, uint64_t info_size)
{
    if (!handle || handles != 1 || info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    *handle = 0;
#ifdef BF_VULKAN_EMBEDDED
    LoadedRasterSession *loaded = calloc(1, sizeof(*loaded));
    if (!loaded) {
        snprintf((char *)info, BF_VULKAN_INFO, "unable to allocate a loaded lit Color session");
        return BF_VK_FAILED;
    }
    loaded->close = bf_vulkan_session_close_v1;
    uint32_t status = bf_vulkan_embedded_lit_open(backend, width, height, vertices, count,
                                                  &loaded->session, (char *)info);
    if (status != BF_VK_OK) {
        free(loaded);
        release_module(NULL, status);
        return status;
    }
    *handle = (uint64_t)(uintptr_t)loaded;
    return BF_VK_OK;
#else
    (void)backend; (void)width; (void)height; (void)vertices; (void)count; (void)info;
    return BF_VK_LIT_NOT_EMBEDDED;
#endif
}

uint32_t bf_vulkan_lit_frame(uint64_t handle, const float *camera, uint64_t count,
    uint8_t *rgb, uint64_t rgb_size, uint8_t *info, uint64_t info_size)
{
#ifdef BF_VULKAN_EMBEDDED
    LoadedRasterSession *loaded = (LoadedRasterSession *)(uintptr_t)handle;
    if (!loaded || loaded->draw || info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    uint32_t status = bf_vulkan_embedded_lit_draw(loaded->session, camera, count, rgb, rgb_size, (char *)info);
    if (status == BF_VK_QUARANTINED) mark_quarantined();
    return status;
#else
    (void)handle; (void)camera; (void)count; (void)rgb; (void)rgb_size; (void)info; (void)info_size;
    return BF_VK_LIT_NOT_EMBEDDED;
#endif
}

void bf_vulkan_close(uint64_t handle)
{
#ifdef __linux__
    LoadedRasterSession *loaded = (LoadedRasterSession *)(uintptr_t)handle;
    if (!loaded) return;
    loaded->close(loaded->session);
    if (!is_quarantined()) close_module(loaded->module);
    free(loaded);
#else
    (void)handle;
#endif
}

/* Arm before making the staging directory and disarm after removing it.
 * A signal may land on a driver thread. The handler only changes a lock-free
 * flag; the render thread remains the sole owner of Vulkan, files and FFmpeg. */
#ifdef BF_VULKAN_EMBEDDED
enum { LIT_IDLE, LIT_ACTIVE, LIT_COMMIT };
_Static_assert(ATOMIC_INT_LOCK_FREE == 2, "lit cancellation requires lock-free atomics");
static _Atomic unsigned lit_state;
static const int lit_signals[] = { SIGINT, SIGTERM };
static struct sigaction lit_previous[2];

static void lit_cancel(int signum)
{
    unsigned active = LIT_ACTIVE;
    atomic_compare_exchange_strong(&lit_state, &active, 128u+(unsigned)signum);
}
#endif

uint32_t bf_vulkan_lit_cancel_begin(void)
{
#ifdef BF_VULKAN_EMBEDDED
    struct sigaction action = { .sa_handler = lit_cancel, .sa_flags = SA_RESTART };
    sigemptyset(&action.sa_mask);
    atomic_store(&lit_state, LIT_ACTIVE);
    for (unsigned i = 0; i < 2; ++i) {
        if (sigaction(lit_signals[i], NULL, &lit_previous[i]) ||
            (lit_previous[i].sa_handler != SIG_IGN && sigaction(lit_signals[i], &action, NULL))) {
            while (i) {
                --i;
                sigaction(lit_signals[i], &lit_previous[i], NULL);
            }
            unsigned result = atomic_exchange(&lit_state, LIT_IDLE);
            if (result >= 128) _Exit((int)result); /* Nothing has been staged. */
            return 0;
        }
    }
#endif
    return 1;
}

uint32_t bf_vulkan_lit_cancelled(void)
{
#ifdef BF_VULKAN_EMBEDDED
    return atomic_load(&lit_state) >= 128;
#else
    return 0;
#endif
}

uint32_t bf_vulkan_lit_commit(void)
{
#ifdef BF_VULKAN_EMBEDDED
    /* Order cancellation vs. entering atomic publication. Never retract a
     * linked output, even if another signal arrives. */
    unsigned active = LIT_ACTIVE;
    return atomic_compare_exchange_strong(&lit_state, &active, LIT_COMMIT);
#else
    return 1;
#endif
}

void bf_vulkan_lit_cancel_end(void)
{
#ifdef BF_VULKAN_EMBEDDED
    unsigned result = atomic_exchange(&lit_state, LIT_IDLE);
    if (result >= 128) {
        fprintf(stderr, "bloodforge stage: Vulkan lit Color cancelled by signal %u\n", result-128);
        fflush(stderr);
        /* Also safe with a quarantined submission. No driver destructors. */
        _Exit((int)result);
    }
    for (unsigned i = 0; i < 2; ++i) sigaction(lit_signals[i], &lit_previous[i], NULL);
#endif
}

/* Called at the CLI boundary, after diagnostics, encoder abort, and file
 * cleanup. Process-exit destructors can otherwise tear down driver globals
 * while an unconfirmed submission is executing (e.g. llvmpipe's LLVM JIT). */
void bf_vulkan_exit_if_quarantined(void)
{
#ifdef __linux__
    if (is_quarantined()) {
        fflush(stderr);
        _Exit(1);
    }
#endif
}
