/* Test only: inject faults after calling the real Vulkan loader. Never shipped. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vulkan/vulkan.h>

#ifdef BF_TEST_EMBEDDED
/* The embedded renderer opens this proxy by SONAME and resolves its proc
 * tables explicitly, so LD_PRELOAD interposition alone cannot reach it. */
static PFN_vkGetInstanceProcAddr real_gipa;
static PFN_vkGetDeviceProcAddr real_gdpa;
static PFN_vkGetPhysicalDeviceProperties2 real_properties2;
static PFN_vkWaitForFences real_wait;
#else
static void *real_vulkan(const char *symbol) {
    void *loader=dlopen("libvulkan.so.1",RTLD_NOLOAD|RTLD_NOW);
    if (!loader) abort();
    void *fn=dlsym(loader,symbol);
    if (!fn) abort();
    dlclose(loader);
    return fn;
}
#endif

static VKAPI_ATTR void VKAPI_CALL faults_properties2(VkPhysicalDevice device,VkPhysicalDeviceProperties2 *props) {
#ifdef BF_TEST_EMBEDDED
    PFN_vkGetPhysicalDeviceProperties2 real=real_properties2;
#else
    PFN_vkGetPhysicalDeviceProperties2 real=(PFN_vkGetPhysicalDeviceProperties2)real_vulkan("vkGetPhysicalDeviceProperties2");
#endif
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

static VKAPI_ATTR VkResult VKAPI_CALL faults_wait(VkDevice device,uint32_t count,const VkFence *fences,
                                             VkBool32 all,uint64_t timeout) {
#ifdef BF_TEST_EMBEDDED
    PFN_vkWaitForFences real=real_wait;
#else
    PFN_vkWaitForFences real=(PFN_vkWaitForFences)real_vulkan("vkWaitForFences");
#endif
    VkResult r=real(device,count,fences,all,timeout);
    const char *fault=getenv("BF_TEST_VKF_FAULT");
    if (r==VK_SUCCESS && fault && (!strcmp(fault,"lost") || !strcmp(fault,"timeout"))) {
        static unsigned long completed;
        const char *at=getenv("BF_TEST_VKF_WAIT_AT");
        if (++completed==(at?strtoul(at,NULL,10):1)) {
            fprintf(stderr,"test: injected %s after real fence %lu\n",fault,completed);
            return !strcmp(fault,"lost")?VK_ERROR_DEVICE_LOST:VK_TIMEOUT;
        }
    }
    return r;
}

#ifdef BF_TEST_EMBEDDED
static VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL faults_gdpa(VkDevice device,const char *name) {
    PFN_vkVoidFunction proc=real_gdpa(device,name);
    if (proc && !strcmp(name,"vkWaitForFences")) {
        real_wait=(PFN_vkWaitForFences)proc;
        return (PFN_vkVoidFunction)faults_wait;
    }
    return proc;
}

VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL vkGetInstanceProcAddr(VkInstance instance,const char *name) {
    if (!real_gipa) {
        const char *path=getenv("BF_TEST_REAL_VULKAN_LOADER");
        if (!path || path[0]!='/') abort();
        void *loader=dlopen(path,RTLD_NOW|RTLD_LOCAL);
        if (!loader) abort();
        real_gipa=(PFN_vkGetInstanceProcAddr)dlsym(loader,"vkGetInstanceProcAddr");
        if (!real_gipa || real_gipa==vkGetInstanceProcAddr) abort();
    }
    PFN_vkVoidFunction proc=real_gipa(instance,name);
    if (proc && !strcmp(name,"vkGetDeviceProcAddr")) {
        real_gdpa=(PFN_vkGetDeviceProcAddr)proc;
        return (PFN_vkVoidFunction)faults_gdpa;
    }
    if (proc && !strcmp(name,"vkGetPhysicalDeviceProperties2")) {
        real_properties2=(PFN_vkGetPhysicalDeviceProperties2)proc;
        return (PFN_vkVoidFunction)faults_properties2;
    }
    return proc;
}
#else
VKAPI_ATTR void VKAPI_CALL vkGetPhysicalDeviceProperties2(VkPhysicalDevice device,VkPhysicalDeviceProperties2 *props) {
    faults_properties2(device,props);
}

VKAPI_ATTR VkResult VKAPI_CALL vkWaitForFences(VkDevice device,uint32_t count,const VkFence *fences,
                                             VkBool32 all,uint64_t timeout) {
    return faults_wait(device,count,fences,all,timeout);
}
#endif
