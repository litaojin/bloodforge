#define _POSIX_C_SOURCE 200809L
#include "preview_vulkan.h"

#ifdef __linux__
#include <dlfcn.h>
#include <errno.h>
#include <limits.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

typedef struct {
    void *module, *session;
    BfVulkanSessionDraw draw;
    BfVulkanSessionClose close;
} LoadedClaySession;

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
    dlclose(module);
    return status;
#else
    (void)backend; (void)width; (void)height; (void)vertices; (void)count;
    (void)rgb; (void)rgb_size; (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}

uint32_t bf_vulkan_open(uint32_t backend, uint32_t width, uint32_t height, uint64_t *handle,
    uint64_t handles, uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    if (handles != 1 || info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    *handle = 0;
    void *module = NULL;
    uint32_t status = open_module(&module);
    if (status != BF_VK_OK) return status;
    BfVulkanSessionOpen open = (BfVulkanSessionOpen)dlsym(module, BF_VULKAN_SESSION_OPEN);
    BfVulkanSessionDraw draw = (BfVulkanSessionDraw)dlsym(module, BF_VULKAN_SESSION_DRAW);
    BfVulkanSessionClose close = (BfVulkanSessionClose)dlsym(module, BF_VULKAN_SESSION_CLOSE);
    if (!open || !draw || !close) {
        dlclose(module);
        return BF_VK_MODULE_NO_SESSION;
    }
    LoadedClaySession *loaded = malloc(sizeof(*loaded));
    if (!loaded) {
        dlclose(module);
        memcpy(info, "unable to allocate a loaded Clay session", sizeof("unable to allocate a loaded Clay session"));
        return BF_VK_FAILED;
    }
    *loaded = (LoadedClaySession){ .module = module, .draw = draw, .close = close };
    status = open(backend, width, height, &loaded->session, (char *)info);
    if (status != BF_VK_OK) {
        free(loaded);
        dlclose(module);
        return status;
    }
    *handle = (uint64_t)(uintptr_t)loaded;
    return status;
#else
    (void)backend; (void)width; (void)height; (void)handle; (void)handles;
    (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}

uint32_t bf_vulkan_frame(uint64_t handle, const float *vertices, uint64_t count,
    uint8_t *rgb, uint64_t rgb_size, uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    LoadedClaySession *loaded = (LoadedClaySession *)(uintptr_t)handle;
    if (!loaded || info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
    return loaded->draw(loaded->session, vertices, count, rgb, rgb_size, (char *)info);
#else
    (void)handle; (void)vertices; (void)count; (void)rgb; (void)rgb_size;
    (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}

void bf_vulkan_close(uint64_t handle)
{
#ifdef __linux__
    LoadedClaySession *loaded = (LoadedClaySession *)(uintptr_t)handle;
    if (!loaded) return;
    loaded->close(loaded->session);
    dlclose(loaded->module);
    free(loaded);
#else
    (void)handle;
#endif
}
