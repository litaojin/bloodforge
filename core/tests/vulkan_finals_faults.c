/* Test only: inject faults after calling the real Vulkan loader. Never shipped. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <signal.h>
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
    if (fault && !strcmp(fault,"atlas-range")) props->properties.limits.maxStorageBufferRange=512*1024;
    /* Independent byte expectations for a 512x512 image: the mixed scene
     * block adds exactly two vec4s to the legacy atlas layout. */
    if (fault && !strcmp(fault,"premixed-atlas-range"))
        props->properties.limits.maxStorageBufferRange=21552+512*512*4;
    if (fault && !strcmp(fault,"mixed-atlas-range"))
        props->properties.limits.maxStorageBufferRange=21584+512*512*4;
    /* 21520 bytes of texture metadata, then 512x512 RGB words. The
     * light prefix is 80 bytes for disk or 112 for disk + directional. */
    if (fault && !strcmp(fault,"disk-atlas-range"))
        props->properties.limits.maxStorageBufferRange=21600+512*512*4;
    if (fault && !strcmp(fault,"disk-directional-atlas-range"))
        props->properties.limits.maxStorageBufferRange=21632+512*512*4;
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
    if (r==VK_SUCCESS && fault && (!strcmp(fault,"lost") || !strcmp(fault,"timeout") || !strcmp(fault,"stop"))) {
        static unsigned long completed;
        const char *at=getenv("BF_TEST_VKF_WAIT_AT");
        if (++completed==(at?strtoul(at,NULL,10):1)) {
            fprintf(stderr,"test: injected %s after real fence %lu\n",fault,completed);
            if (!strcmp(fault,"stop")) {
                if (raise(SIGSTOP)) abort();
                return r;
            }
            return !strcmp(fault,"lost")?VK_ERROR_DEVICE_LOST:VK_TIMEOUT;
        }
    }
    return r;
}
