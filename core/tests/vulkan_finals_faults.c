/* Test only: inject faults after calling the real Vulkan loader. Never shipped. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vulkan/vulkan.h>

static void *real_vulkan(const char *symbol) {
    void *loader=dlopen("libvulkan.so.1",RTLD_NOLOAD|RTLD_NOW);
    if (!loader) abort();
    void *fn=dlsym(loader,symbol);
    if (!fn) abort();
    dlclose(loader);
    return fn;
}

VKAPI_ATTR void VKAPI_CALL vkGetPhysicalDeviceProperties2(VkPhysicalDevice device,VkPhysicalDeviceProperties2 *props) {
    PFN_vkGetPhysicalDeviceProperties2 real=(PFN_vkGetPhysicalDeviceProperties2)real_vulkan("vkGetPhysicalDeviceProperties2");
    real(device,props);
    const char *fault=getenv("BF_TEST_VKF_FAULT");
    if (fault && !strcmp(fault,"limit")) props->properties.limits.maxStorageBufferRange=1024;
    if (fault && !strcmp(fault,"allocation")) {
        for (VkBaseOutStructure *p=props->pNext;p;p=p->pNext) {
            if (p->sType==VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_MAINTENANCE_3_PROPERTIES)
                ((VkPhysicalDeviceMaintenance3Properties *)p)->maxMemoryAllocationSize=1024;
        }
    }
}

VKAPI_ATTR VkResult VKAPI_CALL vkWaitForFences(VkDevice device,uint32_t count,const VkFence *fences,
                                             VkBool32 all,uint64_t timeout) {
    PFN_vkWaitForFences real=(PFN_vkWaitForFences)real_vulkan("vkWaitForFences");
    VkResult r=real(device,count,fences,all,timeout);
    const char *fault=getenv("BF_TEST_VKF_FAULT");
    if (r==VK_SUCCESS && fault) {
        if (!strcmp(fault,"lost")) return VK_ERROR_DEVICE_LOST;
        if (!strcmp(fault,"timeout")) return VK_TIMEOUT;
    }
    return r;
}
