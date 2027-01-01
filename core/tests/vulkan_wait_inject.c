/* Linux LD_PRELOAD test: forward real draws to the chosen Vulkan ICD.
 * Fault completion observations for the second submission (or the first
 * for stills). Pending modes also hold the real fence unsignaled. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <link.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vulkan/vulkan.h>

static unsigned submits, draws, waits;
static unsigned directional_passes, cube_passes, camera_passes;
static VkQueue pending;
static VkFence submission_fence;
static VkDevice device;
static VkEvent blocker;
static void *loader;
static VkImage cube;
static VkImageView cube_faces[3];
static unsigned created_faces, destroyed_faces;

static void *real(const char *name)
{
    if (!loader) loader = dlopen("libvulkan.so.1", RTLD_NOW | RTLD_LOCAL);
    if (!loader) abort();
    void *p = dlsym(loader, name);
    if (!p) abort();
    return p;
}

static int blocks_submission(const char *mode)
{
    return mode && (!strcmp(mode, "pending") || !strcmp(mode, "pending-timeout"));
}

static unsigned target_submission(void)
{
    const char *value = getenv("BF_TEST_VULKAN_WAIT_SUBMIT");
    return value ? (unsigned)strtoul(value, NULL, 10) : getenv("BF_TEST_VULKAN_WAIT_FIRST") ? 1u : 2u;
}

static VkResult complete(VkResult r)
{
    if (r == VK_SUCCESS || r == VK_ERROR_DEVICE_LOST) pending = VK_NULL_HANDLE;
    return r;
}

static void drain(void)
{
    /* Never forward invalid teardown to the real driver, even on a RED run. */
    if (pending && blocker && ((PFN_vkSetEvent)real("vkSetEvent"))(device, blocker) != VK_SUCCESS)
        abort();
    if (pending && complete(((PFN_vkQueueWaitIdle)real("vkQueueWaitIdle"))(pending)) != VK_SUCCESS)
        abort();
}

VKAPI_ATTR VkResult VKAPI_CALL vkCreateDevice(VkPhysicalDevice p, const VkDeviceCreateInfo *info,
    const VkAllocationCallbacks *a, VkDevice *d)
{
    VkResult r = ((PFN_vkCreateDevice)real("vkCreateDevice"))(p, info, a, d);
    if (r == VK_SUCCESS) device = *d;
    return r;
}

VKAPI_ATTR VkResult VKAPI_CALL vkBeginCommandBuffer(VkCommandBuffer cmd, const VkCommandBufferBeginInfo *info)
{
    VkResult r = ((PFN_vkBeginCommandBuffer)real("vkBeginCommandBuffer"))(cmd, info);
    const char *mode = getenv("BF_TEST_VULKAN_WAIT_MODE");
    const unsigned target = target_submission();
    if (r != VK_SUCCESS || submits + 1 != target || !blocks_submission(mode)) return r;
    // Hold the actual render command buffer before any draw or readback. Do
    // not signal the event unless a broken renderer tries to destroy it.
    VkEventCreateInfo event_info = {.sType = VK_STRUCTURE_TYPE_EVENT_CREATE_INFO};
    if (blocker || ((PFN_vkCreateEvent)real("vkCreateEvent"))(device, &event_info, NULL, &blocker) != VK_SUCCESS)
        abort();
    ((PFN_vkCmdWaitEvents)real("vkCmdWaitEvents"))(cmd, 1, &blocker, VK_PIPELINE_STAGE_HOST_BIT,
        VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, 0, NULL, 0, NULL, 0, NULL);
    return r;
}

VKAPI_ATTR void VKAPI_CALL vkUpdateDescriptorSets(VkDevice d, uint32_t writes,
    const VkWriteDescriptorSet *write, uint32_t copies, const VkCopyDescriptorSet *copy)
{
    fprintf(stderr, "wait inject: descriptor sets updated\n");
    ((PFN_vkUpdateDescriptorSets)real("vkUpdateDescriptorSets"))(d, writes, write, copies, copy);
}

VKAPI_ATTR void VKAPI_CALL vkCmdDraw(VkCommandBuffer cmd, uint32_t vertices,
    uint32_t instances, uint32_t first, uint32_t instance)
{
    if (vertices && instances) ++draws;
    ((PFN_vkCmdDraw)real("vkCmdDraw"))(cmd, vertices, instances, first, instance);
}

VKAPI_ATTR void VKAPI_CALL vkCmdBeginRenderPass(VkCommandBuffer cmd, const VkRenderPassBeginInfo *info,
    VkSubpassContents contents)
{
    if (getenv("BF_TEST_VULKAN_TRACE_LIT_MAPS")) {
        if (info->clearValueCount == 1 && info->renderArea.extent.width == 2048) ++directional_passes;
        if (info->clearValueCount == 1 && info->renderArea.extent.width == 512) ++cube_passes;
        if (info->clearValueCount == 2) ++camera_passes;
    }
    ((PFN_vkCmdBeginRenderPass)real("vkCmdBeginRenderPass"))(cmd, info, contents);
}

VKAPI_ATTR void VKAPI_CALL vkCmdBindDescriptorSets(VkCommandBuffer cmd, VkPipelineBindPoint point,
    VkPipelineLayout layout, uint32_t first, uint32_t n, const VkDescriptorSet *sets,
    uint32_t offsets, const uint32_t *values)
{
    fprintf(stderr, "wait inject: descriptor sets bound\n");
    ((PFN_vkCmdBindDescriptorSets)real("vkCmdBindDescriptorSets"))(cmd, point, layout, first, n, sets, offsets, values);
}

VKAPI_ATTR void VKAPI_CALL vkCmdPushConstants(VkCommandBuffer cmd, VkPipelineLayout layout,
    VkShaderStageFlags stages, uint32_t offset, uint32_t size, const void *values)
{
    if (camera_passes && offset == 64 && size == 64 && getenv("BF_TEST_VULKAN_TRACE_SUN_MATRIX")) {
        const unsigned char *matrix = values;
        fprintf(stderr, "wait inject: camera sun matrix ");
        for (uint32_t i = 0; i < size; ++i) fprintf(stderr, "%02x", (unsigned)matrix[i]);
        fputc('\n', stderr);
    }
    ((PFN_vkCmdPushConstants)real("vkCmdPushConstants"))(cmd, layout, stages, offset, size, values);
}

VKAPI_ATTR VkResult VKAPI_CALL vkQueueSubmit(VkQueue q, uint32_t n, const VkSubmitInfo *info, VkFence f)
{
    const char *mode = getenv("BF_TEST_VULKAN_WAIT_MODE");
    if (submits + 1 == target_submission() && mode && !strcmp(mode, "submit-error")) {
        fprintf(stderr, "wait inject: reject submit %u (%u nonempty draws)\n", ++submits, draws);
        draws = 0;
        return VK_ERROR_OUT_OF_HOST_MEMORY;
    }
    VkResult r = ((PFN_vkQueueSubmit)real("vkQueueSubmit"))(q, n, info, f);
    if (r == VK_SUCCESS) {
        pending = q;
        submission_fence = f;
        fprintf(stderr, "wait inject: submit %u (%u nonempty draws)\n", ++submits, draws);
        if (getenv("BF_TEST_VULKAN_TRACE_LIT_MAPS"))
            fprintf(stderr, "wait inject: maps %u directional %u cube %u camera %u\n",
                submits, directional_passes, cube_passes, camera_passes);
        draws = 0;
        directional_passes = cube_passes = camera_passes = 0;
    }
    return r;
}

static int faulting_submission(void)
{
    return pending && submits == target_submission();
}

static int inject(VkResult *out)
{
    if (!faulting_submission()) return 0;
    const char *mode = getenv("BF_TEST_VULKAN_WAIT_MODE");
    if (!mode) abort();
    ++waits;
    if (!strcmp(mode, "lost")) {
        drain(); /* Model the result, not an actual llvmpipe device loss. */
        *out = VK_ERROR_DEVICE_LOST;
    } else if (waits == 1) {
        *out = VK_ERROR_OUT_OF_HOST_MEMORY;
    } else if (!strcmp(mode, "unknown") || !strcmp(mode, "pending")) {
        *out = VK_ERROR_OUT_OF_DEVICE_MEMORY;
    } else if (!strcmp(mode, "timeout")) {
        *out = VK_TIMEOUT;
    } else if (!strcmp(mode, "recover") || !strcmp(mode, "pending-timeout")) {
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
    if (n != 1 || !f || f[0] != submission_fence || all != VK_TRUE || !pending) abort();
    PFN_vkWaitForFences wait = (PFN_vkWaitForFences)real("vkWaitForFences");
    int fault = faulting_submission();
    if (fault) {
        const char *mode = getenv("BF_TEST_VULKAN_WAIT_MODE");
        if (!mode) abort();
        if (waits != 0) {
            fprintf(stderr, "wait inject: recovery fence timeout %llu ns\n", (unsigned long long)timeout);
        } else if (getenv("BF_TEST_VULKAN_WAIT_SUBMIT")) {
            fprintf(stderr, "wait inject: initial fence timeout %llu ns\n", (unsigned long long)timeout);
        }
        if (blocks_submission(mode)) {
            if (!blocker || ((PFN_vkGetFenceStatus)real("vkGetFenceStatus"))(d, f[0]) != VK_NOT_READY) abort();
            fprintf(stderr, "wait inject: real fence not ready before wait %u\n", waits + 1);
        } else if (waits == 0 && !strcmp(mode, "recover")) {
            /* Complete the real draw before hiding the first wait's result.
             * Keep pending until the caller observes the same-fence retry.
             * Cold shader compilation must not race its 100 ms deadline. */
            if (wait(d, n, f, all, timeout) != VK_SUCCESS) abort();
        }
    }
    VkResult r;
    if (inject(&r)) return r;
    r = wait(d, n, f, all, timeout);
    if (fault) fprintf(stderr, "wait inject: real recovery wait %u => %d\n", waits, (int)r);
    return complete(r);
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

VKAPI_ATTR VkResult VKAPI_CALL vkCreateImage(VkDevice d, const VkImageCreateInfo *info,
    const VkAllocationCallbacks *a, VkImage *image)
{
    VkResult r = ((PFN_vkCreateImage)real("vkCreateImage"))(d, info, a, image);
    if (r == VK_SUCCESS && (info->flags & VK_IMAGE_CREATE_CUBE_COMPATIBLE_BIT) &&
        getenv("BF_TEST_VULKAN_REJECT_CUBE_FACE")) cube = *image;
    return r;
}

VKAPI_ATTR VkResult VKAPI_CALL vkCreateImageView(VkDevice d, const VkImageViewCreateInfo *info,
    const VkAllocationCallbacks *a, VkImageView *view)
{
    const int face = cube && info->image == cube && info->viewType == VK_IMAGE_VIEW_TYPE_2D;
    if (face && info->subresourceRange.baseArrayLayer == 3) {
        fprintf(stderr, "wait inject: reject cube face 3 after %u real faces\n", created_faces);
        return VK_ERROR_OUT_OF_DEVICE_MEMORY;
    }
    VkResult r = ((PFN_vkCreateImageView)real("vkCreateImageView"))(d, info, a, view);
    if (face && r == VK_SUCCESS && created_faces < 3) cube_faces[created_faces++] = *view;
    return r;
}

VKAPI_ATTR void VKAPI_CALL vkDestroyImageView(VkDevice d, VkImageView view, const VkAllocationCallbacks *a)
{
    check_teardown("vkDestroyImageView");
    for (unsigned i = 0; view && i < created_faces; ++i) {
        if (cube_faces[i] == view) {
            cube_faces[i] = VK_NULL_HANDLE;
            ++destroyed_faces;
        }
    }
    ((PFN_vkDestroyImageView)real("vkDestroyImageView"))(d, view, a);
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
WATCH_DESTROY(vkDestroyDescriptorPool, VkDescriptorPool)
WATCH_DESTROY(vkDestroyDescriptorSetLayout, VkDescriptorSetLayout)
WATCH_DESTROY(vkDestroyFramebuffer, VkFramebuffer)
WATCH_DESTROY(vkDestroyRenderPass, VkRenderPass)
WATCH_DESTROY(vkDestroySampler, VkSampler)
WATCH_DESTROY(vkDestroyImage, VkImage)
WATCH_DESTROY(vkFreeMemory, VkDeviceMemory)

VKAPI_ATTR void VKAPI_CALL vkDestroyDevice(VkDevice d, const VkAllocationCallbacks *a)
{
    check_teardown("vkDestroyDevice");
    if (blocker) ((PFN_vkDestroyEvent)real("vkDestroyEvent"))(d, blocker, NULL);
    if (cube) fprintf(stderr, "wait inject: release %u real cube face views\n", destroyed_faces);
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

static void report_pending(void)
{
    if (!pending) return;
    int resident = 0;
    dl_iterate_phdr(find_module, &resident);
    fprintf(stderr, "wait inject: pending at process exit, module resident=%d\n", resident);
}

void _Exit(int status)
{
    report_pending();
    fprintf(stderr, "wait inject: immediate exit status=%d\n", status);
    void (*exit_real)(int) = dlsym(RTLD_NEXT, "_Exit");
    if (exit_real) exit_real(status);
    abort();
}

__attribute__((destructor)) static void at_exit(void)
{
    // An older module/CLI might exit normally despite pending commands.
    report_pending();
    drain();
}
