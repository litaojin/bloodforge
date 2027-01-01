#include <vulkan/vulkan.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "preview_vulkan.h"
#include "preview_sun.h"
#include <stddef.h>
#include "clay_vert.h"
#include "clay_frag.h"
#include "color_vert.h"
#include "color_frag.h"
#include "linear_depth_frag.h"
#include "object_ids_vert.h"
#include "object_ids_frag.h"
#include "camera_normals_vert.h"
#include "camera_normals_frag.h"
#include "lit_vert.h"
#include "lit_frag.h"
#include "lit_texture_vert.h"
#include "lit_texture_frag.h"
#include "lit_shadow_vert.h"
#include "lit_point_frag.h"
#include "lit_point_texture_frag.h"
#include "lit_mixed_frag.h"
#include "lit_mixed_texture_frag.h"
#include "lit_point_shadow_vert.h"
#include "lit_point_shadow_frag.h"
#include <float.h>
#include <math.h>

#define CLAY_COLOR VK_FORMAT_R8G8B8A8_UNORM
#define CLAY_DEPTH VK_FORMAT_D32_SFLOAT
#define COLOR_USAGE (VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_TRANSFER_SRC_BIT)
#define DEPTH_USAGE VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT
#define SHADOW_USAGE (DEPTH_USAGE | VK_IMAGE_USAGE_SAMPLED_BIT)
#define SHADOW_SIDE 2048u
#define POINT_SHADOW_SIDE 512u
#define POINT_SHADOW_FACES 6u
#define LIT_STAGES (VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT)
#define CLAY_RECOVERY_WAIT_NS UINT64_C(100000000)
#define LIT_REFRESH_WAIT_NS UINT64_C(120000000000)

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

static VkResult attachment_layers(VkDevice d, const VkPhysicalDeviceMemoryProperties *props,
    VkExtent3D extent, VkFormat format, VkImageUsageFlags usage, VkImageAspectFlags aspect,
    uint32_t layers, Attachment *out)
{
    VkImageCreateInfo image = { .sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,
        .flags = layers == 1 ? 0 : VK_IMAGE_CREATE_CUBE_COMPATIBLE_BIT,
        .imageType = VK_IMAGE_TYPE_2D, .format = format, .extent = extent, .mipLevels = 1,
        .arrayLayers = layers, .samples = VK_SAMPLE_COUNT_1_BIT, .tiling = VK_IMAGE_TILING_OPTIMAL,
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
        .image = out->image, .viewType = layers == 1 ? VK_IMAGE_VIEW_TYPE_2D : VK_IMAGE_VIEW_TYPE_CUBE,
        .format = format, .subresourceRange = { aspect, 0, 1, 0, layers } };
    return vkCreateImageView(d, &view, NULL, &out->view);
}

static VkResult attachment(VkDevice d, const VkPhysicalDeviceMemoryProperties *props,
    VkExtent3D extent, VkFormat format, VkImageUsageFlags usage, VkImageAspectFlags aspect, Attachment *out)
{
    return attachment_layers(d, props, extent, format, usage, aspect, 1, out);
}

static VkBool32 supports_image(VkPhysicalDevice p, VkFormat format, VkImageUsageFlags usage,
    uint32_t w, uint32_t h, uint32_t layers)
{
    VkImageFormatProperties f;
    return vkGetPhysicalDeviceImageFormatProperties(p, format, VK_IMAGE_TYPE_2D,
        VK_IMAGE_TILING_OPTIMAL, usage, layers == 1 ? 0 : VK_IMAGE_CREATE_CUBE_COMPATIBLE_BIT, &f) == VK_SUCCESS &&
        w <= f.maxExtent.width && h <= f.maxExtent.height && layers <= f.maxArrayLayers &&
        (f.sampleCounts & VK_SAMPLE_COUNT_1_BIT);
}

static VkResult select_device(VkInstance instance, uint32_t backend, uint32_t w, uint32_t h,
    VkFormat color_format, VkBool32 sun_shadow, VkBool32 cube_shadow,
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
            !supports_image(p, color_format, COLOR_USAGE, w, h, 1) ||
            !supports_image(p, CLAY_DEPTH, DEPTH_USAGE, w, h, 1)) continue;
        const uint32_t shadow_side = sun_shadow ? SHADOW_SIDE : cube_shadow ? POINT_SHADOW_SIDE : 0;
        if (shadow_side > l->maxFramebufferWidth || shadow_side > l->maxFramebufferHeight ||
            shadow_side > l->maxViewportDimensions[0] || shadow_side > l->maxViewportDimensions[1]) continue;
        if (sun_shadow && !supports_image(p, CLAY_DEPTH, SHADOW_USAGE, SHADOW_SIDE, SHADOW_SIDE, 1)) continue;
        if (cube_shadow && (POINT_SHADOW_SIDE > l->maxImageDimensionCube ||
            !supports_image(p, CLAY_DEPTH, SHADOW_USAGE, POINT_SHADOW_SIDE, POINT_SHADOW_SIDE, POINT_SHADOW_FACES))) continue;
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

typedef enum { RASTER_CLAY, RASTER_COLOR, RASTER_LINEAR_DEPTH, RASTER_OBJECT_IDS, RASTER_CAMERA_NORMALS,
               RASTER_LIT, RASTER_LIT_TEXTURE, RASTER_PROJECT_LIT_TEXTURE, RASTER_LIT_POINT,
               RASTER_LIT_POINT_TEXTURE, RASTER_LIT_MIXED, RASTER_LIT_MIXED_TEXTURE } RasterMode;

static VkBool32 lit_mixed_mode(RasterMode mode)
{
    return mode == RASTER_LIT_MIXED || mode == RASTER_LIT_MIXED_TEXTURE;
}

static VkBool32 lit_point_mode(RasterMode mode)
{
    return mode == RASTER_LIT_POINT || mode == RASTER_LIT_POINT_TEXTURE;
}

static VkBool32 lit_texture_mode(RasterMode mode)
{
    return mode == RASTER_LIT_TEXTURE || mode == RASTER_PROJECT_LIT_TEXTURE ||
           mode == RASTER_LIT_POINT_TEXTURE || mode == RASTER_LIT_MIXED_TEXTURE;
}

static VkBool32 lit_mode(RasterMode mode)
{
    return mode == RASTER_LIT || lit_point_mode(mode) || lit_texture_mode(mode) || lit_mixed_mode(mode);
}

static const char *raster_name(RasterMode mode)
{
    return lit_mode(mode) ? "lit Color" : mode == RASTER_COLOR ? "Color" : mode == RASTER_LINEAR_DEPTH ? "linear depth" :
        mode == RASTER_OBJECT_IDS ? "object IDs" : mode == RASTER_CAMERA_NORMALS ? "camera normals" : "Clay";
}

static uint32_t vertex_stride(RasterMode mode)
{
    return mode == RASTER_COLOR ? BF_VULKAN_COLOR_STRIDE :
        lit_texture_mode(mode) ? BF_VULKAN_LIT_TEXTURE_STRIDE :
        mode == RASTER_CAMERA_NORMALS ? BF_VULKAN_NORMAL_STRIDE : 4;
}

typedef struct {
    Attachment image;
    VkRenderPass pass;
    VkFramebuffer fb[POINT_SHADOW_FACES];
    VkImageView face[POINT_SHADOW_FACES];
    VkPipeline pipeline;
    VkSampler sampler;
} LitShadow;

typedef struct {
    VkInstance instance;
    VkDevice d;
    VkQueue queue;
    VkPhysicalDeviceMemoryProperties memory;
    VkRenderPass pass;
    VkFramebuffer fb;
    VkPipelineLayout layout;
    VkPipeline pipeline;
    VkDescriptorSetLayout images_layout;
    VkDescriptorPool images_pool;
    VkDescriptorSet images_set;
    VkCommandPool pool;
    VkCommandBuffer cmd;
    VkFence fence;
    VkBool32 pending;
    VkBool32 shadow_update_failed;
    RasterMode mode;
    uint8_t image_present[BF_PREVIEW_TEXTURE_LIMIT];
    Attachment color, depth;
    LitShadow shadow, mixed_cube;
    float light[16];
    float mixed_lights[12]; // std140: sun RGB, point XYZ/range, point RGB/near
    double sun_toward[3];
    VkBool32 saved_sun;
    uint32_t lit_vertices;
    HostBuffer vb, readback, images, mixed_uniform;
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

static void free_shadow(VkDevice d, const LitShadow *shadow)
{
    vkDestroyPipeline(d, shadow->pipeline, NULL);
    for (uint32_t i = 0; i < POINT_SHADOW_FACES; ++i) {
        vkDestroyFramebuffer(d, shadow->fb[i], NULL);
        vkDestroyImageView(d, shadow->face[i], NULL);
    }
    vkDestroyRenderPass(d, shadow->pass, NULL);
    vkDestroySampler(d, shadow->sampler, NULL);
    free_attachment(d, &shadow->image);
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
        vkDestroyDescriptorPool(d, s->images_pool, NULL);
        vkDestroyDescriptorSetLayout(d, s->images_layout, NULL);
        vkDestroyFramebuffer(d, s->fb, NULL);
        vkDestroyRenderPass(d, s->pass, NULL);
        free_shadow(d, &s->shadow);
        if (lit_mixed_mode(s->mode)) free_shadow(d, &s->mixed_cube);
        free_host_buffer(d, &s->vb);
        free_host_buffer(d, &s->readback);
        free_host_buffer(d, &s->images);
        if (lit_mixed_mode(s->mode)) free_host_buffer(d, &s->mixed_uniform);
        free_attachment(d, &s->color);
        free_attachment(d, &s->depth);
        vkDestroyDevice(d, NULL);
    }
    if (s->instance) vkDestroyInstance(s->instance, NULL);
    free(s);
}

#include "preview_vulkan_lit.h"

static uint32_t session_open(uint32_t backend, uint32_t w, uint32_t h, RasterMode mode,
    const float *sun_radiance, void **session, char *info)
{
    const VkBool32 is_color = mode == RASTER_COLOR;
    const VkBool32 textured_lit = lit_texture_mode(mode);
    const VkBool32 is_lit = lit_mode(mode), point = lit_point_mode(mode), mixed = lit_mixed_mode(mode);
    const VkBool32 is_depth = mode == RASTER_LINEAR_DEPTH;
    const VkBool32 is_ids = mode == RASTER_OBJECT_IDS;
    const VkBool32 is_normals = mode == RASTER_CAMERA_NORMALS;
    const VkFormat color_format = is_normals ? VK_FORMAT_R32G32B32A32_SFLOAT :
        is_ids ? VK_FORMAT_R32_UINT : is_depth ? VK_FORMAT_R32_SFLOAT : CLAY_COLOR;
    const uint64_t pixels = (uint64_t)w * h;
    *session = NULL;
    if ((backend != 1 && backend != 2) || !w || !h || w > 8192 || h > 8192 ||
        pixels > 16777216) {
        snprintf(info, BF_VULKAN_INFO, "invalid %s buffer layout or dimensions", raster_name(mode));
        return BF_VK_FAILED;
    }
    ClaySession *s = calloc(1, sizeof(*s));
    if (!s) {
        snprintf(info, BF_VULKAN_INFO, "unable to allocate a %s session", raster_name(mode));
        return BF_VK_FAILED;
    }
    s->mode = mode;
    VkPhysicalDevice p = VK_NULL_HANDLE;
    VkDevice d = VK_NULL_HANDLE;
    uint32_t family = 0;
    VkPhysicalDeviceProperties properties;
    VkShaderModule vert = VK_NULL_HANDLE, frag = VK_NULL_HANDLE;
    uint32_t status = BF_VK_FAILED;
    VkResult result;
    const char *step;

    VkApplicationInfo app = { .sType = VK_STRUCTURE_TYPE_APPLICATION_INFO,
        .pApplicationName = is_normals ? "BloodForge Camera Normals" :
            is_ids ? "BloodForge Object IDs" : is_depth ? "BloodForge Linear Depth" :
            is_lit ? "BloodForge Lit Color" : is_color ? "BloodForge Color" : "BloodForge Clay",
        .apiVersion = VK_API_VERSION_1_0 };
    VkInstanceCreateInfo instance_info = { .sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,
        .pApplicationInfo = &app };
    VK(vkCreateInstance(&instance_info, NULL, &s->instance));
    VK(select_device(s->instance, backend, w, h, color_format,
                     is_lit && !point, point || mixed, &p, &properties, &family));
    if (!p) {
        status = BF_VK_NO_DEVICE;
        snprintf(info, BF_VULKAN_INFO, "%s", is_ids ? "graphics queue and R32_UINT/D32_SFLOAT attachments required"
                                                     : is_depth ? "graphics queue and R32_SFLOAT/D32_SFLOAT attachments required"
                                                     : is_normals ? "graphics queue and RGBA32_SFLOAT/D32_SFLOAT attachments required"
                                                  : mixed ? "graphics queue and sampled D32 directional and cube shadow attachments required"
                                                  : point ? "graphics queue and sampled D32 cube shadow attachment required"
                                                  : is_lit ? "graphics queue and sampled D32 shadow attachment required"
                                                       : "graphics queue and offscreen color/depth formats required");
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
    VK(attachment(d, &s->memory, s->extent, color_format, COLOR_USAGE, VK_IMAGE_ASPECT_COLOR_BIT, &s->color));
    VK(attachment(d, &s->memory, s->extent, CLAY_DEPTH, DEPTH_USAGE, VK_IMAGE_ASPECT_DEPTH_BIT, &s->depth));
    VK(host_buffer(d, &s->memory, pixels * (is_normals ? 16 : 4), VK_BUFFER_USAGE_TRANSFER_DST_BIT, &s->readback));

    VkAttachmentDescription attachments[] = {
        { .format = color_format, .samples = VK_SAMPLE_COUNT_1_BIT, .loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR,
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
        .codeSize = textured_lit ? sizeof(bf_lit_texture_vert) : is_lit ? sizeof(bf_lit_vert) : is_normals ? sizeof(bf_camera_normals_vert) :
            is_ids ? sizeof(bf_object_ids_vert) : is_color ? sizeof(bf_color_vert) : sizeof(bf_clay_vert),
        .pCode = textured_lit ? bf_lit_texture_vert : is_lit ? bf_lit_vert : is_normals ? bf_camera_normals_vert :
            is_ids ? bf_object_ids_vert : is_color ? bf_color_vert : bf_clay_vert };
    VK(vkCreateShaderModule(d, &shader, NULL, &vert));
    shader.codeSize = textured_lit ? sizeof(bf_lit_texture_frag) : is_lit ? sizeof(bf_lit_frag) : is_normals ? sizeof(bf_camera_normals_frag) :
        is_ids ? sizeof(bf_object_ids_frag) : is_depth ? sizeof(bf_linear_depth_frag) :
        is_color ? sizeof(bf_color_frag) : sizeof(bf_clay_frag);
    shader.pCode = textured_lit ? bf_lit_texture_frag : is_lit ? bf_lit_frag : is_normals ? bf_camera_normals_frag : is_ids ? bf_object_ids_frag :
        is_depth ? bf_linear_depth_frag : is_color ? bf_color_frag : bf_clay_frag;
    if (mixed) {
        shader.codeSize = textured_lit ? sizeof(bf_lit_mixed_texture_frag) : sizeof(bf_lit_mixed_frag);
        shader.pCode = textured_lit ? bf_lit_mixed_texture_frag : bf_lit_mixed_frag;
    } else if (point) {
        shader.codeSize = textured_lit ? sizeof(bf_lit_point_texture_frag) : sizeof(bf_lit_point_frag);
        shader.pCode = textured_lit ? bf_lit_point_texture_frag : bf_lit_point_frag;
    }
    VK(vkCreateShaderModule(d, &shader, NULL, &frag));
    VkPipelineShaderStageCreateInfo stages[] = {
        { .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
          .stage = VK_SHADER_STAGE_VERTEX_BIT, .module = vert, .pName = "main" },
        { .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
          .stage = VK_SHADER_STAGE_FRAGMENT_BIT, .module = frag, .pName = "main" }
    };
    // Keep the single Sun lane specialized. Mixed lights use their own
    // uniform buffer so the camera and fit stay within 128 push bytes.
    struct LitSpecialization { float rgb[3]; VkBool32 enabled, tint; } sun = {0};
    VkSpecializationMapEntry sun_entries[] = {
        {0, 0, sizeof(float)}, {1, sizeof(float), sizeof(float)},
        {2, 2 * sizeof(float), sizeof(float)}, {3, offsetof(struct LitSpecialization, enabled), sizeof(VkBool32)},
        {4, offsetof(struct LitSpecialization, tint), sizeof(VkBool32)}
    };
    VkSpecializationInfo sun_info = {mode == RASTER_PROJECT_LIT_TEXTURE ? 5u : 4u, sun_entries, sizeof(sun), &sun};
    if (mixed && textured_lit) {
        sun.tint = VK_TRUE;
        sun_info.mapEntryCount = 1;
        sun_info.pMapEntries = &sun_entries[4];
        stages[1].pSpecializationInfo = &sun_info;
    } else if (sun_radiance) {
        memcpy(sun.rgb, sun_radiance, sizeof(sun.rgb));
        sun.enabled = VK_TRUE;
        sun.tint = mode == RASTER_PROJECT_LIT_TEXTURE;
        stages[1].pSpecializationInfo = &sun_info;
    }
    VkVertexInputBindingDescription binding = {0, vertex_stride(mode) * sizeof(float),
        VK_VERTEX_INPUT_RATE_VERTEX};
    VkVertexInputAttributeDescription attrs[] = {
        {0, 0, VK_FORMAT_R32G32B32A32_SFLOAT, 0}, {1, 0, VK_FORMAT_R32G32B32A32_SFLOAT, 4 * sizeof(float)}
    };
    if (is_ids) {
        attrs[0].format = VK_FORMAT_R32G32B32_SFLOAT;
        attrs[1] = (VkVertexInputAttributeDescription){1, 0, VK_FORMAT_R32_UINT, 3 * sizeof(float)};
    }
    if (is_normals) {
        attrs[0].format = VK_FORMAT_R32G32B32_SFLOAT;
        attrs[1] = (VkVertexInputAttributeDescription){1, 0, VK_FORMAT_R32G32B32_SFLOAT, 3 * sizeof(float)};
    }
    if (textured_lit) attrs[1].format = VK_FORMAT_R32G32B32_SFLOAT;
    VkPipelineVertexInputStateCreateInfo input = { .sType = VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO,
        .vertexBindingDescriptionCount = 1, .pVertexBindingDescriptions = &binding,
        .vertexAttributeDescriptionCount = (is_color || is_ids || is_normals || textured_lit) ? 2 : 1, .pVertexAttributeDescriptions = attrs };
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
    VkPipelineColorBlendAttachmentState blend_att = { .colorWriteMask = VK_COLOR_COMPONENT_R_BIT | ((is_depth || is_ids) ? 0 :
        VK_COLOR_COMPONENT_G_BIT | VK_COLOR_COMPONENT_B_BIT | VK_COLOR_COMPONENT_A_BIT) };
    VkPipelineColorBlendStateCreateInfo blend = { .sType = VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO,
        .attachmentCount = 1, .pAttachments = &blend_att };
    VkPipelineLayoutCreateInfo layout_info = { .sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO };
    VkPushConstantRange matrices = {LIT_STAGES, 0, 128}; // Vulkan 1.0 guaranteed minimum
    if (is_lit) {
        layout_info.pushConstantRangeCount = 1;
        layout_info.pPushConstantRanges = &matrices;
        ds.depthCompareOp = VK_COMPARE_OP_LESS;
    }
    if (is_color || is_lit) {
        VkDescriptorSetLayoutBinding images[] = {
            {0, is_lit ? VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER : VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
             1, VK_SHADER_STAGE_FRAGMENT_BIT, NULL},
            {1, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1, VK_SHADER_STAGE_FRAGMENT_BIT, NULL},
            {2, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, 1, VK_SHADER_STAGE_FRAGMENT_BIT, NULL},
            {3, VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, 1, VK_SHADER_STAGE_FRAGMENT_BIT, NULL}
        };
        if (mixed && !textured_lit) {
            images[1] = images[2];
            images[2] = images[3];
        }
        VkDescriptorSetLayoutCreateInfo descriptor = { .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO,
            .bindingCount = 1u + textured_lit + 2u*mixed, .pBindings = images };
        VK(vkCreateDescriptorSetLayout(d, &descriptor, NULL, &s->images_layout));
        layout_info.setLayoutCount = 1;
        layout_info.pSetLayouts = &s->images_layout;
    }
    VK(vkCreatePipelineLayout(d, &layout_info, NULL, &s->layout));
    VkGraphicsPipelineCreateInfo pipe_info = { .sType = VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO,
        .stageCount = 2, .pStages = stages, .pVertexInputState = &input, .pInputAssemblyState = &assembly,
        .pViewportState = &vp, .pRasterizationState = &rast, .pMultisampleState = &ms,
        .pDepthStencilState = &ds, .pColorBlendState = &blend, .layout = s->layout, .renderPass = s->pass };
    VK(vkCreateGraphicsPipelines(d, VK_NULL_HANDLE, 1, &pipe_info, NULL, &s->pipeline));
    if (is_lit) {
        VK(setup_lit_shadow(s, &pipe_info, &s->shadow, point));
        if (mixed) VK(setup_lit_shadow(s, &pipe_info, &s->mixed_cube, VK_TRUE));
        VK(bind_lit_shadows(s));
    }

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
uint32_t bf_vulkan_session_open_v1(uint32_t backend, uint32_t w, uint32_t h, void **session, char *info)
{
    return session_open(backend, w, h, RASTER_CLAY, NULL, session, info);
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_depth_session_open_v1(uint32_t backend, uint32_t w, uint32_t h, void **session, char *info)
{
    return session_open(backend, w, h, RASTER_LINEAR_DEPTH, NULL, session, info);
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_ids_session_open_v1(uint32_t backend, uint32_t w, uint32_t h, void **session, char *info)
{
    return session_open(backend, w, h, RASTER_OBJECT_IDS, NULL, session, info);
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_normals_session_open_v1(uint32_t backend, uint32_t w, uint32_t h, void **session, char *info)
{
    return session_open(backend, w, h, RASTER_CAMERA_NORMALS, NULL, session, info);
}

/* One compact, shader-readable store for the referenced decoded images.
 * Metadata and each padded RGB byte span start at a uint32 word boundary. The
 * bounded worst-case size (~96 MiB) fits the Vulkan 1.0 minimum SSBO range. */
static uint32_t stage_color_images(ClaySession *s, const BfVulkanColorImage *images, uint32_t count, char *info)
{
    uint32_t header[3 * BF_PREVIEW_TEXTURE_LIMIT] = {0};
    const uint32_t header_size = count ? 3 * count * sizeof(uint32_t) : sizeof(uint32_t);
    uint32_t size = header_size;
    uint64_t texels = 0;
    for (uint32_t i = 0; i < count; ++i) {
        const BfVulkanColorImage *im = &images[i];
        if (!im->rgb) continue;
        const uint64_t pixels = (uint64_t)im->w * im->h;
        if (!pixels || pixels > BF_PREVIEW_TEXELS_LIMIT - texels) {
            snprintf(info, BF_VULKAN_INFO, "invalid or over-budget Color texture extent");
            return BF_VK_FAILED;
        }
        texels += pixels;
        s->image_present[i] = 1;
        header[3*i] = size;
        header[3*i+1] = im->w;
        header[3*i+2] = im->h;
        size += (3 * (uint32_t)pixels + 3) & ~3u;
    }
    const VkDevice d = s->d;
    VkResult result;
    const char *step;
    void *mapped = NULL;
    VK(host_buffer(d, &s->memory, size, VK_BUFFER_USAGE_STORAGE_BUFFER_BIT, &s->images));
    VK(vkMapMemory(d, s->images.memory, 0, VK_WHOLE_SIZE, 0, &mapped));
    memcpy(mapped, header, header_size);
    for (uint32_t i = 0; i < count; ++i) {
        if (!images[i].rgb) continue;
        const uint32_t bytes = 3 * images[i].w * images[i].h;
        uint8_t *dst = (uint8_t *)mapped + header[3*i];
        memcpy(dst, images[i].rgb, bytes);
        memset(dst + bytes, 0, (4 - (bytes & 3u)) & 3u);
#if __BYTE_ORDER__ == __ORDER_BIG_ENDIAN__
        // Shader extracts low bytes first from each native uint32 word.
        for (uint32_t j = 0; j < bytes; j += 4) {
            uint32_t word;
            memcpy(&word, dst + j, 4);
            word = __builtin_bswap32(word);
            memcpy(dst + j, &word, 4);
        }
#endif
    }
    if (!s->images.coherent) {
        VkMappedMemoryRange range = { .sType = VK_STRUCTURE_TYPE_MAPPED_MEMORY_RANGE,
            .memory = s->images.memory, .size = VK_WHOLE_SIZE };
        VK(vkFlushMappedMemoryRanges(d, 1, &range));
    }
    vkUnmapMemory(d, s->images.memory);
    mapped = NULL;
    if (s->mode == RASTER_COLOR) {
        VkDescriptorPoolSize storage = {VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1};
        VkDescriptorPoolCreateInfo pool = { .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
            .maxSets = 1, .poolSizeCount = 1, .pPoolSizes = &storage };
        VK(vkCreateDescriptorPool(d, &pool, NULL, &s->images_pool));
        VkDescriptorSetAllocateInfo allocate = { .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
            .descriptorPool = s->images_pool, .descriptorSetCount = 1, .pSetLayouts = &s->images_layout };
        VK(vkAllocateDescriptorSets(d, &allocate, &s->images_set));
    }
    VkDescriptorBufferInfo buffer = {s->images.buffer, 0, size};
    VkWriteDescriptorSet write = { .sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET,
        .dstSet = s->images_set, .dstBinding = lit_texture_mode(s->mode),
        .descriptorCount = 1, .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
        .pBufferInfo = &buffer };
    vkUpdateDescriptorSets(d, 1, &write, 0, NULL);
    return BF_VK_OK;
done:
    if (mapped) vkUnmapMemory(d, s->images.memory);
    snprintf(info, BF_VULKAN_INFO, "Color image staging: %s returned VkResult %d", step, (int)result);
    return BF_VK_FAILED;
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_color_session_open_v1(uint32_t backend, uint32_t w, uint32_t h,
    const BfVulkanColorImage *images, uint32_t image_count, void **session, char *info)
{
    *session = NULL;
    if (image_count > BF_PREVIEW_TEXTURE_LIMIT || (image_count && !images)) {
        snprintf(info, BF_VULKAN_INFO, "invalid Color image table");
        return BF_VK_FAILED;
    }
    uint32_t status = session_open(backend, w, h, RASTER_COLOR, NULL, session, info);
    if (status != BF_VK_OK) return status;
    status = stage_color_images(*session, images, image_count, info);
    if (status != BF_VK_OK) {
        bf_vulkan_session_close_v1(*session);
        *session = NULL;
    }
    return status;
}

static uint32_t submit_and_wait(ClaySession *s, uint64_t timeout_ns, char *info)
{
    VkDevice d = s->d;
    VkSubmitInfo submit = { .sType = VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &s->cmd };
    VkResult result;
    const char *step;
    VK(vkResetFences(d, 1, &s->fence));
    VK(vkQueueSubmit(s->queue, 1, &submit, s->fence));
    s->pending = VK_TRUE;
    step = "vkWaitForFences";
    result = vkWaitForFences(d, 1, &s->fence, VK_TRUE, timeout_ns);
    if (result != VK_SUCCESS) {
        // One timed wait on the exact submission, not another unbounded idle wait.
        VkResult recovery = result;
        if (result != VK_ERROR_DEVICE_LOST)
            recovery = vkWaitForFences(d, 1, &s->fence, VK_TRUE, CLAY_RECOVERY_WAIT_NS);
        if (recovery == VK_SUCCESS || recovery == VK_ERROR_DEVICE_LOST) s->pending = VK_FALSE;
        else {
            snprintf(info, BF_VULKAN_INFO,
                "%s returned VkResult %d; recovery returned VkResult %d, %s session quarantined until process exit",
                step, (int)result, (int)recovery, raster_name(s->mode));
            return BF_VK_QUARANTINED;
        }
        goto done;
    }
    s->pending = VK_FALSE;
    return BF_VK_OK;
done:
    snprintf(info, BF_VULKAN_INFO, "%s returned VkResult %d", step, (int)result);
    return BF_VK_FAILED;
}

static uint32_t upload_lit(ClaySession *s, const float *vertices, uint64_t count, const float light[16],
    const float *mixed_point, uint64_t timeout_ns, char *info)
{
    void *mapped = NULL;
    VkDevice d = s->d;
    VkResult result;
    const char *step;
    if (count) {
        if (!s->vb.buffer) {
            VK(host_buffer(d, &s->memory, count*sizeof(float), VK_BUFFER_USAGE_VERTEX_BUFFER_BIT, &s->vb));
        }
        VK(vkMapMemory(d, s->vb.memory, 0, VK_WHOLE_SIZE, 0, &mapped));
        memcpy(mapped, vertices, count*sizeof(float));
        if (!s->vb.coherent) {
            VkMappedMemoryRange range = { .sType = VK_STRUCTURE_TYPE_MAPPED_MEMORY_RANGE,
                .memory = s->vb.memory, .size = VK_WHOLE_SIZE };
            VK(vkFlushMappedMemoryRanges(d, 1, &range));
        }
        vkUnmapMemory(d, s->vb.memory);
        mapped = NULL;
    }
    // A light-only refresh redraws the shadow from the resident vertex buffer.
    const uint32_t vertex_count = count ? (uint32_t)(count/vertex_stride(s->mode)) : s->lit_vertices;
    VK(vkResetCommandPool(d, s->pool, 0));
    VkCommandBufferBeginInfo begin = { .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,
        .flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT };
    VK(vkBeginCommandBuffer(s->cmd, &begin));
    if (lit_point_mode(s->mode)) record_point_shadow(s, &s->shadow, vertex_count, light);
    else if (light) record_lit_shadow(s, vertex_count, light);
    if (mixed_point) record_point_shadow(s, &s->mixed_cube, vertex_count, mixed_point);
    VK(vkEndCommandBuffer(s->cmd));
    const uint32_t status = submit_and_wait(s, timeout_ns, info);
    if (status == BF_VK_OK) {
        s->lit_vertices = vertex_count;
        if (light) memcpy(s->light, light, sizeof(s->light));
    }
    return status;
done:
    if (mapped) vkUnmapMemory(d, s->vb.memory);
    snprintf(info, BF_VULKAN_INFO, "%s returned VkResult %d", step, (int)result);
    return BF_VK_FAILED;
}

static VkBool32 lit_input_valid(const float *vertices, uint64_t count, uint32_t stride,
    const double *toward, float *projection, const BfVulkanColorImage *images, uint32_t image_count, char *info)
{
    if (count > 1000000u * 3u * stride || count % (3 * stride) || (count && !vertices) ||
        !lit_shadow_projection(vertices, count, stride, toward, projection)) {
        snprintf(info, BF_VULKAN_INFO, "invalid lit Color world geometry");
        return VK_FALSE;
    }
    if (images) {
        for (uint64_t i = 0; i < count; i += stride) {
            const float id = vertices[i+6];
            if (!isfinite(vertices[i+4]) || fabsf(vertices[i+4]) > 2e12f ||
                !isfinite(vertices[i+5]) || fabsf(vertices[i+5]) > 2e12f ||
                (id != 0 && (!(id >= 1 && id <= image_count) || id != (uint32_t)id || !images[(uint32_t)id-1].rgb))) {
                snprintf(info, BF_VULKAN_INFO, "invalid lit Color corner UV or image ID");
                return VK_FALSE;
            }
        }
    }
    return VK_TRUE;
}

static uint32_t lit_session_open(uint32_t backend, uint32_t w, uint32_t h,
    const float *vertices, uint64_t count, const double *sun,
    const BfVulkanColorImage *images, uint32_t image_count, RasterMode mode, void **session, char *info)
{
    float light[16];
    double toward[3];
    float radiance[3];
    *session = NULL;
    if (sun && !bf_preview_sun(sun, toward, radiance)) {
        snprintf(info, BF_VULKAN_INFO, "invalid saved Sun direction or radiance");
        return BF_VK_FAILED;
    }
    if (!lit_input_valid(vertices, count, vertex_stride(mode), sun ? toward : NULL, light, images, image_count, info))
        return BF_VK_FAILED;
    void *raw = NULL;
    uint32_t status = session_open(backend, w, h, mode, sun ? radiance : NULL, &raw, info);
    if (status != BF_VK_OK) return status;
    ClaySession *s = raw;
    if (sun) {
        s->saved_sun = VK_TRUE;
        memcpy(s->sun_toward, toward, sizeof(toward));
    }
    if (images) status = stage_color_images(s, images, image_count, info);
    if (status == BF_VK_OK) status = upload_lit(s, vertices, count, light, NULL, UINT64_MAX, info);
    if (status == BF_VK_OK) *session = s;
    else bf_vulkan_session_close_v1(s);
    return status;
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_lit_session_open_v1(uint32_t backend, uint32_t w, uint32_t h,
    const float *vertices, uint64_t count, void **session, char *info)
{
    return lit_session_open(backend, w, h, vertices, count, NULL, NULL, 0, RASTER_LIT, session, info);
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_lit_sun_session_open_v1(uint32_t backend, uint32_t w, uint32_t h,
    const float *vertices, uint64_t count, const double *sun, void **session, char *info)
{
    if (!sun) {
        *session = NULL;
        snprintf(info, BF_VULKAN_INFO, "missing saved Sun packet");
        return BF_VK_FAILED;
    }
    return lit_session_open(backend, w, h, vertices, count, sun, NULL, 0, RASTER_LIT, session, info);
}

static VkBool32 lit_point_packet(const double *point, float light[16], char *info)
{
    if (!point || !(point[6] >= 0 && isfinite(point[6]))) goto bad_light;
    // Match EGL's input bounds and GLfloat caps, retaining tiny positive
    // ranges instead of rounding them to the omitted-range sentinel.
    for (int i = 0; i < 3; ++i) {
        if (!(fabs(point[i]) <= 1e13) || !(point[3+i] >= 0 && isfinite(point[3+i]))) goto bad_light;
        light[i] = (float)point[i];
        light[4+i] = (float)fmin(point[3+i], FLT_MAX/128);
    }
    light[3] = point[6] == 0 ? 0 : (float)fmin(fmax(point[6], FLT_MIN), FLT_MAX);
    light[7] = (float)point_shadow_near(light[3]);
    return VK_TRUE;
bad_light:
    snprintf(info, BF_VULKAN_INFO, "invalid project point light position, radiance or range");
    return VK_FALSE;
}

static uint32_t write_mixed_lights(ClaySession *s, const float packet[12], char *info)
{
    void *mapped;
    VkDeviceMemory memory = s->mixed_uniform.memory;
    VkResult result = vkMapMemory(s->d, memory, 0, VK_WHOLE_SIZE, 0, &mapped);
    if (result != VK_SUCCESS) {
        snprintf(info, BF_VULKAN_INFO, "mixed light uniform map returned VkResult %d", (int)result);
        return BF_VK_FAILED;
    }
    memcpy(mapped, packet, sizeof(s->mixed_lights));
    if (!s->mixed_uniform.coherent) {
        VkMappedMemoryRange range = { .sType = VK_STRUCTURE_TYPE_MAPPED_MEMORY_RANGE,
            .memory = memory, .size = VK_WHOLE_SIZE };
        result = vkFlushMappedMemoryRanges(s->d, 1, &range);
    }
    vkUnmapMemory(s->d, memory);
    if (result != VK_SUCCESS) {
        snprintf(info, BF_VULKAN_INFO, "mixed light uniform flush returned VkResult %d", (int)result);
        return BF_VK_FAILED;
    }
    return BF_VK_OK;
}

/* Uses the same call shape as textured lit v1, with six directional values
 * followed by seven point values. An empty atlas selects the solid lane. */
__attribute__((visibility("default")))
uint32_t bf_vulkan_lit_mixed_session_open_v1(uint32_t backend, uint32_t w, uint32_t h,
    const float *vertices, uint64_t count, const double *lights,
    const BfVulkanColorImage *images, uint32_t image_count, void **session, char *info)
{
    *session = NULL;
    if (!count || image_count > BF_PREVIEW_TEXTURE_LIMIT || (!!images != !!image_count)) {
        snprintf(info, BF_VULKAN_INFO, "invalid mixed lit Color geometry or image table");
        return BF_VK_FAILED;
    }
    float sun[16], point[16] = {0}, radiance[3];
    double toward[3];
    if (!lights || !bf_preview_sun(lights, toward, radiance)) {
        snprintf(info, BF_VULKAN_INFO, "invalid project directional light direction or radiance");
        return BF_VK_FAILED;
    }
    const RasterMode mode = images ? RASTER_LIT_MIXED_TEXTURE : RASTER_LIT_MIXED;
    if (!lit_point_packet(lights+6, point, info) ||
        !lit_input_valid(vertices, count, vertex_stride(mode), toward, sun, images, image_count, info))
        return BF_VK_FAILED;
    void *raw = NULL;
    uint32_t status = session_open(backend, w, h, mode, NULL, &raw, info);
    if (status != BF_VK_OK) return status;
    ClaySession *s = raw;
    float packet[12] = {radiance[0], radiance[1], radiance[2], 0};
    memcpy(packet+4, point, 8*sizeof(float));
    if (images) status = stage_color_images(s, images, image_count, info);
    if (status == BF_VK_OK) status = write_mixed_lights(s, packet, info);
    if (status == BF_VK_OK) status = upload_lit(s, vertices, count, sun, point, LIT_REFRESH_WAIT_NS, info);
    if (status == BF_VK_OK) {
        memcpy(s->sun_toward, toward, sizeof(toward));
        memcpy(s->mixed_lights, packet, sizeof(packet));
        *session = s;
    }
    else bf_vulkan_session_close_v1(s);
    return status;
}

static uint32_t lit_point_session_open(uint32_t backend, uint32_t w, uint32_t h,
    const float *vertices, uint64_t count, const double *point,
    const BfVulkanColorImage *images, uint32_t image_count, void **session, char *info)
{
    *session = NULL;
    float light[16] = {0};
    if (!lit_point_packet(point, light, info)) return BF_VK_FAILED;
    if (!count) {
        snprintf(info, BF_VULKAN_INFO, "invalid lit Color world geometry");
        return BF_VK_FAILED;
    }
    const RasterMode mode = images ? RASTER_LIT_POINT_TEXTURE : RASTER_LIT_POINT;
    if (!lit_input_valid(vertices, count, vertex_stride(mode), NULL, NULL, images, image_count, info))
        return BF_VK_FAILED;
    void *raw = NULL;
    uint32_t status = session_open(backend, w, h, mode, NULL, &raw, info);
    if (status != BF_VK_OK) return status;
    ClaySession *s = raw;
    if (images) status = stage_color_images(s, images, image_count, info);
    if (status == BF_VK_OK) status = upload_lit(s, vertices, count, light, NULL, LIT_REFRESH_WAIT_NS, info);
    if (status == BF_VK_OK) *session = s;
    else bf_vulkan_session_close_v1(s);
    return status;
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_lit_point_session_open_v1(uint32_t backend, uint32_t w, uint32_t h,
    const float *vertices, uint64_t count, const double *point, void **session, char *info)
{
    return lit_point_session_open(backend, w, h, vertices, count, point, NULL, 0, session, info);
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_lit_point_texture_session_open_v1(uint32_t backend, uint32_t w, uint32_t h,
    const float *vertices, uint64_t count, const double *point,
    const BfVulkanColorImage *images, uint32_t image_count, void **session, char *info)
{
    if (!images || !image_count || image_count > BF_PREVIEW_TEXTURE_LIMIT) {
        *session = NULL;
        snprintf(info, BF_VULKAN_INFO, "invalid lit Color image table");
        return BF_VK_FAILED;
    }
    return lit_point_session_open(backend, w, h, vertices, count, point, images, image_count, session, info);
}

static uint32_t lit_texture_session_open(uint32_t backend, uint32_t w, uint32_t h,
    const float *vertices, uint64_t count, const double *sun,
    const BfVulkanColorImage *images, uint32_t image_count, RasterMode mode, void **session, char *info)
{
    if (!images || !image_count || image_count > BF_PREVIEW_TEXTURE_LIMIT) {
        *session = NULL;
        snprintf(info, BF_VULKAN_INFO, "invalid lit Color image table");
        return BF_VK_FAILED;
    }
    return lit_session_open(backend, w, h, vertices, count, sun, images, image_count, mode, session, info);
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_lit_texture_session_open_v1(uint32_t backend, uint32_t w, uint32_t h,
    const float *vertices, uint64_t count, const double *sun,
    const BfVulkanColorImage *images, uint32_t image_count, void **session, char *info)
{
    return lit_texture_session_open(backend, w, h, vertices, count, sun, images, image_count, RASTER_LIT_TEXTURE, session, info);
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_project_lit_texture_session_open_v1(uint32_t backend, uint32_t w, uint32_t h,
    const float *vertices, uint64_t count, const double *sun,
    const BfVulkanColorImage *images, uint32_t image_count, void **session, char *info)
{
    if (!sun) {
        *session = NULL;
        snprintf(info, BF_VULKAN_INFO, "missing project directional light packet");
        return BF_VK_FAILED;
    }
    return lit_texture_session_open(backend, w, h, vertices, count, sun, images, image_count, RASTER_PROJECT_LIT_TEXTURE, session, info);
}

static uint32_t lit_update_ready(const ClaySession *s, char *info)
{
    if (s->pending) {
        snprintf(info, BF_VULKAN_INFO, "lit Color session quarantined: previous submission completion unknown");
        return BF_VK_QUARANTINED;
    }
    if (s->shadow_update_failed) {
        snprintf(info, BF_VULKAN_INFO, "lit Color session unusable: previous shadow update failed");
        return BF_VK_FAILED;
    }
    return BF_VK_OK;
}

static VkBool32 lit_update_geometry_valid(const ClaySession *s, const float *vertices, uint64_t count,
    const double *toward, float *projection, char *info)
{
    const uint32_t stride = vertex_stride(s->mode);
    if (!vertices || !count ||
        count != (uint64_t)s->lit_vertices * stride || !s->vb.buffer ||
        !lit_shadow_projection(vertices, count, stride, toward, projection)) {
        snprintf(info, BF_VULKAN_INFO, "invalid lit Color geometry update");
        return VK_FALSE;
    }
    if (lit_texture_mode(s->mode)) {
        for (uint64_t i = 0; i < count; i += stride) {
            const float id = vertices[i+6];
            if (!isfinite(vertices[i+4]) || fabsf(vertices[i+4]) > 2e12f ||
                !isfinite(vertices[i+5]) || fabsf(vertices[i+5]) > 2e12f ||
                (id != 0 && (!(id >= 1 && id <= BF_PREVIEW_TEXTURE_LIMIT) ||
                             id != (uint32_t)id || !s->image_present[(uint32_t)id-1]))) {
                snprintf(info, BF_VULKAN_INFO, "invalid lit Color update corner UV or image ID");
                return VK_FALSE;
            }
        }
    }
    return VK_TRUE;
}

static uint32_t refresh_lit(ClaySession *s, const float *vertices, uint64_t count,
    const float light[16], char *info)
{
    // Prior camera and shadow submissions are complete. Reuse the same
    // vertex storage, depth attachment, atlas and synchronization objects.
    // After this point failure can leave overwritten storage even if the
    // shadow submission never ran or its fence was recovered. Refuse reuse;
    // pending alone still determines whether close may release resources.
    const uint32_t status = upload_lit(s, vertices, count, light, NULL, LIT_REFRESH_WAIT_NS, info);
    if (status != BF_VK_OK) s->shadow_update_failed = VK_TRUE;
    return status;
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_lit_session_update_v1(void *session, const float *vertices, uint64_t count, char *info)
{
    ClaySession *s = session;
    const uint32_t status = lit_update_ready(s, info);
    if (status != BF_VK_OK) return status;
    if (!lit_mode(s->mode) || lit_point_mode(s->mode) || lit_mixed_mode(s->mode)) {
        snprintf(info, BF_VULKAN_INFO, "invalid lit Color geometry update");
        return BF_VK_FAILED;
    }
    float light[16];
    if (!lit_update_geometry_valid(s, vertices, count, s->saved_sun ? s->sun_toward : NULL, light, info))
        return BF_VK_FAILED;
    return refresh_lit(s, vertices, count, light, info);
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_lit_point_session_update_v1(void *session, const float *vertices, uint64_t count,
    const double *point, char *info)
{
    ClaySession *s = session;
    const uint32_t status = lit_update_ready(s, info);
    if (status != BF_VK_OK) return status;
    if (!lit_point_mode(s->mode)) {
        snprintf(info, BF_VULKAN_INFO, "invalid lit Color point update session");
        return BF_VK_FAILED;
    }
    float light[16] = {0};
    if (!lit_point_packet(point, light, info) ||
        (count && !lit_update_geometry_valid(s, vertices, count, NULL, NULL, info)))
        return BF_VK_FAILED;
    // Only geometry, the effective source XYZ, and the range used by the
    // cube projection can dirty it. Radiance is just a camera push constant.
    if (count || light[0] != s->light[0] || light[1] != s->light[1] ||
        light[2] != s->light[2] || light[3] != s->light[3])
        return refresh_lit(s, vertices, count, light, info);
    memcpy(s->light, light, sizeof(s->light));
    return BF_VK_OK;
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_lit_mixed_session_update_v1(void *session, const float *vertices, uint64_t count,
    const double *lights, char *info)
{
    ClaySession *s = session;
    uint32_t status = lit_update_ready(s, info);
    if (status != BF_VK_OK) return status;
    float packet[12] = {0}, point[16] = {0}, sun[16];
    double toward[3];
    if (!lit_mixed_mode(s->mode) || !lights || !bf_preview_sun(lights, toward, packet)) {
        snprintf(info, BF_VULKAN_INFO, "invalid mixed lit Color session or directional packet");
        return BF_VK_FAILED;
    }
    if (!lit_point_packet(lights+6, point, info)) return BF_VK_FAILED;
    if (point[3] != s->mixed_lights[7]) {
        snprintf(info, BF_VULKAN_INFO, "mixed lit Color point range must remain static");
        return BF_VK_FAILED;
    }
    memcpy(packet+4, point, 8*sizeof(float));
    VkBool32 refresh_sun = count != 0, refresh_cube = count != 0;
    for (int i = 0; i < 3; ++i)
        if (point[i] != s->mixed_lights[4+i]) refresh_cube = VK_TRUE;
    if (count) {
        if (!lit_update_geometry_valid(s, vertices, count, toward, sun, info)) return BF_VK_FAILED;
    } else if (memcmp(toward, s->sun_toward, sizeof(toward))) {
        // The resident vertex stream is host-visible and GPU read-only. Read
        // it for the exact fit, without a second CPU copy or vertex upload.
        void *mapped;
        const VkResult result = vkMapMemory(s->d, s->vb.memory, 0, VK_WHOLE_SIZE, 0, &mapped);
        if (result != VK_SUCCESS) {
            snprintf(info, BF_VULKAN_INFO, "mixed directional fit map returned VkResult %d", (int)result);
            return BF_VK_FAILED;
        }
        const uint32_t stride = vertex_stride(s->mode);
        const int valid = lit_shadow_projection(mapped, (uint64_t)s->lit_vertices*stride, stride, toward, sun);
        vkUnmapMemory(s->d, s->vb.memory);
        if (!valid) {
            snprintf(info, BF_VULKAN_INFO, "invalid resident geometry for mixed directional fit");
            return BF_VK_FAILED;
        }
        // Only a different float32 projection can dirty a direction-only
        // shadow. Geometry updates still redraw even when the fit is unchanged.
        refresh_sun = memcmp(sun, s->light, sizeof(sun)) != 0;
    }
    // All validation precedes storage mutations. The previous camera fence
    // has retired; a failed flush or shadow submission makes reuse unsafe.
    if (memcmp(s->mixed_lights, packet, sizeof(packet))) status = write_mixed_lights(s, packet, info);
    if (status == BF_VK_OK && (refresh_sun || refresh_cube))
        status = upload_lit(s, vertices, count, refresh_sun ? sun : NULL, refresh_cube ? point : NULL,
                            LIT_REFRESH_WAIT_NS, info);
    if (status == BF_VK_OK) {
        memcpy(s->sun_toward, toward, sizeof(toward));
        memcpy(s->mixed_lights, packet, sizeof(packet));
    } else s->shadow_update_failed = VK_TRUE;
    return status;
}

static uint32_t session_draw(void *session, const float *vertices, uint64_t count, const float *camera,
    uint8_t *output, uint64_t output_size, char *info)
{
    ClaySession *s = session;
    const char *mode = raster_name(s->mode);
    const VkBool32 is_color = s->mode == RASTER_COLOR;
    const VkBool32 is_lit = lit_mode(s->mode);
    const VkBool32 is_depth = s->mode == RASTER_LINEAR_DEPTH;
    const VkBool32 is_ids = s->mode == RASTER_OBJECT_IDS;
    const VkBool32 is_normals = s->mode == RASTER_CAMERA_NORMALS;
    const uint32_t stride = vertex_stride(s->mode);
    const uint64_t max_floats = is_color ? BF_VULKAN_COLOR_MAX_FLOATS : BF_VULKAN_MAX_FLOATS;
    if (s->pending) {
        snprintf(info, BF_VULKAN_INFO, "%s session quarantined: previous submission completion unknown", mode);
        return BF_VK_FAILED;
    }
    if (s->shadow_update_failed) {
        snprintf(info, BF_VULKAN_INFO, "lit Color session unusable: previous shadow update failed");
        return BF_VK_FAILED;
    }
    const uint64_t pixels = (uint64_t)s->extent.width * s->extent.height;
    if (is_lit != (camera != NULL) || !output || output_size != (is_normals ? 12 : (is_depth || is_ids) ? 4 : 3) * pixels ||
        (count && !vertices) || count > max_floats || count % (3 * stride)) {
        snprintf(info, BF_VULKAN_INFO, "invalid %s buffer layout or dimensions", mode);
        return BF_VK_FAILED;
    }
    if (is_color) {
        for (uint64_t i = 7; i < count; i += BF_VULKAN_COLOR_STRIDE) {
            const float value = vertices[i];
            if (value != 0 && (!(value >= 1 && value <= BF_PREVIEW_TEXTURE_LIMIT) ||
                               value != (uint32_t)value || !s->image_present[(uint32_t)value-1])) {
                snprintf(info, BF_VULKAN_INFO, "invalid Color image ID");
                return BF_VK_FAILED;
            }
        }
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
        if (capacity > max_floats) capacity = max_floats;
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
    if (is_lit) {
        clear[0] = (VkClearValue){.color.float32 = {28/255.0f, 32/255.0f, 40/255.0f, 1}};
        clear[1].depthStencil.depth = 1;
    }
    if (is_depth || is_normals) clear[0] = (VkClearValue){.color.float32 = {0}};
    if (is_ids) clear[0] = (VkClearValue){.color.uint32 = {0}};
    VkRenderPassBeginInfo drawing = { .sType = VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO,
        .renderPass = s->pass, .framebuffer = s->fb,
        .renderArea = {{0, 0}, {s->extent.width, s->extent.height}}, .clearValueCount = 2, .pClearValues = clear };
    vkCmdBeginRenderPass(cmd, &drawing, VK_SUBPASS_CONTENTS_INLINE);
    if (count || (is_lit && s->lit_vertices)) {
        const VkDeviceSize offset = 0;
        vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, s->pipeline);
        if (is_color || is_lit)
            vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, s->layout, 0, 1, &s->images_set, 0, NULL);
        if (is_lit) {
            vkCmdPushConstants(cmd, s->layout, LIT_STAGES, 0, 64, camera);
            vkCmdPushConstants(cmd, s->layout, LIT_STAGES, 64, 64, s->light);
        }
        vkCmdBindVertexBuffers(cmd, 0, 1, &s->vb.buffer, &offset);
        vkCmdDraw(cmd, is_lit ? s->lit_vertices : (uint32_t)(count / stride), 1, 0, 0);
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
    const uint32_t status = submit_and_wait(s, UINT64_MAX, info);
    if (status != BF_VK_OK) return status;
    VK(vkMapMemory(d, s->readback.memory, 0, VK_WHOLE_SIZE, 0, &mapped));
    mapped_memory = s->readback.memory;
    if (!s->readback.coherent) {
        range.memory = s->readback.memory;
        VK(vkInvalidateMappedMemoryRanges(d, 1, &range));
    }
    const uint8_t *source = mapped;
    if (is_normals) {
        // Attachment is RGBA, but PFM stores signed XYZ only. Copy the
        // winning words without a display transform or numerical conversion.
        for (uint64_t i = 0; i < pixels; ++i) {
            for (unsigned channel = 0; channel < 3; ++channel) {
                uint32_t bits;
                memcpy(&bits, source + 16*i + 4*channel, sizeof(bits));
                for (unsigned b = 0; b < 4; ++b) output[12*i+4*channel+b] = (uint8_t)(bits >> (8*b));
            }
        }
    } else if (is_depth || is_ids) {
        for (uint64_t i = 0; i < pixels; ++i) {
            uint32_t bits;
            memcpy(&bits, source + 4*i, sizeof(bits));
            if (is_depth && bits >= UINT32_C(0x7f800000)) {
                vkUnmapMemory(d, mapped_memory);
                snprintf(info, BF_VULKAN_INFO, "linear depth readback is outside positive finite binary32 range");
                return BF_VK_FAILED;
            }
            for (unsigned b = 0; b < 4; ++b) output[4*i+b] = (uint8_t)(bits >> (8*b));
        }
    } else {
        for (uint64_t i = 0; i < pixels; ++i) memcpy(output + 3*i, source + 4*i, 3);
    }
    vkUnmapMemory(d, mapped_memory);
    return BF_VK_OK;

done:
    if (mapped_memory) vkUnmapMemory(d, mapped_memory);
    snprintf(info, BF_VULKAN_INFO, "%s returned VkResult %d", step, (int)result);
    return BF_VK_FAILED;
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_session_draw_v1(void *session, const float *vertices, uint64_t count,
    uint8_t *rgb, uint64_t rgb_size, char *info)
{
    return session_draw(session, vertices, count, NULL, rgb, rgb_size, info);
}

__attribute__((visibility("default")))
uint32_t bf_vulkan_lit_session_draw_v1(void *session, const float *camera, uint64_t count,
    uint8_t *rgb, uint64_t rgb_size, char *info)
{
    if (!camera || count != 16) {
        snprintf(info, BF_VULKAN_INFO, "invalid lit Color camera matrix");
        return BF_VK_FAILED;
    }
    for (uint64_t i = 0; i < count; ++i) if (!isfinite(camera[i]) || fabsf(camera[i]) > 1e20f) {
        snprintf(info, BF_VULKAN_INFO, "lit Color camera matrix outside preview limits");
        return BF_VK_FAILED;
    }
    return session_draw(session, NULL, 0, camera, rgb, rgb_size, info);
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

__attribute__((visibility("default")))
uint32_t bf_vulkan_color_v1(uint32_t backend, uint32_t w, uint32_t h,
    const float *vertices, uint64_t count, const BfVulkanColorImage *images, uint32_t image_count,
    uint8_t *rgb, uint64_t rgb_size, char *info)
{
    void *session = NULL;
    uint32_t status = bf_vulkan_color_session_open_v1(backend, w, h, images, image_count, &session, info);
    if (status != BF_VK_OK) return status;
    status = session_draw(session, vertices, count, NULL, rgb, rgb_size, info);
    bf_vulkan_session_close_v1(session);
    return status;
}
