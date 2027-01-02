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
static VkQueue pending;
static VkFence submission_fence;
#ifndef BF_TEST_EMBEDDED
static VkDevice device;
static VkEvent blocker;
#endif
static void *loader;
#ifdef BF_TEST_EMBEDDED
static VkDevice submission_device;
static VkEvent gate;
static VkCommandBuffer gated_command;
static void *shim_handle;
static unsigned dispatches;
#endif

static void *real(const char *name)
{
#ifdef BF_TEST_EMBEDDED
    const char *path = getenv("BF_TEST_REAL_VULKAN_LOADER");
    if (!path || path[0] != '/') abort();
    if (!loader) loader = dlopen(path, RTLD_NOW | RTLD_LOCAL);
#else
    if (!loader) loader = dlopen("libvulkan.so.1", RTLD_NOW | RTLD_LOCAL);
#endif
    if (!loader) abort();
    void *p = dlsym(loader, name);
    if (!p) abort();
    return p;
}

#ifndef BF_TEST_EMBEDDED
static int blocks_submission(const char *mode)
{
    return mode && (!strcmp(mode, "pending") || !strcmp(mode, "pending-timeout"));
}

#endif
static unsigned fault_index(void)
{
    const char *at = getenv("BF_TEST_VULKAN_WAIT_SUBMIT");
    if (at && !strcmp(at, "3")) return 3;
    return getenv("BF_TEST_VULKAN_WAIT_FIRST") ? 1u : 2u;
}

#ifdef BF_TEST_EMBEDDED
/* Hold the actual command buffer before any draw or dispatch. The CPU alone
 * can release this event; until then the real submission's fence cannot signal. */
VKAPI_ATTR void VKAPI_CALL vkGetDeviceQueue(VkDevice d, uint32_t family, uint32_t index, VkQueue *q)
{
    submission_device = d;
    ((PFN_vkGetDeviceQueue)real("vkGetDeviceQueue"))(d, family, index, q);
}

VKAPI_ATTR VkResult VKAPI_CALL vkBeginCommandBuffer(VkCommandBuffer cmd, const VkCommandBufferBeginInfo *info)
{
    VkResult r = ((PFN_vkBeginCommandBuffer)real("vkBeginCommandBuffer"))(cmd, info);
    if (r == VK_SUCCESS && submits + 1 == fault_index()) {
        VkEventCreateInfo create = { .sType = VK_STRUCTURE_TYPE_EVENT_CREATE_INFO };
        if (gate || !submission_device ||
            ((PFN_vkCreateEvent)real("vkCreateEvent"))(submission_device, &create, NULL, &gate) != VK_SUCCESS)
            abort();
        ((PFN_vkCmdWaitEvents)real("vkCmdWaitEvents"))(cmd, 1, &gate, VK_PIPELINE_STAGE_HOST_BIT,
            VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, 0, NULL, 0, NULL, 0, NULL);
        gated_command = cmd;
    }
    return r;
}

VKAPI_ATTR void VKAPI_CALL vkCmdDispatch(VkCommandBuffer cmd, uint32_t x, uint32_t y, uint32_t z)
{
    if (x && y && z) ++dispatches;
    ((PFN_vkCmdDispatch)real("vkCmdDispatch"))(cmd, x, y, z);
}

static void require_pending(const char *where)
{
    if (!gate || !pending ||
        ((PFN_vkGetFenceStatus)real("vkGetFenceStatus"))(submission_device, submission_fence) != VK_NOT_READY) {
        fprintf(stderr, "wait inject: real fence was not VK_NOT_READY %s\n", where);
        abort();
    }
    fprintf(stderr, "wait inject: fence VK_NOT_READY %s\n", where);
}

static void release_gate(void)
{
    if (gate && ((PFN_vkSetEvent)real("vkSetEvent"))(submission_device, gate) != VK_SUCCESS)
        abort();
}
#endif

static VkResult complete(VkResult r)
{
    if (r == VK_SUCCESS || r == VK_ERROR_DEVICE_LOST) {
        pending = VK_NULL_HANDLE;
#ifdef BF_TEST_EMBEDDED
        if (gate) {
            ((PFN_vkDestroyEvent)real("vkDestroyEvent"))(submission_device, gate, NULL);
            gate = VK_NULL_HANDLE;
        }
#endif
    }
    return r;
}

static void drain(void)
{
    /* Never forward invalid teardown to the real driver, even on a RED run. */
#ifdef BF_TEST_EMBEDDED
    release_gate();
#else
    if (pending && blocker && ((PFN_vkSetEvent)real("vkSetEvent"))(device, blocker) != VK_SUCCESS)
        abort();
#endif
    if (pending && complete(((PFN_vkQueueWaitIdle)real("vkQueueWaitIdle"))(pending)) != VK_SUCCESS)
        abort();
}

#ifndef BF_TEST_EMBEDDED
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
    const unsigned target = fault_index();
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

#endif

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

VKAPI_ATTR void VKAPI_CALL vkCmdBindDescriptorSets(VkCommandBuffer cmd, VkPipelineBindPoint point,
    VkPipelineLayout layout, uint32_t first, uint32_t n, const VkDescriptorSet *sets,
    uint32_t offsets, const uint32_t *values)
{
    fprintf(stderr, "wait inject: descriptor sets bound\n");
    ((PFN_vkCmdBindDescriptorSets)real("vkCmdBindDescriptorSets"))(cmd, point, layout, first, n, sets, offsets, values);
}

VKAPI_ATTR VkResult VKAPI_CALL vkQueueSubmit(VkQueue q, uint32_t n, const VkSubmitInfo *info, VkFence f)
{
#ifdef BF_TEST_EMBEDDED
    if (submits + 1 == fault_index() &&
        (!gate || n != 1 || info->commandBufferCount != 1 || info->pCommandBuffers[0] != gated_command))
        abort();
#endif
    VkResult r = ((PFN_vkQueueSubmit)real("vkQueueSubmit"))(q, n, info, f);
    if (r == VK_SUCCESS) {
        pending = q;
        submission_fence = f;
#ifdef BF_TEST_EMBEDDED
        if (dispatches) fprintf(stderr, "wait inject: %u nonempty compute dispatches\n", dispatches);
        dispatches = 0;
#endif
        fprintf(stderr, "wait inject: submit %u (%u nonempty draws)\n", ++submits, draws);
        draws = 0;
    }
    return r;
}

static int faulting_submission(void)
{
    return pending && submits == fault_index();
}

static int inject(VkResult *out)
{
    if (!faulting_submission()) return 0;
    const char *mode = getenv("BF_TEST_VULKAN_WAIT_MODE");
    if (!mode) abort();
#ifdef BF_TEST_EMBEDDED
    if (!strcmp(mode, "external-cancel")) {
        if (!waits++) require_pending("before external cancellation");
        return 0; /* Pass through to the genuine, blocked driver fence wait. */
    }
#endif
    ++waits;
#ifdef BF_TEST_EMBEDDED
    char where[32];
    snprintf(where, sizeof(where), "before wait %u", waits);
    require_pending(where);
    if (waits > 1 && !strcmp(mode, "recover")) release_gate();
#endif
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
        }
#ifndef BF_TEST_EMBEDDED
        if (blocks_submission(mode)) {
            if (!blocker || ((PFN_vkGetFenceStatus)real("vkGetFenceStatus"))(d, f[0]) != VK_NOT_READY) abort();
            fprintf(stderr, "wait inject: real fence not ready before wait %u\n", waits + 1);
        } else if (waits == 0 && !strcmp(mode, "recover")) {
            /* Complete the real draw before hiding the first wait's result.
             * Keep pending until the caller observes the same-fence retry.
             * Cold shader compilation must not race its 100 ms deadline. */
            if (wait(d, n, f, all, timeout) != VK_SUCCESS) abort();
        }
#endif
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
#ifdef BF_TEST_EMBEDDED
        if (gate) require_pending("at unsafe teardown");
#endif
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
WATCH_DESTROY(vkDestroyDescriptorPool, VkDescriptorPool)
WATCH_DESTROY(vkDestroyDescriptorSetLayout, VkDescriptorSetLayout)
WATCH_DESTROY(vkDestroyFramebuffer, VkFramebuffer)
WATCH_DESTROY(vkDestroyRenderPass, VkRenderPass)
#ifdef BF_TEST_EMBEDDED
WATCH_DESTROY(vkDestroySampler, VkSampler)
#endif
WATCH_DESTROY(vkDestroyImageView, VkImageView)
WATCH_DESTROY(vkDestroyImage, VkImage)
WATCH_DESTROY(vkFreeMemory, VkDeviceMemory)

VKAPI_ATTR void VKAPI_CALL vkDestroyDevice(VkDevice d, const VkAllocationCallbacks *a)
{
    check_teardown("vkDestroyDevice");
#ifndef BF_TEST_EMBEDDED
    if (blocker) ((PFN_vkDestroyEvent)real("vkDestroyEvent"))(d, blocker, NULL);
#endif
    fprintf(stderr, "wait inject: destroy device after %u wait attempts\n", waits);
    ((PFN_vkDestroyDevice)real("vkDestroyDevice"))(d, a);
}

#ifdef BF_TEST_EMBEDDED
static PFN_vkGetDeviceProcAddr real_gdpa;

VKAPI_ATTR void VKAPI_CALL vkUnmapMemory(VkDevice d, VkDeviceMemory memory)
{
    check_teardown("vkUnmapMemory");
    ((PFN_vkUnmapMemory)real("vkUnmapMemory"))(d, memory);
}

VKAPI_ATTR void VKAPI_CALL vkDestroyInstance(VkInstance instance, const VkAllocationCallbacks *a)
{
    check_teardown("vkDestroyInstance");
    ((PFN_vkDestroyInstance)real("vkDestroyInstance"))(instance, a);
}

static VKAPI_ATTR VkResult VKAPI_CALL fail_submit(VkQueue queue, uint32_t count,
        const VkSubmitInfo *submits, VkFence fence)
{
    (void)queue; (void)count; (void)submits; (void)fence;
    return VK_ERROR_OUT_OF_HOST_MEMORY;
}

static VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL test_gdpa(VkDevice d, const char *name)
{
    const char *missing = getenv("BF_TEST_VULKAN_MISSING_ENTRY");
    if (missing && !strcmp(name, missing)) return NULL;
    const char *submit = getenv("BF_TEST_VULKAN_FAIL_SUBMIT");
    if (submit && !strcmp(name, "vkQueueSubmit"))
        return (PFN_vkVoidFunction)fail_submit;
    if (missing || submit) return real_gdpa(d, name);
#define INJECT(fn) if (!strcmp(name, #fn)) return (PFN_vkVoidFunction)fn;
    INJECT(vkGetDeviceQueue)
    INJECT(vkBeginCommandBuffer)
    INJECT(vkCmdDispatch)
    INJECT(vkCmdDraw)
    INJECT(vkCmdBindDescriptorSets)
    INJECT(vkUpdateDescriptorSets)
    INJECT(vkQueueSubmit)
    INJECT(vkWaitForFences)
    INJECT(vkQueueWaitIdle)
    INJECT(vkDeviceWaitIdle)
    INJECT(vkDestroyCommandPool)
    INJECT(vkDestroyBuffer)
    INJECT(vkDestroyFence)
    INJECT(vkDestroyPipeline)
    INJECT(vkDestroyPipelineLayout)
    INJECT(vkDestroyDescriptorPool)
    INJECT(vkDestroyDescriptorSetLayout)
    INJECT(vkDestroyFramebuffer)
    INJECT(vkDestroyRenderPass)
    INJECT(vkDestroySampler)
    INJECT(vkDestroyImageView)
    INJECT(vkDestroyImage)
    INJECT(vkFreeMemory)
    INJECT(vkUnmapMemory)
    INJECT(vkDestroyDevice)
#undef INJECT
    return real_gdpa(d, name);
}

VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL vkGetInstanceProcAddr(VkInstance instance, const char *name)
{
    const char *missing = getenv("BF_TEST_VULKAN_MISSING_ENTRY");
    if (missing && !strcmp(name, missing)) return NULL;
    PFN_vkGetInstanceProcAddr gipa = (PFN_vkGetInstanceProcAddr)real("vkGetInstanceProcAddr");
    if (!missing && !getenv("BF_TEST_VULKAN_FAIL_SUBMIT") && !strcmp(name, "vkDestroyInstance"))
        return (PFN_vkVoidFunction)vkDestroyInstance;
    if (!strcmp(name, "vkGetDeviceProcAddr")) {
        real_gdpa = (PFN_vkGetDeviceProcAddr)gipa(instance, name);
        if (!real_gdpa) abort();
        return (PFN_vkVoidFunction)test_gdpa;
    }
    return gipa(instance, name);
}

/* The test's preload reference would mask an unsafe dlclose of the same
 * loader handle. Watch the call itself as well as actual finalization. */
void *dlopen(const char *path, int mode)
{
    void *(*open_real)(const char *, int) = dlsym(RTLD_NEXT, "dlopen");
    if (!open_real) abort();
    void *handle = open_real(path, mode);
    if (path && !strcmp(path, "libvulkan.so.1")) shim_handle = handle;
    return handle;
}

int dlclose(void *handle)
{
    if (pending && (handle == loader || handle == shim_handle))
        check_teardown("dlclose Vulkan loader");
    int (*close_real)(void *) = dlsym(RTLD_NEXT, "dlclose");
    if (!close_real) abort();
    return close_real(handle);
}
#endif

static int find_module(struct dl_phdr_info *info, size_t size, void *found)
{
    (void)size;
#ifdef BF_TEST_EMBEDDED
    if (strcmp(info->dlpi_name, getenv("BF_TEST_REAL_VULKAN_LOADER"))) return 0;
#else
    if (!strstr(info->dlpi_name, "/bloodforge-vulkan-v1.so")) return 0;
#endif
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
#ifdef BF_TEST_EMBEDDED
    if (pending) require_pending("at immediate exit");
#endif
    report_pending();
    fprintf(stderr, "wait inject: immediate exit status=%d\n", status);
    void (*exit_real)(int) = dlsym(RTLD_NEXT, "_Exit");
    if (exit_real) exit_real(status);
    abort();
}

__attribute__((destructor)) static void at_exit(void)
{
    // An older module/CLI might exit normally despite pending commands.
    if (pending) fprintf(stderr, "wait inject: UNSAFE exit destructor\n");
    report_pending();
    drain();
}
