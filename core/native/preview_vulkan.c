#include <vulkan/vulkan.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "preview_vulkan.h"
#include "clay_vert.h"
#include "clay_frag.h"

#define CLAY_COLOR VK_FORMAT_R8G8B8A8_UNORM
#define CLAY_DEPTH VK_FORMAT_D32_SFLOAT
#define COLOR_USAGE (VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_TRANSFER_SRC_BIT)
#define DEPTH_USAGE VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT

typedef struct {
    VkBuffer buffer;
    VkDeviceMemory memory;
    VkBool32 coherent;
} HostBuffer;

typedef struct {
    VkImage image;
    VkDeviceMemory memory;
    VkImageView view;
} Attachment;

static uint32_t memory_type(const VkPhysicalDeviceMemoryProperties *props, uint32_t bits,
    VkMemoryPropertyFlags required, VkMemoryPropertyFlags preferred)
{
    uint32_t fallback = UINT32_MAX;
    for (uint32_t i = 0; i < props->memoryTypeCount; ++i) {
        VkMemoryPropertyFlags flags = props->memoryTypes[i].propertyFlags;
        if (!(bits & (1u << i)) || (flags & required) != required) continue;
        if ((flags & preferred) == preferred) return i;
        if (fallback == UINT32_MAX) fallback = i;
    }
    return fallback;
}

static VkResult host_buffer(VkDevice d, const VkPhysicalDeviceMemoryProperties *props,
    VkDeviceSize size, VkBufferUsageFlags usage, HostBuffer *out)
{
    VkBufferCreateInfo info = { .sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO,
        .size = size, .usage = usage, .sharingMode = VK_SHARING_MODE_EXCLUSIVE };
    VkResult r = vkCreateBuffer(d, &info, NULL, &out->buffer);
    if (r != VK_SUCCESS) return r;
    VkMemoryRequirements req;
    vkGetBufferMemoryRequirements(d, out->buffer, &req);
    uint32_t type = memory_type(props, req.memoryTypeBits, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT,
                                VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
    if (type == UINT32_MAX) return VK_ERROR_FEATURE_NOT_PRESENT;
    out->coherent = (props->memoryTypes[type].propertyFlags & VK_MEMORY_PROPERTY_HOST_COHERENT_BIT) != 0;
    VkMemoryAllocateInfo alloc = { .sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
        .allocationSize = req.size, .memoryTypeIndex = type };
    r = vkAllocateMemory(d, &alloc, NULL, &out->memory);
    if (r != VK_SUCCESS) return r;
    return vkBindBufferMemory(d, out->buffer, out->memory, 0);
}

static VkResult attachment(VkDevice d, const VkPhysicalDeviceMemoryProperties *props,
    VkExtent3D extent, VkFormat format, VkImageUsageFlags usage, VkImageAspectFlags aspect, Attachment *out)
{
    VkImageCreateInfo image = { .sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,
        .imageType = VK_IMAGE_TYPE_2D, .format = format, .extent = extent, .mipLevels = 1,
        .arrayLayers = 1, .samples = VK_SAMPLE_COUNT_1_BIT, .tiling = VK_IMAGE_TILING_OPTIMAL,
        .usage = usage, .sharingMode = VK_SHARING_MODE_EXCLUSIVE, .initialLayout = VK_IMAGE_LAYOUT_UNDEFINED };
    VkResult r = vkCreateImage(d, &image, NULL, &out->image);
    if (r != VK_SUCCESS) return r;
    VkMemoryRequirements req;
    vkGetImageMemoryRequirements(d, out->image, &req);
    uint32_t type = memory_type(props, req.memoryTypeBits, 0, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT);
    if (type == UINT32_MAX) return VK_ERROR_FEATURE_NOT_PRESENT;
    VkMemoryAllocateInfo alloc = { .sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
        .allocationSize = req.size, .memoryTypeIndex = type };
    r = vkAllocateMemory(d, &alloc, NULL, &out->memory);
    if (r != VK_SUCCESS) return r;
    r = vkBindImageMemory(d, out->image, out->memory, 0);
    if (r != VK_SUCCESS) return r;
    VkImageViewCreateInfo view = { .sType = VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,
        .image = out->image, .viewType = VK_IMAGE_VIEW_TYPE_2D, .format = format,
        .subresourceRange = { aspect, 0, 1, 0, 1 } };
    return vkCreateImageView(d, &view, NULL, &out->view);
}

static VkBool32 supports_image(VkPhysicalDevice p, VkFormat format, VkImageUsageFlags usage,
    uint32_t w, uint32_t h)
{
    VkImageFormatProperties f;
    return vkGetPhysicalDeviceImageFormatProperties(p, format, VK_IMAGE_TYPE_2D,
        VK_IMAGE_TILING_OPTIMAL, usage, 0, &f) == VK_SUCCESS &&
        w <= f.maxExtent.width && h <= f.maxExtent.height && (f.sampleCounts & VK_SAMPLE_COUNT_1_BIT);
}

static VkResult select_device(VkInstance instance, uint32_t backend, uint32_t w, uint32_t h,
    VkPhysicalDevice *selected, VkPhysicalDeviceProperties *properties, uint32_t *family)
{
    uint32_t count = 0;
    VkResult r = vkEnumeratePhysicalDevices(instance, &count, NULL);
    if (r != VK_SUCCESS || !count) return r;
    VkPhysicalDevice *devices = calloc(count, sizeof(*devices));
    if (!devices) return VK_ERROR_OUT_OF_HOST_MEMORY;
    r = vkEnumeratePhysicalDevices(instance, &count, devices);
    if (r != VK_SUCCESS) { free(devices); return r; }
    for (uint32_t i = 0; i < count; ++i) {
        VkPhysicalDevice p = devices[i];
        vkGetPhysicalDeviceProperties(p, properties);
        VkPhysicalDeviceType type = properties->deviceType;
        const VkPhysicalDeviceLimits *l = &properties->limits;
        if (backend == 2 ? type != VK_PHYSICAL_DEVICE_TYPE_CPU :
            (type != VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU && type != VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU))
            continue;
        if (w > l->maxFramebufferWidth || h > l->maxFramebufferHeight ||
            w > l->maxViewportDimensions[0] || h > l->maxViewportDimensions[1] ||
            !supports_image(p, CLAY_COLOR, COLOR_USAGE, w, h) ||
            !supports_image(p, CLAY_DEPTH, DEPTH_USAGE, w, h)) continue;
        uint32_t queues = 0;
        vkGetPhysicalDeviceQueueFamilyProperties(p, &queues, NULL);
        if (!queues) continue;
        VkQueueFamilyProperties *q = calloc(queues, sizeof(*q));
        if (!q) { r = VK_ERROR_OUT_OF_HOST_MEMORY; break; }
        vkGetPhysicalDeviceQueueFamilyProperties(p, &queues, q);
        for (uint32_t j = 0; j < queues; ++j) {
            if (q[j].queueCount && (q[j].queueFlags & VK_QUEUE_GRAPHICS_BIT)) {
                *selected = p;
                *family = j;
                break;
            }
        }
        free(q);
        if (*selected) break;
    }
    free(devices);
    return r;
}

#define VK(call) do { step = #call; result = (call); if (result != VK_SUCCESS) goto done; } while (0)

__attribute__((visibility("default")))
uint32_t bf_vulkan_draw_v1(uint32_t backend, uint32_t w, uint32_t h,
    const float *vertices, uint64_t count, uint8_t *rgb, uint64_t rgb_size, char *info)
{
    const uint64_t pixels = (uint64_t)w * h;
    if ((backend != 1 && backend != 2) || !w || !h || w > 8192 || h > 8192 ||
        pixels > 16777216 || rgb_size != 3 * pixels || !rgb ||
        (count && !vertices) || count > BF_VULKAN_MAX_FLOATS || count % 12) {
        snprintf(info, BF_VULKAN_INFO, "invalid Clay buffer layout or dimensions");
        return BF_VK_FAILED;
    }
    VkInstance instance = VK_NULL_HANDLE;
    VkPhysicalDevice p = VK_NULL_HANDLE;
    VkDevice d = VK_NULL_HANDLE;
    VkQueue queue;
    uint32_t family = 0;
    VkPhysicalDeviceProperties properties;
    VkPhysicalDeviceMemoryProperties memory;
    VkRenderPass pass = VK_NULL_HANDLE;
    VkFramebuffer fb = VK_NULL_HANDLE;
    VkShaderModule vert = VK_NULL_HANDLE, frag = VK_NULL_HANDLE;
    VkPipelineLayout layout = VK_NULL_HANDLE;
    VkPipeline pipeline = VK_NULL_HANDLE;
    VkCommandPool pool = VK_NULL_HANDLE;
    VkCommandBuffer cmd;
    Attachment color = {0}, depth = {0};
    HostBuffer vb = {0}, readback = {0};
    void *mapped = NULL;
    VkDeviceMemory mapped_memory = VK_NULL_HANDLE;
    uint32_t status = BF_VK_FAILED;
    VkResult result;
    const char *step;

    VkApplicationInfo app = { .sType = VK_STRUCTURE_TYPE_APPLICATION_INFO,
        .pApplicationName = "BloodForge Clay", .apiVersion = VK_API_VERSION_1_0 };
    VkInstanceCreateInfo instance_info = { .sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,
        .pApplicationInfo = &app };
    VK(vkCreateInstance(&instance_info, NULL, &instance));
    VK(select_device(instance, backend, w, h, &p, &properties, &family));
    if (!p) {
        status = BF_VK_NO_DEVICE;
        snprintf(info, BF_VULKAN_INFO, "graphics queue and offscreen color/depth formats required");
        goto done;
    }
    float priority = 1.0f;
    VkDeviceQueueCreateInfo qinfo = { .sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,
        .queueFamilyIndex = family, .queueCount = 1, .pQueuePriorities = &priority };
    VkDeviceCreateInfo dinfo = { .sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,
        .queueCreateInfoCount = 1, .pQueueCreateInfos = &qinfo };
    VK(vkCreateDevice(p, &dinfo, NULL, &d));
    vkGetDeviceQueue(d, family, 0, &queue);
    vkGetPhysicalDeviceMemoryProperties(p, &memory);

    VkExtent3D extent = {w, h, 1};
    VK(attachment(d, &memory, extent, CLAY_COLOR, COLOR_USAGE, VK_IMAGE_ASPECT_COLOR_BIT, &color));
    VK(attachment(d, &memory, extent, CLAY_DEPTH, DEPTH_USAGE, VK_IMAGE_ASPECT_DEPTH_BIT, &depth));
    VK(host_buffer(d, &memory, pixels * 4, VK_BUFFER_USAGE_TRANSFER_DST_BIT, &readback));
    VkMappedMemoryRange range = { .sType = VK_STRUCTURE_TYPE_MAPPED_MEMORY_RANGE, .size = VK_WHOLE_SIZE };
    if (count) {
        VK(host_buffer(d, &memory, count * sizeof(float), VK_BUFFER_USAGE_VERTEX_BUFFER_BIT, &vb));
        VK(vkMapMemory(d, vb.memory, 0, VK_WHOLE_SIZE, 0, &mapped));
        mapped_memory = vb.memory;
        memcpy(mapped, vertices, count * sizeof(float));
        if (!vb.coherent) {
            range.memory = vb.memory;
            VK(vkFlushMappedMemoryRanges(d, 1, &range));
        }
        vkUnmapMemory(d, vb.memory);
        mapped_memory = VK_NULL_HANDLE;
    }

    VkAttachmentDescription attachments[] = {
        { .format = CLAY_COLOR, .samples = VK_SAMPLE_COUNT_1_BIT, .loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR,
          .storeOp = VK_ATTACHMENT_STORE_OP_STORE, .stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE,
          .stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE, .initialLayout = VK_IMAGE_LAYOUT_UNDEFINED,
          .finalLayout = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL },
        { .format = CLAY_DEPTH, .samples = VK_SAMPLE_COUNT_1_BIT, .loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR,
          .storeOp = VK_ATTACHMENT_STORE_OP_DONT_CARE, .stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE,
          .stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE, .initialLayout = VK_IMAGE_LAYOUT_UNDEFINED,
          .finalLayout = VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL }
    };
    VkAttachmentReference color_ref = {0, VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL};
    VkAttachmentReference depth_ref = {1, VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL};
    VkSubpassDescription subpass = { .pipelineBindPoint = VK_PIPELINE_BIND_POINT_GRAPHICS,
        .colorAttachmentCount = 1, .pColorAttachments = &color_ref, .pDepthStencilAttachment = &depth_ref };
    VkSubpassDependency dep = { .srcSubpass = 0, .dstSubpass = VK_SUBPASS_EXTERNAL,
        .srcStageMask = VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT,
        .dstStageMask = VK_PIPELINE_STAGE_TRANSFER_BIT,
        .srcAccessMask = VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT, .dstAccessMask = VK_ACCESS_TRANSFER_READ_BIT };
    VkRenderPassCreateInfo pass_info = { .sType = VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO,
        .attachmentCount = 2, .pAttachments = attachments, .subpassCount = 1, .pSubpasses = &subpass,
        .dependencyCount = 1, .pDependencies = &dep };
    VK(vkCreateRenderPass(d, &pass_info, NULL, &pass));
    VkImageView views[] = {color.view, depth.view};
    VkFramebufferCreateInfo fb_info = { .sType = VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO, .renderPass = pass,
        .attachmentCount = 2, .pAttachments = views, .width = w, .height = h, .layers = 1 };
    VK(vkCreateFramebuffer(d, &fb_info, NULL, &fb));

    VkShaderModuleCreateInfo shader = { .sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,
        .codeSize = sizeof(bf_clay_vert), .pCode = bf_clay_vert };
    VK(vkCreateShaderModule(d, &shader, NULL, &vert));
    shader.codeSize = sizeof(bf_clay_frag);
    shader.pCode = bf_clay_frag;
    VK(vkCreateShaderModule(d, &shader, NULL, &frag));
    VkPipelineShaderStageCreateInfo stages[] = {
        { .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
          .stage = VK_SHADER_STAGE_VERTEX_BIT, .module = vert, .pName = "main" },
        { .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
          .stage = VK_SHADER_STAGE_FRAGMENT_BIT, .module = frag, .pName = "main" }
    };
    VkVertexInputBindingDescription binding = {0, 4 * sizeof(float), VK_VERTEX_INPUT_RATE_VERTEX};
    VkVertexInputAttributeDescription attr = {0, 0, VK_FORMAT_R32G32B32A32_SFLOAT, 0};
    VkPipelineVertexInputStateCreateInfo input = { .sType = VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO,
        .vertexBindingDescriptionCount = 1, .pVertexBindingDescriptions = &binding,
        .vertexAttributeDescriptionCount = 1, .pVertexAttributeDescriptions = &attr };
    VkPipelineInputAssemblyStateCreateInfo assembly = { .sType = VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO,
        .topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST };
    VkViewport viewport = {0, 0, (float)w, (float)h, 0, 1};
    VkRect2D rect = {{0, 0}, {w, h}};
    VkPipelineViewportStateCreateInfo vp = { .sType = VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO,
        .viewportCount = 1, .pViewports = &viewport, .scissorCount = 1, .pScissors = &rect };
    VkPipelineRasterizationStateCreateInfo rast = { .sType = VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO,
        .polygonMode = VK_POLYGON_MODE_FILL, .cullMode = VK_CULL_MODE_NONE, .lineWidth = 1 };
    VkPipelineMultisampleStateCreateInfo ms = { .sType = VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO,
        .rasterizationSamples = VK_SAMPLE_COUNT_1_BIT };
    VkPipelineDepthStencilStateCreateInfo ds = { .sType = VK_STRUCTURE_TYPE_PIPELINE_DEPTH_STENCIL_STATE_CREATE_INFO,
        .depthTestEnable = VK_TRUE, .depthWriteEnable = VK_TRUE, .depthCompareOp = VK_COMPARE_OP_GREATER };
    VkPipelineColorBlendAttachmentState blend_att = { .colorWriteMask = VK_COLOR_COMPONENT_R_BIT |
        VK_COLOR_COMPONENT_G_BIT | VK_COLOR_COMPONENT_B_BIT | VK_COLOR_COMPONENT_A_BIT };
    VkPipelineColorBlendStateCreateInfo blend = { .sType = VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO,
        .attachmentCount = 1, .pAttachments = &blend_att };
    VkPipelineLayoutCreateInfo layout_info = { .sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO };
    VK(vkCreatePipelineLayout(d, &layout_info, NULL, &layout));
    VkGraphicsPipelineCreateInfo pipe_info = { .sType = VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO,
        .stageCount = 2, .pStages = stages, .pVertexInputState = &input, .pInputAssemblyState = &assembly,
        .pViewportState = &vp, .pRasterizationState = &rast, .pMultisampleState = &ms,
        .pDepthStencilState = &ds, .pColorBlendState = &blend, .layout = layout, .renderPass = pass };
    VK(vkCreateGraphicsPipelines(d, VK_NULL_HANDLE, 1, &pipe_info, NULL, &pipeline));

    VkCommandPoolCreateInfo pool_info = { .sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,
        .queueFamilyIndex = family };
    VK(vkCreateCommandPool(d, &pool_info, NULL, &pool));
    VkCommandBufferAllocateInfo cmd_info = { .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
        .commandPool = pool, .level = VK_COMMAND_BUFFER_LEVEL_PRIMARY, .commandBufferCount = 1 };
    VK(vkAllocateCommandBuffers(d, &cmd_info, &cmd));
    VkCommandBufferBeginInfo begin = { .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,
        .flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT };
    VK(vkBeginCommandBuffer(cmd, &begin));
    VkClearValue clear[] = {{.color.float32 = {28/255.0f, 31/255.0f, 38/255.0f, 1}}, {.depthStencil = {0, 0}}};
    VkRenderPassBeginInfo drawing = { .sType = VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO,
        .renderPass = pass, .framebuffer = fb, .renderArea = rect, .clearValueCount = 2, .pClearValues = clear };
    vkCmdBeginRenderPass(cmd, &drawing, VK_SUBPASS_CONTENTS_INLINE);
    if (count) {
        const VkDeviceSize offset = 0;
        vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, pipeline);
        vkCmdBindVertexBuffers(cmd, 0, 1, &vb.buffer, &offset);
        vkCmdDraw(cmd, (uint32_t)(count / 4), 1, 0, 0);
    }
    vkCmdEndRenderPass(cmd);
    VkBufferImageCopy copy = { .imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1}, .imageExtent = extent };
    vkCmdCopyImageToBuffer(cmd, color.image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, readback.buffer, 1, &copy);
    VkBufferMemoryBarrier host = { .sType = VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER,
        .srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT, .dstAccessMask = VK_ACCESS_HOST_READ_BIT,
        .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED, .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
        .buffer = readback.buffer, .size = VK_WHOLE_SIZE };
    vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_HOST_BIT, 0,
                         0, NULL, 1, &host, 0, NULL);
    VK(vkEndCommandBuffer(cmd));
    VkSubmitInfo submit = { .sType = VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &cmd };
    VK(vkQueueSubmit(queue, 1, &submit, VK_NULL_HANDLE));
    VK(vkQueueWaitIdle(queue));
    VK(vkMapMemory(d, readback.memory, 0, VK_WHOLE_SIZE, 0, &mapped));
    mapped_memory = readback.memory;
    if (!readback.coherent) {
        range.memory = readback.memory;
        VK(vkInvalidateMappedMemoryRanges(d, 1, &range));
    }
    const uint8_t *rgba = mapped;
    for (uint64_t i = 0; i < pixels; ++i) memcpy(rgb + 3*i, rgba + 4*i, 3);
    for (size_t i = 0; i < sizeof(properties.deviceName) && properties.deviceName[i]; ++i) {
        unsigned char c = (unsigned char)properties.deviceName[i];
        if (c < 0x20 || c >= 0x7f) properties.deviceName[i] = '?';
    }
    snprintf(info, BF_VULKAN_INFO, "%.*s (Vulkan %u.%u.%u, vendor 0x%04x device 0x%04x)",
             (int)sizeof(properties.deviceName), properties.deviceName, VK_VERSION_MAJOR(properties.apiVersion),
             VK_VERSION_MINOR(properties.apiVersion), VK_VERSION_PATCH(properties.apiVersion),
             properties.vendorID, properties.deviceID);
    status = BF_VK_OK;

done:
    if (status == BF_VK_FAILED) snprintf(info, BF_VULKAN_INFO, "%s returned VkResult %d", step, (int)result);
    if (d) {
        if (mapped_memory) vkUnmapMemory(d, mapped_memory);
        vkDestroyCommandPool(d, pool, NULL);
        vkDestroyPipeline(d, pipeline, NULL);
        vkDestroyPipelineLayout(d, layout, NULL);
        vkDestroyShaderModule(d, vert, NULL);
        vkDestroyShaderModule(d, frag, NULL);
        vkDestroyFramebuffer(d, fb, NULL);
        vkDestroyRenderPass(d, pass, NULL);
        vkDestroyBuffer(d, vb.buffer, NULL);
        vkDestroyBuffer(d, readback.buffer, NULL);
        vkFreeMemory(d, vb.memory, NULL);
        vkFreeMemory(d, readback.memory, NULL);
        vkDestroyImageView(d, color.view, NULL);
        vkDestroyImageView(d, depth.view, NULL);
        vkDestroyImage(d, color.image, NULL);
        vkDestroyImage(d, depth.image, NULL);
        vkFreeMemory(d, color.memory, NULL);
        vkFreeMemory(d, depth.memory, NULL);
        vkDestroyDevice(d, NULL);
    }
    if (instance) vkDestroyInstance(instance, NULL);
    return status;
}
