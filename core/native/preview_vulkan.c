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
#define CLAY_RECOVERY_WAIT_NS UINT64_C(100000000)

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

typedef struct {
    VkInstance instance;
    VkDevice d;
    VkQueue queue;
    VkPhysicalDeviceMemoryProperties memory;
    VkRenderPass pass;
    VkFramebuffer fb;
    VkPipelineLayout layout;
    VkPipeline pipeline;
    VkCommandPool pool;
    VkCommandBuffer cmd;
    VkFence fence;
    VkBool32 pending;
    Attachment color, depth;
    HostBuffer vb, readback;
    uint64_t capacity;
    VkExtent3D extent;
} ClaySession;

static void free_host_buffer(VkDevice d, HostBuffer *buffer)
{
    vkDestroyBuffer(d, buffer->buffer, NULL);
    vkFreeMemory(d, buffer->memory, NULL);
    *buffer = (HostBuffer){0};
}

static void free_attachment(VkDevice d, const Attachment *a)
{
    vkDestroyImageView(d, a->view, NULL);
    vkDestroyImage(d, a->image, NULL);
    vkFreeMemory(d, a->memory, NULL);
}

__attribute__((visibility("default")))
void bf_vulkan_session_close_v1(void *session)
{
    ClaySession *s = session;
    // An unconfirmed submission owns all these resources until process exit.
    // The module pins its loader dependency; Vulkan uses no application callbacks
    // or borrowed frame memory (the vertices were copied before submission).
    if (!s || s->pending) return;
    VkDevice d = s->d;
    if (d) {
        vkDestroyCommandPool(d, s->pool, NULL);
        vkDestroyFence(d, s->fence, NULL);
        vkDestroyPipeline(d, s->pipeline, NULL);
        vkDestroyPipelineLayout(d, s->layout, NULL);
        vkDestroyFramebuffer(d, s->fb, NULL);
        vkDestroyRenderPass(d, s->pass, NULL);
        free_host_buffer(d, &s->vb);
        free_host_buffer(d, &s->readback);
        free_attachment(d, &s->color);
        free_attachment(d, &s->depth);
        vkDestroyDevice(d, NULL);
    }
    if (s->instance) vkDestroyInstance(s->instance, NULL);
    free(s);
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_session_open_v1(uint32_t backend, uint32_t w, uint32_t h,
    void **session, char *info)
{
    const uint64_t pixels = (uint64_t)w * h;
    *session = NULL;
    if ((backend != 1 && backend != 2) || !w || !h || w > 8192 || h > 8192 ||
        pixels > 16777216) {
        snprintf(info, BF_VULKAN_INFO, "invalid Clay buffer layout or dimensions");
        return BF_VK_FAILED;
    }
    ClaySession *s = calloc(1, sizeof(*s));
    if (!s) {
        snprintf(info, BF_VULKAN_INFO, "unable to allocate a Clay session");
        return BF_VK_FAILED;
    }
    VkPhysicalDevice p = VK_NULL_HANDLE;
    VkDevice d = VK_NULL_HANDLE;
    uint32_t family = 0;
    VkPhysicalDeviceProperties properties;
    VkShaderModule vert = VK_NULL_HANDLE, frag = VK_NULL_HANDLE;
    uint32_t status = BF_VK_FAILED;
    VkResult result;
    const char *step;

    VkApplicationInfo app = { .sType = VK_STRUCTURE_TYPE_APPLICATION_INFO,
        .pApplicationName = "BloodForge Clay", .apiVersion = VK_API_VERSION_1_0 };
    VkInstanceCreateInfo instance_info = { .sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,
        .pApplicationInfo = &app };
    VK(vkCreateInstance(&instance_info, NULL, &s->instance));
    VK(select_device(s->instance, backend, w, h, &p, &properties, &family));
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
    VK(vkCreateDevice(p, &dinfo, NULL, &s->d));
    d = s->d;
    vkGetDeviceQueue(d, family, 0, &s->queue);
    vkGetPhysicalDeviceMemoryProperties(p, &s->memory);

    s->extent = (VkExtent3D){w, h, 1};
    VK(attachment(d, &s->memory, s->extent, CLAY_COLOR, COLOR_USAGE, VK_IMAGE_ASPECT_COLOR_BIT, &s->color));
    VK(attachment(d, &s->memory, s->extent, CLAY_DEPTH, DEPTH_USAGE, VK_IMAGE_ASPECT_DEPTH_BIT, &s->depth));
    VK(host_buffer(d, &s->memory, pixels * 4, VK_BUFFER_USAGE_TRANSFER_DST_BIT, &s->readback));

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
    VK(vkCreateRenderPass(d, &pass_info, NULL, &s->pass));
    VkImageView views[] = {s->color.view, s->depth.view};
    VkFramebufferCreateInfo fb_info = { .sType = VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO, .renderPass = s->pass,
        .attachmentCount = 2, .pAttachments = views, .width = w, .height = h, .layers = 1 };
    VK(vkCreateFramebuffer(d, &fb_info, NULL, &s->fb));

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
    VK(vkCreatePipelineLayout(d, &layout_info, NULL, &s->layout));
    VkGraphicsPipelineCreateInfo pipe_info = { .sType = VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO,
        .stageCount = 2, .pStages = stages, .pVertexInputState = &input, .pInputAssemblyState = &assembly,
        .pViewportState = &vp, .pRasterizationState = &rast, .pMultisampleState = &ms,
        .pDepthStencilState = &ds, .pColorBlendState = &blend, .layout = s->layout, .renderPass = s->pass };
    VK(vkCreateGraphicsPipelines(d, VK_NULL_HANDLE, 1, &pipe_info, NULL, &s->pipeline));

    VkCommandPoolCreateInfo pool_info = { .sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,
        .queueFamilyIndex = family };
    VK(vkCreateCommandPool(d, &pool_info, NULL, &s->pool));
    VkCommandBufferAllocateInfo cmd_info = { .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
        .commandPool = s->pool, .level = VK_COMMAND_BUFFER_LEVEL_PRIMARY, .commandBufferCount = 1 };
    VK(vkAllocateCommandBuffers(d, &cmd_info, &s->cmd));
    VkFenceCreateInfo fence_info = { .sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO };
    VK(vkCreateFence(d, &fence_info, NULL, &s->fence));
    for (size_t i = 0; i < sizeof(properties.deviceName) && properties.deviceName[i]; ++i) {
        unsigned char c = (unsigned char)properties.deviceName[i];
        if (c < 0x20 || c >= 0x7f) properties.deviceName[i] = '?';
    }
    snprintf(info, BF_VULKAN_INFO, "%.*s (Vulkan %u.%u.%u, vendor 0x%04x device 0x%04x)",
             (int)sizeof(properties.deviceName), properties.deviceName, VK_VERSION_MAJOR(properties.apiVersion),
             VK_VERSION_MINOR(properties.apiVersion), VK_VERSION_PATCH(properties.apiVersion),
             properties.vendorID, properties.deviceID);
    status = BF_VK_OK;
    *session = s;

done:
    if (d) {
        vkDestroyShaderModule(d, vert, NULL);
        vkDestroyShaderModule(d, frag, NULL);
    }
    if (status == BF_VK_FAILED) snprintf(info, BF_VULKAN_INFO, "%s returned VkResult %d", step, (int)result);
    if (status != BF_VK_OK) bf_vulkan_session_close_v1(s);
    return status;
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_session_draw_v1(void *session, const float *vertices, uint64_t count,
    uint8_t *rgb, uint64_t rgb_size, char *info)
{
    ClaySession *s = session;
    if (s->pending) {
        snprintf(info, BF_VULKAN_INFO, "Clay session quarantined: previous submission completion unknown");
        return BF_VK_FAILED;
    }
    const uint64_t pixels = (uint64_t)s->extent.width * s->extent.height;
    if (!rgb || rgb_size != 3 * pixels || (count && !vertices) || count > BF_VULKAN_MAX_FLOATS || count % 12) {
        snprintf(info, BF_VULKAN_INFO, "invalid Clay buffer layout or dimensions");
        return BF_VK_FAILED;
    }
    VkDevice d = s->d;
    VkCommandBuffer cmd = s->cmd;
    VkResult result;
    const char *step;
    void *mapped = NULL;
    VkDeviceMemory mapped_memory = VK_NULL_HANDLE;
    VkMappedMemoryRange range = { .sType = VK_STRUCTURE_TYPE_MAPPED_MEMORY_RANGE, .size = VK_WHOLE_SIZE };
    // The previous frame is fully synchronized. Reset commands before releasing a referenced buffer.
    VK(vkResetCommandPool(d, s->pool, 0));
    if (count > s->capacity) {
        uint64_t capacity = 2 * s->capacity;
        if (capacity < count) capacity = count;
        if (capacity > BF_VULKAN_MAX_FLOATS) capacity = BF_VULKAN_MAX_FLOATS;
        free_host_buffer(d, &s->vb);
        s->capacity = 0;
        VK(host_buffer(d, &s->memory, capacity * sizeof(float), VK_BUFFER_USAGE_VERTEX_BUFFER_BIT, &s->vb));
        s->capacity = capacity;
    }
    if (count) {
        VK(vkMapMemory(d, s->vb.memory, 0, VK_WHOLE_SIZE, 0, &mapped));
        mapped_memory = s->vb.memory;
        memcpy(mapped, vertices, count * sizeof(float));
        if (!s->vb.coherent) {
            range.memory = s->vb.memory;
            VK(vkFlushMappedMemoryRanges(d, 1, &range));
        }
        vkUnmapMemory(d, s->vb.memory);
        mapped_memory = VK_NULL_HANDLE;
    }
    VkCommandBufferBeginInfo begin = { .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,
        .flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT };
    VK(vkBeginCommandBuffer(cmd, &begin));
    VkClearValue clear[] = {{.color.float32 = {28/255.0f, 31/255.0f, 38/255.0f, 1}}, {.depthStencil = {0, 0}}};
    VkRenderPassBeginInfo drawing = { .sType = VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO,
        .renderPass = s->pass, .framebuffer = s->fb,
        .renderArea = {{0, 0}, {s->extent.width, s->extent.height}}, .clearValueCount = 2, .pClearValues = clear };
    vkCmdBeginRenderPass(cmd, &drawing, VK_SUBPASS_CONTENTS_INLINE);
    if (count) {
        const VkDeviceSize offset = 0;
        vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, s->pipeline);
        vkCmdBindVertexBuffers(cmd, 0, 1, &s->vb.buffer, &offset);
        vkCmdDraw(cmd, (uint32_t)(count / 4), 1, 0, 0);
    }
    vkCmdEndRenderPass(cmd);
    VkBufferImageCopy copy = { .imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1}, .imageExtent = s->extent };
    vkCmdCopyImageToBuffer(cmd, s->color.image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, s->readback.buffer, 1, &copy);
    VkBufferMemoryBarrier host = { .sType = VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER,
        .srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT, .dstAccessMask = VK_ACCESS_HOST_READ_BIT,
        .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED, .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
        .buffer = s->readback.buffer, .size = VK_WHOLE_SIZE };
    vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_HOST_BIT, 0,
                         0, NULL, 1, &host, 0, NULL);
    VK(vkEndCommandBuffer(cmd));
    VkSubmitInfo submit = { .sType = VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &cmd };
    VK(vkResetFences(d, 1, &s->fence));
    VK(vkQueueSubmit(s->queue, 1, &submit, s->fence));
    s->pending = VK_TRUE;
    step = "vkWaitForFences";
    result = vkWaitForFences(d, 1, &s->fence, VK_TRUE, UINT64_MAX);
    if (result != VK_SUCCESS) {
        // One timed wait on the exact submission, not another unbounded idle wait.
        VkResult recovery = result;
        if (result != VK_ERROR_DEVICE_LOST)
            recovery = vkWaitForFences(d, 1, &s->fence, VK_TRUE, CLAY_RECOVERY_WAIT_NS);
        if (recovery == VK_SUCCESS || recovery == VK_ERROR_DEVICE_LOST) {
            s->pending = VK_FALSE;
        } else {
            snprintf(info, BF_VULKAN_INFO,
                "%s returned VkResult %d; recovery returned VkResult %d, Clay session quarantined until process exit",
                step, (int)result, (int)recovery);
            return BF_VK_FAILED;
        }
        goto done;
    }
    s->pending = VK_FALSE;
    VK(vkMapMemory(d, s->readback.memory, 0, VK_WHOLE_SIZE, 0, &mapped));
    mapped_memory = s->readback.memory;
    if (!s->readback.coherent) {
        range.memory = s->readback.memory;
        VK(vkInvalidateMappedMemoryRanges(d, 1, &range));
    }
    const uint8_t *rgba = mapped;
    for (uint64_t i = 0; i < pixels; ++i) memcpy(rgb + 3*i, rgba + 4*i, 3);
    vkUnmapMemory(d, mapped_memory);
    return BF_VK_OK;

done:
    if (mapped_memory) vkUnmapMemory(d, mapped_memory);
    snprintf(info, BF_VULKAN_INFO, "%s returned VkResult %d", step, (int)result);
    return BF_VK_FAILED;
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_draw_v1(uint32_t backend, uint32_t w, uint32_t h,
    const float *vertices, uint64_t count, uint8_t *rgb, uint64_t rgb_size, char *info)
{
    void *session = NULL;
    uint32_t status = bf_vulkan_session_open_v1(backend, w, h, &session, info);
    if (status != BF_VK_OK) return status;
    status = bf_vulkan_session_draw_v1(session, vertices, count, rgb, rgb_size, info);
    bf_vulkan_session_close_v1(session);
    return status;
}
