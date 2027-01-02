#include "vulkan_runtime.h"
#include <dlfcn.h>
#include <stdio.h>

/* No calls on CPU paths, and no unloading after any Vulkan dispatch. In
 * particular retaining a reference keeps loader/ICD code mapped on quarantine.
 * The CLI owns one serial Vulkan render, without fallback. */
static void *loader;
static int quarantined;

void *bf_vk_loader(char *info, size_t size)
{
    if (quarantined) {
        snprintf(info, size, "Vulkan submission quarantined until process exit");
        return NULL;
    }
    if (!loader) loader = dlopen("libvulkan.so.1", RTLD_NOW | RTLD_LOCAL);
    if (!loader) {
        snprintf(info, size, "system Vulkan loader libvulkan.so.1 unavailable: %s", dlerror());
        return NULL;
    }
    void *gipa = dlsym(loader, "vkGetInstanceProcAddr");
    if (!gipa) snprintf(info, size, "system Vulkan loader lacks vkGetInstanceProcAddr");
    return gipa;
}

void bf_vk_quarantine(void) { quarantined = 1; }
int bf_vk_is_quarantined(void) { return quarantined; }
