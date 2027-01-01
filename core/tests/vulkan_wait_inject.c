/* Linux LD_PRELOAD test: forward real Clay draws to the chosen Vulkan ICD.
 * Only completion observations for the second successful submission are faulted. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <link.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vulkan/vulkan.h>

static unsigned submits, draws, waits;
static VkQueue pending;
static VkFence submission_fence;
static void *loader;

static void *real(const char *name)
{
    if (!loader) loader = dlopen("libvulkan.so.1", RTLD_NOW | RTLD_LOCAL);
    if (!loader) abort();
    void *p = dlsym(loader, name);
    if (!p) abort();
    return p;
}

static VkResult complete(VkResult r)
{
    if (r == VK_SUCCESS || r == VK_ERROR_DEVICE_LOST) pending = VK_NULL_HANDLE;
    return r;
}

static void drain(void)
{
    /* Never forward invalid teardown to the real driver, even on a RED run. */
    if (pending && complete(((PFN_vkQueueWaitIdle)real("vkQueueWaitIdle"))(pending)) != VK_SUCCESS)
        abort();
}

VKAPI_ATTR void VKAPI_CALL vkCmdDraw(VkCommandBuffer cmd, uint32_t vertices,
    uint32_t instances, uint32_t first, uint32_t instance)
{
    if (vertices && instances) ++draws;
    ((PFN_vkCmdDraw)real("vkCmdDraw"))(cmd, vertices, instances, first, instance);
}

VKAPI_ATTR VkResult VKAPI_CALL vkQueueSubmit(VkQueue q, uint32_t n, const VkSubmitInfo *info, VkFence f)
{
    VkResult r = ((PFN_vkQueueSubmit)real("vkQueueSubmit"))(q, n, info, f);
    if (r == VK_SUCCESS) {
        pending = q;
        submission_fence = f;
        fprintf(stderr, "wait inject: submit %u (%u nonempty draws)\n", ++submits, draws);
        draws = 0;
    }
    return r;
}

static int inject(VkResult *out)
{
    if (submits != 2 || !pending) return 0;
    const char *mode = getenv("BF_TEST_VULKAN_WAIT_MODE");
    if (!mode) abort();
    ++waits;
    if (!strcmp(mode, "lost")) {
        drain(); /* Model the result, not an actual llvmpipe device loss. */
        *out = VK_ERROR_DEVICE_LOST;
    } else if (waits == 1) {
        *out = VK_ERROR_OUT_OF_HOST_MEMORY;
    } else if (!strcmp(mode, "unknown")) {
        *out = VK_ERROR_OUT_OF_DEVICE_MEMORY;
    } else if (!strcmp(mode, "recover")) {
        return 0;
    } else {
        abort();
    }
    fprintf(stderr, "wait inject: wait %u => %d\n", waits, (int)*out);
    return 1;
}

VKAPI_ATTR VkResult VKAPI_CALL vkWaitForFences(VkDevice d, uint32_t n, const VkFence *f,
    VkBool32 all, uint64_t timeout)
{
    if (n != 1 || f[0] != submission_fence || !pending) abort();
    if (submits == 2 && pending && waits != 0)
        fprintf(stderr, "wait inject: recovery fence timeout %llu ns\n", (unsigned long long)timeout);
    VkResult r;
    if (inject(&r)) return r;
    return complete(((PFN_vkWaitForFences)real("vkWaitForFences"))(d, n, f, all, timeout));
}

VKAPI_ATTR VkResult VKAPI_CALL vkQueueWaitIdle(VkQueue q)
{
    VkResult r;
    if (inject(&r)) return r;
    return complete(((PFN_vkQueueWaitIdle)real("vkQueueWaitIdle"))(q));
}

VKAPI_ATTR VkResult VKAPI_CALL vkDeviceWaitIdle(VkDevice d)
{
    VkResult r;
    if (inject(&r)) return r;
    return complete(((PFN_vkDeviceWaitIdle)real("vkDeviceWaitIdle"))(d));
}

static void check_teardown(const char *op)
{
    if (pending) {
        fprintf(stderr, "wait inject: EARLY %s\n", op);
        drain();
    }
}

#define WATCH_DESTROY(name, Type) \
    VKAPI_ATTR void VKAPI_CALL name(VkDevice d, Type handle, const VkAllocationCallbacks *a) \
    { \
        check_teardown(#name); \
        ((PFN_##name)real(#name))(d, handle, a); \
    }
WATCH_DESTROY(vkDestroyCommandPool, VkCommandPool)
WATCH_DESTROY(vkDestroyBuffer, VkBuffer)
WATCH_DESTROY(vkDestroyFence, VkFence)
WATCH_DESTROY(vkDestroyPipeline, VkPipeline)
WATCH_DESTROY(vkDestroyPipelineLayout, VkPipelineLayout)
WATCH_DESTROY(vkDestroyFramebuffer, VkFramebuffer)
WATCH_DESTROY(vkDestroyRenderPass, VkRenderPass)
WATCH_DESTROY(vkDestroyImageView, VkImageView)
WATCH_DESTROY(vkDestroyImage, VkImage)
WATCH_DESTROY(vkFreeMemory, VkDeviceMemory)

VKAPI_ATTR void VKAPI_CALL vkDestroyDevice(VkDevice d, const VkAllocationCallbacks *a)
{
    check_teardown("vkDestroyDevice");
    fprintf(stderr, "wait inject: destroy device after %u wait attempts\n", waits);
    ((PFN_vkDestroyDevice)real("vkDestroyDevice"))(d, a);
}

static int find_module(struct dl_phdr_info *info, size_t size, void *found)
{
    (void)size;
    if (!strstr(info->dlpi_name, "/bloodforge-vulkan-v1.so")) return 0;
    *(int *)found = 1;
    return 1;
}

__attribute__((destructor)) static void at_exit(void)
{
    if (!pending) return;
    int resident = 0;
    dl_iterate_phdr(find_module, &resident);
    fprintf(stderr, "wait inject: pending at process exit, module resident=%d\n", resident);
    drain();
}
