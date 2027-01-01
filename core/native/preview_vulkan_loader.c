#define _POSIX_C_SOURCE 200809L
#include "preview_vulkan.h"

#ifdef __linux__
#include <dlfcn.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

typedef struct {
    void *module, *session;
    BfVulkanSessionDraw draw;
    BfVulkanSessionClose close;
    BfVulkanLitSessionUpdate update;
    BfVulkanLitPointSessionUpdate update_point;
    BfVulkanLitMixedSessionUpdate update_mixed;
} LoadedRasterSession;

/* The CLI runs one serial Vulkan render, without fallback. */
static int quarantined;

static void release_module(void *module, uint32_t status)
{
    if (status == BF_VK_QUARANTINED) quarantined = 1;
    if (!quarantined) dlclose(module);
}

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
    BfVulkanDraw draw = (BfVulkanDraw)dlsym(module, BF_VULKAN_RENDER);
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
    BfVulkanColor draw = (BfVulkanColor)dlsym(module, BF_VULKAN_COLOR);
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
typedef enum { OPEN_CLAY, OPEN_DEPTH, OPEN_IDS, OPEN_NORMALS } RasterSessionKind;

static uint32_t raster_open(uint32_t backend, uint32_t width, uint32_t height,
    const BfVulkanColorImage *images, uint32_t image_count, RasterSessionKind kind, uint64_t *handle, uint8_t *info)
{
    *handle = 0;
    void *module = NULL;
    uint32_t status = open_module(&module);
    if (status != BF_VK_OK) return status;
    BfVulkanSessionOpen open = NULL;
    BfVulkanColorSessionOpen open_color = NULL;
    if (images) open_color = (BfVulkanColorSessionOpen)dlsym(module, BF_VULKAN_COLOR_SESSION_OPEN);
    else open = (BfVulkanSessionOpen)dlsym(module, kind == OPEN_IDS ? BF_VULKAN_IDS_SESSION_OPEN :
        kind == OPEN_NORMALS ? BF_VULKAN_NORMALS_SESSION_OPEN :
        kind == OPEN_DEPTH ? BF_VULKAN_DEPTH_SESSION_OPEN : BF_VULKAN_SESSION_OPEN);
    BfVulkanSessionDraw draw = (BfVulkanSessionDraw)dlsym(module, BF_VULKAN_SESSION_DRAW);
    BfVulkanSessionClose close = (BfVulkanSessionClose)dlsym(module, BF_VULKAN_SESSION_CLOSE);
    if ((!open && !open_color) || !draw || !close) {
        dlclose(module);
        return images ? BF_VK_MODULE_NO_COLOR_SESSION : kind == OPEN_IDS ? BF_VK_MODULE_NO_IDS_SESSION :
            kind == OPEN_NORMALS ? BF_VK_MODULE_NO_NORMALS_SESSION :
            kind == OPEN_DEPTH ? BF_VK_MODULE_NO_DEPTH_SESSION : BF_VK_MODULE_NO_SESSION;
    }
    LoadedRasterSession *loaded = malloc(sizeof(*loaded));
    if (!loaded) {
        dlclose(module);
        snprintf((char *)info, BF_VULKAN_INFO, "unable to allocate a loaded %s session",
                 images ? "Color" : kind == OPEN_IDS ? "object IDs" : kind == OPEN_NORMALS ? "camera normals" :
                 kind == OPEN_DEPTH ? "linear depth" : "Clay");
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

uint32_t bf_vulkan_depth_open(uint32_t backend, uint32_t width, uint32_t height, uint64_t *handle,
    uint64_t handles, uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    if (handles != 1 || info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    return raster_open(backend, width, height, NULL, 0, OPEN_DEPTH, handle, info);
#else
    (void)backend; (void)width; (void)height; (void)handle; (void)handles;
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

uint32_t bf_vulkan_lit_open(uint32_t backend, uint32_t width, uint32_t height,
    const float *vertices, uint64_t count, const double *light, uint64_t light_count,
    uint64_t scene, const uint32_t *ids, uint64_t id_count, uint32_t flags,
    uint64_t *handle, uint64_t handles, uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    const uint32_t tint = flags & 1u, moving = flags & 2u;
    if (handles != 1 || info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    *handle = 0;
    const uint32_t point = light_count == 7;
    const uint32_t mixed = light_count == 13;
    if ((light_count && (!light || (light_count != 6 && !point && !mixed))) ||
        ((point || mixed) && ((flags & ~3u) || tint != (id_count ? 1u : 0u)))) {
        snprintf((char *)info, BF_VULKAN_INFO, "invalid lit Color light packet or unsupported session flags");
        return BF_VK_FAILED;
    }
    if (id_count > BF_PREVIEW_TEXTURE_LIMIT || (id_count && !ids)) {
        snprintf((char *)info, BF_VULKAN_INFO, "invalid lit Color image table");
        return BF_VK_FAILED;
    }
    BfVulkanColorImage images[BF_PREVIEW_TEXTURE_LIMIT] = {0};
    uint32_t image_count = 0;
    for (uint64_t i = 0; i < id_count; ++i) {
        const uint32_t index = ids[i];
        if (index < 1 || index > BF_PREVIEW_TEXTURE_LIMIT) {
            snprintf((char *)info, BF_VULKAN_INFO, "invalid lit Color image ID");
            return BF_VK_FAILED;
        }
        uint32_t result = collect_color_image(scene, index, images, &image_count, info);
        if (result != BF_VK_OK) return result;
    }
    void *module = NULL;
    uint32_t status = open_module(&module);
    if (status != BF_VK_OK) return status;
    BfVulkanLitSessionOpen open = (id_count || light_count) ? NULL : (BfVulkanLitSessionOpen)dlsym(module, BF_VULKAN_LIT_SESSION_OPEN);
    BfVulkanLitSunSessionOpen open_sun = (!id_count && light_count == 6) ? (BfVulkanLitSunSessionOpen)dlsym(module, BF_VULKAN_LIT_SUN_SESSION_OPEN) : NULL;
    BfVulkanLitPointSessionOpen open_point = (point && !id_count) ? (BfVulkanLitPointSessionOpen)dlsym(module, BF_VULKAN_LIT_POINT_SESSION_OPEN) : NULL;
    BfVulkanLitTextureSessionOpen open_texture = (mixed || id_count) ? (BfVulkanLitTextureSessionOpen)dlsym(module,
        mixed ? BF_VULKAN_LIT_MIXED_SESSION_OPEN :
        point ? BF_VULKAN_LIT_POINT_TEXTURE_SESSION_OPEN :
        tint ? BF_VULKAN_PROJECT_LIT_TEXTURE_SESSION_OPEN : BF_VULKAN_LIT_TEXTURE_SESSION_OPEN) : NULL;
    BfVulkanSessionDraw draw = (BfVulkanSessionDraw)dlsym(module, BF_VULKAN_LIT_SESSION_DRAW);
    BfVulkanSessionClose close = (BfVulkanSessionClose)dlsym(module, BF_VULKAN_SESSION_CLOSE);
    BfVulkanLitSessionUpdate update = (moving && !point && !mixed) ?
        (BfVulkanLitSessionUpdate)dlsym(module, BF_VULKAN_LIT_SESSION_UPDATE) : NULL;
    BfVulkanLitPointSessionUpdate update_point = (moving && point) ?
        (BfVulkanLitPointSessionUpdate)dlsym(module, BF_VULKAN_LIT_POINT_SESSION_UPDATE) : NULL;
    BfVulkanLitMixedSessionUpdate update_mixed = (moving && mixed) ?
        (BfVulkanLitMixedSessionUpdate)dlsym(module, BF_VULKAN_LIT_MIXED_SESSION_UPDATE) : NULL;
    if (mixed && (!open_texture || !draw || !close)) {
        dlclose(module);
        snprintf((char *)info, BF_VULKAN_INFO, "optional Vulkan module lacks the mixed lit Color shadow ABI; rebuild it with make vulkan");
        return BF_VK_FAILED;
    }
    if (point && (!(id_count ? open_texture != NULL : open_point != NULL) || !draw || !close)) {
        dlclose(module);
        snprintf((char *)info, BF_VULKAN_INFO, "optional Vulkan module lacks the lit Color point shadow%s ABI; rebuild it with make vulkan",
                 id_count ? " texture" : "");
        return BF_VK_FAILED;
    }
    if ((!open && !open_sun && !open_texture && !open_point) || !draw || !close) {
        dlclose(module);
        return BF_VK_MODULE_NO_LIT_SESSION;
    }
    if (moving && !update_point && !update_mixed && !update) {
        dlclose(module);
        snprintf((char *)info, BF_VULKAN_INFO, "optional Vulkan module lacks the lit Color %sshadow update ABI; rebuild it with make vulkan",
                 mixed ? "mixed " : point ? "point " : "");
        return BF_VK_FAILED;
    }
    LoadedRasterSession *loaded = malloc(sizeof(*loaded));
    if (!loaded) {
        dlclose(module);
        snprintf((char *)info, BF_VULKAN_INFO, "unable to allocate a loaded lit Color session");
        return BF_VK_FAILED;
    }
    *loaded = (LoadedRasterSession){ .module = module, .draw = draw, .close = close, .update = update,
        .update_point = update_point, .update_mixed = update_mixed };
    status = open_point ? open_point(backend, width, height, vertices, count, light, &loaded->session, (char *)info)
             : open_texture ? open_texture(backend, width, height, vertices, count, light_count ? light : NULL,
                                           image_count ? images : NULL, image_count, &loaded->session, (char *)info)
             : open_sun ? open_sun(backend, width, height, vertices, count, light, &loaded->session, (char *)info)
                      : open(backend, width, height, vertices, count, &loaded->session, (char *)info);
    if (status != BF_VK_OK) {
        free(loaded);
        release_module(module, status);
        return status;
    }
    *handle = (uint64_t)(uintptr_t)loaded;
    return BF_VK_OK;
#else
    (void)backend; (void)width; (void)height; (void)vertices; (void)count;
    (void)light; (void)light_count;
    (void)scene; (void)ids; (void)id_count; (void)flags;
    (void)handle; (void)handles; (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}

uint32_t bf_vulkan_lit_update(uint64_t handle, const float *vertices, uint64_t count,
    uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    LoadedRasterSession *loaded = (LoadedRasterSession *)(uintptr_t)handle;
    if (!loaded || !loaded->update || info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    uint32_t status = loaded->update(loaded->session, vertices, count, (char *)info);
    if (status == BF_VK_QUARANTINED) quarantined = 1;
    return status;
#else
    (void)handle; (void)vertices; (void)count; (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}

uint32_t bf_vulkan_lit_point_update(uint64_t handle, const float *vertices, uint64_t count,
    const double *point, uint64_t point_count, uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    LoadedRasterSession *loaded = (LoadedRasterSession *)(uintptr_t)handle;
    if (!loaded || !loaded->update_point || point_count != 7 || info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    uint32_t status = loaded->update_point(loaded->session, vertices, count, point, (char *)info);
    if (status == BF_VK_QUARANTINED) quarantined = 1;
    return status;
#else
    (void)handle; (void)vertices; (void)count; (void)point; (void)point_count; (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}

uint32_t bf_vulkan_lit_mixed_update(uint64_t handle, const float *vertices, uint64_t count,
    const double *lights, uint64_t light_count, uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    LoadedRasterSession *loaded = (LoadedRasterSession *)(uintptr_t)handle;
    if (!loaded || !loaded->update_mixed || light_count != 13 || info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    uint32_t status = loaded->update_mixed(loaded->session, vertices, count, lights, (char *)info);
    if (status == BF_VK_QUARANTINED) quarantined = 1;
    return status;
#else
    (void)handle; (void)vertices; (void)count; (void)lights; (void)light_count; (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}

uint32_t bf_vulkan_frame(uint64_t handle, const float *vertices, uint64_t count,
    uint8_t *rgb, uint64_t rgb_size, uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    LoadedRasterSession *loaded = (LoadedRasterSession *)(uintptr_t)handle;
    if (!loaded || info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    uint32_t status = loaded->draw(loaded->session, vertices, count, rgb, rgb_size, (char *)info);
    if (status == BF_VK_QUARANTINED) quarantined = 1;
    return status;
#else
    (void)handle; (void)vertices; (void)count; (void)rgb; (void)rgb_size;
    (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}

void bf_vulkan_close(uint64_t handle)
{
#ifdef __linux__
    LoadedRasterSession *loaded = (LoadedRasterSession *)(uintptr_t)handle;
    if (!loaded) return;
    loaded->close(loaded->session);
    if (!quarantined) dlclose(loaded->module);
    free(loaded);
#else
    (void)handle;
#endif
}

/* Called at the CLI boundary, after diagnostics, encoder abort, and file
 * cleanup. Process-exit destructors can otherwise tear down driver globals
 * while an unconfirmed submission is executing (e.g. llvmpipe's LLVM JIT). */
void bf_vulkan_exit_if_quarantined(void)
{
#ifdef __linux__
    if (quarantined) _Exit(1);
#endif
}
