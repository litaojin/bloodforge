#define _POSIX_C_SOURCE 200809L
#include "preview_vulkan.h"

#ifdef __linux__
#include <dlfcn.h>
#include <errno.h>
#include <limits.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

uint32_t bf_vulkan_clay(uint32_t backend, uint32_t width, uint32_t height,
    const float *vertices, uint64_t count, uint8_t *rgb, uint64_t rgb_size,
    uint8_t *info, uint64_t info_size)
{
#ifdef __linux__
    if (info_size < BF_VULKAN_INFO) return BF_VK_FAILED;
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
    BfVulkanDraw draw = (BfVulkanDraw)dlsym(module, BF_VULKAN_RENDER);
    uint32_t status = draw ? draw(backend, width, height, vertices, count, rgb, rgb_size,
                                  (char *)info) : BF_VK_MODULE_BAD_ABI;
    dlclose(module);
    return status;
#else
    (void)backend; (void)width; (void)height; (void)vertices; (void)count;
    (void)rgb; (void)rgb_size; (void)info; (void)info_size;
    return BF_VK_MODULE_MISSING;
#endif
}
