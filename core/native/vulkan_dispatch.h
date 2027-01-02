/* Included separately by each backend translation unit. This CLI uses
 * one serial session per route. Resolve global, instance and device commands
 * at their respective dispatch scopes; the only dlsym is for GIPA. */
#ifndef BF_VULKAN_EMBEDDED
#include <vulkan/vulkan.h>
#else
#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.h>
#include <stdio.h>
#include "vulkan_runtime.h"

#define BF_VK_INSTANCE_COMMON(X)  \
    X(vkCreateDevice) \
    X(vkEnumeratePhysicalDevices) \
    X(vkGetDeviceProcAddr) \
    X(vkGetPhysicalDeviceMemoryProperties) \
    X(vkGetPhysicalDeviceProperties) \
    X(vkGetPhysicalDeviceQueueFamilyProperties)

#define BF_VK_DEVICE_COMMON(X)  \
    X(vkAllocateCommandBuffers) \
    X(vkAllocateDescriptorSets) \
    X(vkAllocateMemory) \
    X(vkBeginCommandBuffer) \
    X(vkBindBufferMemory) \
    X(vkCmdBindDescriptorSets) \
    X(vkCmdBindPipeline) \
    X(vkCmdPipelineBarrier) \
    X(vkCreateBuffer) \
    X(vkCreateCommandPool) \
    X(vkCreateDescriptorPool) \
    X(vkCreateDescriptorSetLayout) \
    X(vkCreateFence) \
    X(vkCreatePipelineLayout) \
    X(vkCreateShaderModule) \
    X(vkDestroyBuffer) \
    X(vkDestroyCommandPool) \
    X(vkDestroyDescriptorPool) \
    X(vkDestroyDescriptorSetLayout) \
    X(vkDestroyFence) \
    X(vkDestroyPipeline) \
    X(vkDestroyPipelineLayout) \
    X(vkDestroyShaderModule) \
    X(vkEndCommandBuffer) \
    X(vkFreeMemory) \
    X(vkGetBufferMemoryRequirements) \
    X(vkGetDeviceQueue) \
    X(vkMapMemory) \
    X(vkQueueSubmit) \
    X(vkResetCommandPool) \
    X(vkResetFences) \
    X(vkUnmapMemory) \
    X(vkUpdateDescriptorSets) \
    X(vkWaitForFences)

#define BF_VK_INSTANCE_RASTER(X)  \
    X(vkGetPhysicalDeviceImageFormatProperties)

#define BF_VK_DEVICE_RASTER(X)  \
    X(vkBindImageMemory) \
    X(vkCmdBeginRenderPass) \
    X(vkCmdBindVertexBuffers) \
    X(vkCmdCopyImageToBuffer) \
    X(vkCmdDraw) \
    X(vkCmdEndRenderPass) \
    X(vkCreateFramebuffer) \
    X(vkCreateGraphicsPipelines) \
    X(vkCreateImage) \
    X(vkCreateImageView) \
    X(vkCreateRenderPass) \
    X(vkDestroyFramebuffer) \
    X(vkDestroyImage) \
    X(vkDestroyImageView) \
    X(vkDestroyRenderPass) \
    X(vkFlushMappedMemoryRanges) \
    X(vkGetImageMemoryRequirements) \
    X(vkInvalidateMappedMemoryRanges)

/* Resolve the extra raster entry points only for the embedded lit route. */
#define BF_VK_DEVICE_LIT(X) \
    X(vkCmdPushConstants) \
    X(vkCreateSampler) \
    X(vkDestroySampler)

#define BF_VK_INSTANCE_FINALS(X)  \
    X(vkGetPhysicalDeviceProperties2)

#define BF_VK_DEVICE_FINALS(X)  \
    X(vkCmdDispatch) \
    X(vkCmdPushConstants) \
    X(vkCreateComputePipelines)

#ifdef BF_VK_COMPUTE
#define BF_VK_INSTANCE(X) BF_VK_INSTANCE_COMMON(X) BF_VK_INSTANCE_FINALS(X)
#define BF_VK_DEVICE(X) BF_VK_DEVICE_COMMON(X) BF_VK_DEVICE_FINALS(X)
#else
#define BF_VK_INSTANCE(X) BF_VK_INSTANCE_COMMON(X) BF_VK_INSTANCE_RASTER(X)
#define BF_VK_DEVICE(X) BF_VK_DEVICE_COMMON(X) BF_VK_DEVICE_RASTER(X)
#endif

#define BF_VK_DECLARE(name) static PFN_##name name;
BF_VK_DECLARE(vkCreateInstance)
BF_VK_DECLARE(vkDestroyInstance)
BF_VK_DECLARE(vkDestroyDevice)
BF_VK_INSTANCE(BF_VK_DECLARE)
BF_VK_DEVICE(BF_VK_DECLARE)
#ifndef BF_VK_COMPUTE
BF_VK_DEVICE_LIT(BF_VK_DECLARE)
#endif
#undef BF_VK_DECLARE

static PFN_vkGetInstanceProcAddr bf_vk_gipa;

static int bf_vk_missing(char *info, size_t size, const char *name)
{
    snprintf(info, size, "system Vulkan loader is missing required entry point %s", name);
    return 0;
}

static int bf_vk_global_api(char *info, size_t size)
{
    bf_vk_gipa = (PFN_vkGetInstanceProcAddr)bf_vk_loader(info, size);
    if (!bf_vk_gipa) return 0;
    vkCreateInstance = (PFN_vkCreateInstance)bf_vk_gipa(VK_NULL_HANDLE, "vkCreateInstance");
    return vkCreateInstance ? 1 : bf_vk_missing(info, size, "vkCreateInstance");
}

static int bf_vk_instance_api(VkInstance instance, char *info, size_t size)
{
    /* Resolve the destructor before any operation that can fail. */
#define BF_VK_RESOLVE(name) \
    name = (PFN_##name)bf_vk_gipa(instance, #name); \
    if (!name) return bf_vk_missing(info, size, #name);
    BF_VK_RESOLVE(vkDestroyInstance)
    BF_VK_INSTANCE(BF_VK_RESOLVE)
#undef BF_VK_RESOLVE
    return 1;
}

static int bf_vk_device_api(VkDevice device, char *info, size_t size)
{
#define BF_VK_RESOLVE(name) \
    name = (PFN_##name)vkGetDeviceProcAddr(device, #name); \
    if (!name) return bf_vk_missing(info, size, #name);
    BF_VK_RESOLVE(vkDestroyDevice)
    BF_VK_DEVICE(BF_VK_RESOLVE)
#undef BF_VK_RESOLVE
    return 1;
}

#ifndef BF_VK_COMPUTE
static int bf_vk_lit_device_api(VkDevice device, char *info, size_t size)
{
#define BF_VK_RESOLVE(name) \
    name = (PFN_##name)vkGetDeviceProcAddr(device, #name); \
    if (!name) return bf_vk_missing(info, size, #name);
    BF_VK_DEVICE_LIT(BF_VK_RESOLVE)
#undef BF_VK_RESOLVE
    return 1;
}
#endif
#endif
