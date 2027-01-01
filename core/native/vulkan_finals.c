/* Optional headless Vulkan 1.1 compute module, isolated from raster. */
#include <vulkan/vulkan.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <float.h>
#include <math.h>
#include "vulkan_finals_abi.h"
#include "finals_comp.h"
#include "finals_texture_comp.h"
#include "finals_directional_comp.h"
#include "finals_directional_texture_comp.h"
#include "finals_mixed_comp.h"
#include "finals_mixed_texture_comp.h"
#include "finals_disk_comp.h"
#include "finals_disk_texture_comp.h"
#include "finals_disk_directional_comp.h"
#include "finals_disk_directional_texture_comp.h"

#if __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error Vulkan finals v1 requires little endian
#endif
_Static_assert(sizeof(float)==4 && FLT_MANT_DIG==24 && FLT_MAX_EXP==128, "IEEE binary32 required");
#define EXPORT __attribute__((visibility("default")))
#ifndef BF_VKF_TILE_ROWS
#define BF_VKF_TILE_ROWS 13u
#endif
_Static_assert(BF_VKF_TILE_ROWS>0 && BF_VKF_TILE_ROWS<=BF_VKF_SIDE, "tile row limit");

typedef struct { VkBuffer buffer; VkDeviceMemory memory; void *map; } Buffer;
typedef struct {
    VkInstance instance;
    VkDevice device;
    VkQueue queue;
    VkCommandPool commands;
    VkCommandBuffer cmd;
    VkFence fence;
    VkDescriptorSetLayout set_layout;
    VkDescriptorPool descriptors;
    VkDescriptorSet set;
    VkPipelineLayout layout;
    VkPipeline pipeline;
    Buffer buffers[4];
    size_t texture_bytes;
    enum Lighting { POINT_OR_UNLIT, DIRECTIONAL, MIXED, DISK, DISK_DIRECTIONAL } lighting;
} Context;

static int checked(VkResult r,const char *call) {
    if (r==VK_SUCCESS) return 1;
    fprintf(stderr,"Vulkan finals: %s: VkResult %d%s\n",call,(int)r,
            r==VK_ERROR_DEVICE_LOST ? " (device lost)" : r==VK_TIMEOUT ? " (timeout)" : "");
    return 0;
}
#define VK(call) checked((call),#call)

EXPORT void bf_vk_finals_close_v1(void *context) {
    Context *c=context;
    if (!c) return;
    if (c->device) {
        /* Render only returns after a completed fence or device loss. */
        vkDestroyCommandPool(c->device,c->commands,NULL);
        vkDestroyFence(c->device,c->fence,NULL);
        vkDestroyPipeline(c->device,c->pipeline,NULL);
        vkDestroyPipelineLayout(c->device,c->layout,NULL);
        vkDestroyDescriptorPool(c->device,c->descriptors,NULL);
        vkDestroyDescriptorSetLayout(c->device,c->set_layout,NULL);
        for (unsigned i=0;i<4;i++) {
            Buffer *b=&c->buffers[i];
            if (b->map) vkUnmapMemory(c->device,b->memory);
            vkDestroyBuffer(c->device,b->buffer,NULL);
            vkFreeMemory(c->device,b->memory,NULL);
        }
        vkDestroyDevice(c->device,NULL);
    }
    vkDestroyInstance(c->instance,NULL);
    free(c);
}

static int buffer(Context *c,Buffer *b,VkDeviceSize size,const VkPhysicalDeviceMemoryProperties *mem,
                  VkDeviceSize *used,VkDeviceSize max_allocation) {
    VkBufferCreateInfo info={.sType=VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO,.size=size,
        .usage=VK_BUFFER_USAGE_STORAGE_BUFFER_BIT,.sharingMode=VK_SHARING_MODE_EXCLUSIVE};
    if (!VK(vkCreateBuffer(c->device,&info,NULL,&b->buffer))) return 0;
    VkMemoryRequirements req;
    vkGetBufferMemoryRequirements(c->device,b->buffer,&req);
    /* Bound the actual allocation, including device alignment/rounding, not
     * only the shader-visible range. At most four allocations of 8 MiB. */
    if (req.size>max_allocation || req.size>8u*1024u*1024u) {
        fprintf(stderr,"Vulkan finals: storage allocation exceeds v1/device limit\n");
        return 0;
    }
    const VkMemoryPropertyFlags flags=VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    for (uint32_t i=0;i<mem->memoryTypeCount;i++) {
        const VkMemoryType *t=&mem->memoryTypes[i];
        const uint32_t heap=t->heapIndex;
        if (!(req.memoryTypeBits&(1u<<i)) || (t->propertyFlags&flags)!=flags ||
            req.size>mem->memoryHeaps[heap].size-used[heap]) continue;
        VkMemoryAllocateInfo alloc={.sType=VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,.allocationSize=req.size,.memoryTypeIndex=i};
        if (!VK(vkAllocateMemory(c->device,&alloc,NULL,&b->memory))) return 0;
        used[heap]+=req.size;
        return VK(vkBindBufferMemory(c->device,b->buffer,b->memory,0)) &&
               VK(vkMapMemory(c->device,b->memory,0,VK_WHOLE_SIZE,0,&b->map));
    }
    fprintf(stderr,"Vulkan finals: storage requires compatible host-visible coherent memory\n");
    return 0;
}

static int pipeline(Context *c) {
    VkDescriptorSetLayoutBinding bindings[4];
    for (uint32_t i=0;i<4;i++) bindings[i]=(VkDescriptorSetLayoutBinding){
        i,VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,1,VK_SHADER_STAGE_COMPUTE_BIT,NULL};
    VkDescriptorSetLayoutCreateInfo sl={.sType=VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO,
        .bindingCount=4,.pBindings=bindings};
    if (!VK(vkCreateDescriptorSetLayout(c->device,&sl,NULL,&c->set_layout))) return 0;
    VkPushConstantRange push={VK_SHADER_STAGE_COMPUTE_BIT,0,sizeof(VkfFrame)};
    VkPipelineLayoutCreateInfo pl={.sType=VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,
        .setLayoutCount=1,.pSetLayouts=&c->set_layout,.pushConstantRangeCount=1,.pPushConstantRanges=&push};
    if (!VK(vkCreatePipelineLayout(c->device,&pl,NULL,&c->layout))) return 0;
    VkShaderModuleCreateInfo sm={.sType=VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,
        .codeSize=c->texture_bytes?sizeof(bf_finals_texture_comp):sizeof(bf_finals_comp),
        .pCode=c->texture_bytes?bf_finals_texture_comp:bf_finals_comp};
    if (c->lighting==DISK) {
        sm.codeSize=c->texture_bytes?sizeof(bf_finals_disk_texture_comp):sizeof(bf_finals_disk_comp);
        sm.pCode=c->texture_bytes?bf_finals_disk_texture_comp:bf_finals_disk_comp;
    } else if (c->lighting==DISK_DIRECTIONAL) {
        sm.codeSize=c->texture_bytes?sizeof(bf_finals_disk_directional_texture_comp):sizeof(bf_finals_disk_directional_comp);
        sm.pCode=c->texture_bytes?bf_finals_disk_directional_texture_comp:bf_finals_disk_directional_comp;
    } else if (c->lighting==MIXED) {
        sm.codeSize=c->texture_bytes?sizeof(bf_finals_mixed_texture_comp):sizeof(bf_finals_mixed_comp);
        sm.pCode=c->texture_bytes?bf_finals_mixed_texture_comp:bf_finals_mixed_comp;
    } else if (c->lighting==DIRECTIONAL) {
        sm.codeSize=c->texture_bytes?sizeof(bf_finals_directional_texture_comp):sizeof(bf_finals_directional_comp);
        sm.pCode=c->texture_bytes?bf_finals_directional_texture_comp:bf_finals_directional_comp;
    }
    VkShaderModule shader;
    if (!VK(vkCreateShaderModule(c->device,&sm,NULL,&shader))) return 0;
    VkComputePipelineCreateInfo cp={.sType=VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO,.layout=c->layout,
        .stage={.sType=VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,.stage=VK_SHADER_STAGE_COMPUTE_BIT,
        .module=shader,.pName="main"}};
    int ok=VK(vkCreateComputePipelines(c->device,VK_NULL_HANDLE,1,&cp,NULL,&c->pipeline));
    vkDestroyShaderModule(c->device,shader,NULL);
    if (!ok) return 0;
    VkDescriptorPoolSize storage={VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,4};
    VkDescriptorPoolCreateInfo dp={.sType=VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
        .maxSets=1,.poolSizeCount=1,.pPoolSizes=&storage};
    if (!VK(vkCreateDescriptorPool(c->device,&dp,NULL,&c->descriptors))) return 0;
    VkDescriptorSetAllocateInfo ds={.sType=VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
        .descriptorPool=c->descriptors,.descriptorSetCount=1,.pSetLayouts=&c->set_layout};
    return VK(vkAllocateDescriptorSets(c->device,&ds,&c->set));
}

static int compute_queue(VkPhysicalDevice p,uint32_t *queue) {
    uint32_t count=0;
    vkGetPhysicalDeviceQueueFamilyProperties(p,&count,NULL);
    if (!count || count>128) return 0;
    VkQueueFamilyProperties families[128];
    vkGetPhysicalDeviceQueueFamilyProperties(p,&count,families);
    for (uint32_t i=0;i<count;i++) if (families[i].queueCount && (families[i].queueFlags&VK_QUEUE_COMPUTE_BIT)) {
        *queue=i; return 1;
    }
    return 0;
}

static void to_hex(char out[33],const uint8_t uuid[16]) {
    static const char hex[]="0123456789abcdef";
    for (unsigned i=0;i<16;i++) { out[2*i]=hex[uuid[i]>>4]; out[2*i+1]=hex[uuid[i]&15]; }
    out[32]=0;
}

static size_t light_bytes(enum Lighting lighting) {
    if (lighting==DISK) return sizeof(VkfDisk);
    if (lighting==DISK_DIRECTIONAL) return sizeof(VkfDiskDirectional);
    if (lighting==MIXED) return sizeof(VkfMixed);
    return lighting==DIRECTIONAL?sizeof(VkfDirectional):sizeof(VkfPoint);
}

static Context *open_context(uint32_t software,uint8_t revision[BF_VKF_REVISION],size_t texture_bytes,enum Lighting lighting) {
    Context *c=calloc(1,sizeof *c);
    if (!c) return NULL;
    c->texture_bytes=texture_bytes;
    c->lighting=lighting;
    VkApplicationInfo app={.sType=VK_STRUCTURE_TYPE_APPLICATION_INFO,.pApplicationName="BloodForge finals",
        .apiVersion=VK_API_VERSION_1_1};
    VkInstanceCreateInfo ic={.sType=VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,.pApplicationInfo=&app};
    if (!VK(vkCreateInstance(&ic,NULL,&c->instance))) goto failed;
    uint32_t count=0, family=0;
    if (!VK(vkEnumeratePhysicalDevices(c->instance,&count,NULL))) goto failed;
    if (!count || count>64) { fprintf(stderr,"Vulkan finals: invalid physical device count %u\n",count); goto failed; }
    VkPhysicalDevice devices[64], chosen=VK_NULL_HANDLE;
    if (!VK(vkEnumeratePhysicalDevices(c->instance,&count,devices))) goto failed;
    for (uint32_t i=0;i<count;i++) {
        VkPhysicalDeviceProperties p;
        vkGetPhysicalDeviceProperties(devices[i],&p);
        uint32_t q;
        int target=software ? p.deviceType==VK_PHYSICAL_DEVICE_TYPE_CPU :
            (p.deviceType==VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU || p.deviceType==VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU);
        if (!target || p.apiVersion<VK_API_VERSION_1_1 || !compute_queue(devices[i],&q)) continue;
        if (chosen) {
            fprintf(stderr,"Vulkan finals: multiple eligible %s devices; expose exactly one with your ICD\n",software?"software":"hardware");
            goto failed;
        }
        chosen=devices[i]; family=q;
    }
    if (!chosen) { fprintf(stderr,"Vulkan finals: no Vulkan 1.1 %s compute device\n",software?"software":"hardware"); goto failed; }
    VkPhysicalDeviceMaintenance3Properties alloc_limits={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_MAINTENANCE_3_PROPERTIES};
    VkPhysicalDeviceIDProperties ids={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_ID_PROPERTIES,.pNext=&alloc_limits};
    VkPhysicalDeviceProperties2 props={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2,.pNext=&ids};
    vkGetPhysicalDeviceProperties2(chosen,&props);
    const VkPhysicalDeviceProperties *p=&props.properties;
    const VkPhysicalDeviceLimits *l=&p->limits;
    const VkDeviceSize capacity[4]={BF_VKF_TRIS*(texture_bytes?sizeof(VkfTexTri):sizeof(VkfTri)),
        sizeof(VkfNode)*BF_VKF_NODES,texture_bytes?texture_bytes:light_bytes(lighting)+sizeof(VkfMat)*BF_VKF_MATS,
        sizeof(VkfPixel)*BF_VKF_SIDE*BF_VKF_TILE_ROWS};
    if (l->maxPushConstantsSize<sizeof(VkfFrame) || l->maxPerStageDescriptorStorageBuffers<4 ||
        l->maxDescriptorSetStorageBuffers<4 || l->maxPerStageResources<4 || l->maxBoundDescriptorSets<1 ||
        l->maxMemoryAllocationCount<4 || l->maxComputeWorkGroupInvocations<64 ||
        l->maxComputeWorkGroupSize[0]<8 || l->maxComputeWorkGroupSize[1]<8 ||
        l->maxComputeWorkGroupCount[0]<(BF_VKF_SIDE+7)/8 || l->maxComputeWorkGroupCount[1]<(BF_VKF_TILE_ROWS+7)/8) {
        fprintf(stderr,"Vulkan finals: device compute/descriptor limits below v1 tier\n"); goto failed;
    }
    for (unsigned i=0;i<4;i++) if (capacity[i]>l->maxStorageBufferRange) {
        fprintf(stderr,"Vulkan finals: insufficient storage buffer range for v1 tier\n"); goto failed;
    }
    float priority=1;
    VkDeviceQueueCreateInfo qi={.sType=VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,
        .queueFamilyIndex=family,.queueCount=1,.pQueuePriorities=&priority};
    VkDeviceCreateInfo dc={.sType=VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,.queueCreateInfoCount=1,.pQueueCreateInfos=&qi};
    if (!VK(vkCreateDevice(chosen,&dc,NULL,&c->device))) goto failed;
    vkGetDeviceQueue(c->device,family,0,&c->queue);
    VkPhysicalDeviceMemoryProperties mem;
    vkGetPhysicalDeviceMemoryProperties(chosen,&mem);
    VkDeviceSize used[VK_MAX_MEMORY_HEAPS]={0};
    for (unsigned i=0;i<4;i++)
        if (!buffer(c,&c->buffers[i],capacity[i],&mem,used,alloc_limits.maxMemoryAllocationSize)) goto failed;
    if (!pipeline(c)) goto failed;
    VkCommandPoolCreateInfo pool={.sType=VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,.queueFamilyIndex=family};
    if (!VK(vkCreateCommandPool(c->device,&pool,NULL,&c->commands))) goto failed;
    VkCommandBufferAllocateInfo cmd={.sType=VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
        .commandPool=c->commands,.level=VK_COMMAND_BUFFER_LEVEL_PRIMARY,.commandBufferCount=1};
    VkFenceCreateInfo fence={.sType=VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};
    if (!VK(vkAllocateCommandBuffers(c->device,&cmd,&c->cmd)) ||
        !VK(vkCreateFence(c->device,&fence,NULL,&c->fence))) goto failed;
    char device[33], driver[33];
    to_hex(device,ids.deviceUUID); to_hex(driver,ids.driverUUID);
    /* Fixed little-endian ABI tuple; include the driver's pipeline cache
     * identity as well as physical-device/driver UUIDs and version fields. */
    memset(revision,0,BF_VKF_REVISION);
    memcpy(revision,ids.deviceUUID,VK_UUID_SIZE);
    memcpy(revision+VK_UUID_SIZE,ids.driverUUID,VK_UUID_SIZE);
    memcpy(revision+2*VK_UUID_SIZE,p->pipelineCacheUUID,VK_UUID_SIZE);
    const uint32_t runtime[]={p->vendorID,p->deviceID,p->apiVersion,p->driverVersion,software};
    memcpy(revision+3*VK_UUID_SIZE,runtime,sizeof runtime);
    fprintf(stderr,"Vulkan finals: %s device=%s device_uuid=%s driver_uuid=%s api=0x%08x driver=0x%08x\n",
            software?"vulkan-software (CPU device)":"vulkan (hardware device)",p->deviceName,
            device,driver,p->apiVersion,p->driverVersion);
    return c;
failed:
    bf_vk_finals_close_v1(c);
    return NULL;
}

EXPORT void *bf_vk_finals_open_v1(uint32_t software,uint8_t revision[BF_VKF_REVISION]) {
    return open_context(software,revision,0,POINT_OR_UNLIT);
}

EXPORT void *bf_vk_finals_open_directional_v1(uint32_t software,uint8_t revision[BF_VKF_REVISION]) {
    return open_context(software,revision,0,DIRECTIONAL);
}

EXPORT void *bf_vk_finals_open_mixed_v1(uint32_t software,uint8_t revision[BF_VKF_REVISION]) {
    return open_context(software,revision,0,MIXED);
}

EXPORT void *bf_vk_finals_open_disk_v1(uint32_t software,uint8_t revision[BF_VKF_REVISION]) {
    return open_context(software,revision,0,DISK);
}

EXPORT void *bf_vk_finals_open_disk_directional_v1(uint32_t software,uint8_t revision[BF_VKF_REVISION]) {
    return open_context(software,revision,0,DISK_DIRECTIONAL);
}

static void *open_textured(uint32_t software,uint8_t revision[BF_VKF_REVISION],
                           const VkfImage *images,uint32_t nx,const float srgb[256],enum Lighting lighting) {
    if (!images || !srgb || !nx || nx>BF_VKF_TEXTURES) return NULL;
    uint32_t texels=0;
    for (uint32_t i=0;i<nx;i++) {
        const VkfImage *t=&images[i];
        if (!t->rgb || !t->width || !t->height || t->height>(BF_VKF_TEXELS-texels)/t->width) {
            fprintf(stderr,"Vulkan finals: invalid image or texture atlas limit exceeded\n");
            return NULL;
        }
        texels+=t->width*t->height;
    }
    for (uint32_t i=0;i<256;i++) if (!(srgb[i]>=0 && srgb[i]<=1)) return NULL;
    const size_t prefix=light_bytes(lighting)+offsetof(VkfTextureData,atlas);
    Context *c=open_context(software,revision,prefix+texels*sizeof(uint32_t),lighting);
    if (!c) return NULL;
    uint8_t *scene_data=c->buffers[2].map;
    memset(scene_data,0,prefix);
    VkfTextureData *data=(VkfTextureData *)(scene_data+light_bytes(lighting));
    data->counts[1]=nx;
    memcpy(data->srgb,srgb,sizeof data->srgb);
    uint32_t offset=0;
    for (uint32_t i=0;i<nx;i++) {
        const VkfImage *t=&images[i];
        data->images[i][0]=offset; data->images[i][1]=t->width; data->images[i][2]=t->height;
        for (uint32_t j=0;j<t->width*t->height;j++) {
            const uint8_t *p=t->rgb+3*j;
            data->atlas[offset++]=p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16);
        }
    }
    return c;
}

EXPORT void *bf_vk_finals_open_texture_v1(uint32_t software,uint8_t revision[BF_VKF_REVISION],
                                        const VkfImage *images,uint32_t nx,const float srgb[256]) {
    return open_textured(software,revision,images,nx,srgb,POINT_OR_UNLIT);
}

EXPORT void *bf_vk_finals_open_directional_texture_v1(uint32_t software,uint8_t revision[BF_VKF_REVISION],
                                                     const VkfImage *images,uint32_t nx,const float srgb[256]) {
    return open_textured(software,revision,images,nx,srgb,DIRECTIONAL);
}

EXPORT void *bf_vk_finals_open_mixed_texture_v1(uint32_t software,uint8_t revision[BF_VKF_REVISION],
                                               const VkfImage *images,uint32_t nx,const float srgb[256]) {
    return open_textured(software,revision,images,nx,srgb,MIXED);
}

EXPORT void *bf_vk_finals_open_disk_texture_v1(uint32_t software,uint8_t revision[BF_VKF_REVISION],
                                              const VkfImage *images,uint32_t nx,const float srgb[256]) {
    return open_textured(software,revision,images,nx,srgb,DISK);
}

EXPORT void *bf_vk_finals_open_disk_directional_texture_v1(uint32_t software,uint8_t revision[BF_VKF_REVISION],
                                                          const VkfImage *images,uint32_t nx,const float srgb[256]) {
    return open_textured(software,revision,images,nx,srgb,DISK_DIRECTIONAL);
}

static int dispatch(Context *c,const VkfFrame *frame,uint32_t rows) {
    if (!VK(vkResetCommandPool(c->device,c->commands,0)) || !VK(vkResetFences(c->device,1,&c->fence))) return 0;
    VkCommandBufferBeginInfo begin={.sType=VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,
        .flags=VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT};
    if (!VK(vkBeginCommandBuffer(c->cmd,&begin))) return 0;
    /* Coherent mapped uploads become available to compute via queue submit.
     * Readback still needs the device-to-host memory dependency and fence. */
    vkCmdBindPipeline(c->cmd,VK_PIPELINE_BIND_POINT_COMPUTE,c->pipeline);
    vkCmdBindDescriptorSets(c->cmd,VK_PIPELINE_BIND_POINT_COMPUTE,c->layout,0,1,&c->set,0,NULL);
    vkCmdPushConstants(c->cmd,c->layout,VK_SHADER_STAGE_COMPUTE_BIT,0,sizeof *frame,frame);
    vkCmdDispatch(c->cmd,(frame->dims[0]+7)/8,(rows+7)/8,1);
    VkMemoryBarrier barrier={.sType=VK_STRUCTURE_TYPE_MEMORY_BARRIER,
        .srcAccessMask=VK_ACCESS_SHADER_WRITE_BIT,.dstAccessMask=VK_ACCESS_HOST_READ_BIT};
    vkCmdPipelineBarrier(c->cmd,VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,VK_PIPELINE_STAGE_HOST_BIT,0,1,&barrier,0,NULL,0,NULL);
    if (!VK(vkEndCommandBuffer(c->cmd))) return 0;
    VkSubmitInfo submit={.sType=VK_STRUCTURE_TYPE_SUBMIT_INFO,.commandBufferCount=1,.pCommandBuffers=&c->cmd};
    if (!VK(vkQueueSubmit(c->queue,1,&submit,c->fence))) return 0;
    VkResult result=vkWaitForFences(c->device,1,&c->fence,VK_TRUE,UINT64_C(10000000000));
    if (VK(result)) return 1;
    if (result!=VK_ERROR_DEVICE_LOST) {
        /* This standalone CLI cannot destroy in-flight resources or wait
         * forever in vkDeviceWaitIdle. No frame/stdout has been published. */
        fflush(stderr);
        _Exit(1);
    }
    return 0;
}

static int render(void *context,const void *tris,uint32_t nt,const VkfNode *nodes,uint32_t nn,
                  const VkfMat *mats,uint32_t nm,const VkfFrame *input,const void *light,VkfPixel *out,
                  int textured,enum Lighting lighting) {
    Context *c=context;
    const uint32_t w=input->dims[0], h=input->dims[1], spp=input->dims[2];
    if (textured!=!!c->texture_bytes || lighting!=c->lighting ||
        !nt || nt>BF_VKF_TRIS || !nn || nn>BF_VKF_NODES || !nm || nm>BF_VKF_MATS ||
        !w || w>BF_VKF_SIDE || !h || h>BF_VKF_SIDE || !spp || spp>BF_VKF_SPP) return 0;
    const size_t lights=light_bytes(lighting);
    const size_t bytes[4]={nt*(textured?sizeof(VkfTexTri):sizeof(VkfTri)),nn*sizeof *nodes,
        textured?c->texture_bytes:lights+nm*sizeof *mats,w*BF_VKF_TILE_ROWS*sizeof *out};
    uint8_t *scene_data=c->buffers[2].map;
    if (textured) {
        VkfTextureData *data=(VkfTextureData *)(scene_data+lights);
        const VkfTexTri *uv=tris;
        for (uint32_t i=0;i<nt;i++) {
            uint32_t m=uv[i].tri.m;
            if ((m&65535u)>=nm || (m>>16)>data->counts[1]) return 0;
            if (m>>16) {
                if (!isfinite(uv[i].tri.ab[3]) || !isfinite(uv[i].tri.ac[3])) return 0;
                for (unsigned j=0;j<4;j++) if (!isfinite(uv[i].uv_tail[j])) return 0;
            }
        }
        data->counts[0]=nm;
        memcpy(data->mats,mats,nm*sizeof *mats);
    } else memcpy(scene_data+lights,mats,nm*sizeof *mats);
    memcpy(c->buffers[0].map,tris,bytes[0]);
    memcpy(c->buffers[1].map,nodes,bytes[1]);
    if (light) memcpy(scene_data,light,lights);
    else memset(scene_data,0,lights);
    VkDescriptorBufferInfo buffers[4];
    VkWriteDescriptorSet write[4];
    for (uint32_t i=0;i<4;i++) {
        buffers[i]=(VkDescriptorBufferInfo){c->buffers[i].buffer,0,bytes[i]};
        write[i]=(VkWriteDescriptorSet){.sType=VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET,.dstSet=c->set,
            .dstBinding=i,.descriptorCount=1,.descriptorType=VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,.pBufferInfo=&buffers[i]};
    }
    vkUpdateDescriptorSets(c->device,4,write,0,NULL);
    VkfFrame frame=*input;
    uint32_t samples=0, secondary=0, escapes=0, shadows=0, tiles=0;
    const int mixed=lighting==MIXED || lighting==DISK_DIRECTIONAL;
    const uint32_t shadow_limit=light?(mixed?4:2)*spp:0;
    for (uint32_t y=0;y<h;y+=BF_VKF_TILE_ROWS) {
        uint32_t end=y+BF_VKF_TILE_ROWS;
        if (end>h) end=h;
        uint32_t pixels=(end-y)*w;
        frame.dims[3]=y|(end<<16);
        /* Poison all active slots before submitting: missing writes cannot
         * pass via old tile data. Queue submit orders coherent host writes. */
        memset(c->buffers[3].map,0xff,pixels*sizeof *out);
        if (!dispatch(c,&frame,end-y)) return 0;
        const VkfPixel *tile=c->buffers[3].map;
        for (uint32_t i=0;i<pixels;i++) {
            uint32_t s=tile[i].stats, next=(s>>7)&255, escaped=(s>>15)&127;
            uint32_t shadow=(s>>22)&(mixed?511:255);
            if ((s>>(mixed?31:30)) || (s&127)!=spp || next>2*spp || escaped>spp || escaped>next || shadow>shadow_limit) {
                fprintf(stderr,"Vulkan finals: invalid shader pixel/status at tile %u pixel %u: 0x%08x\n",y,i,s);
                return 0;
            }
            samples+=s&127; secondary+=next; escapes+=escaped; shadows+=shadow;
        }
        memcpy(out+(size_t)y*w,tile,pixels*sizeof *out);
        ++tiles;
    }
    fprintf(stderr,"Vulkan finals: completed compute/fence/readback tiles=%u samples=%u secondary=%u escapes=%u shadows=%u\n",
            tiles,samples,secondary,escapes,shadows);
    return 1;
}

EXPORT int bf_vk_finals_render_v1(void *context,const VkfTri *tris,uint32_t nt,const VkfNode *nodes,uint32_t nn,
                                 const VkfMat *mats,uint32_t nm,const VkfFrame *input,VkfPixel *out) {
    return render(context,tris,nt,nodes,nn,mats,nm,input,NULL,out,0,POINT_OR_UNLIT);
}

EXPORT int bf_vk_finals_render_point_v1(void *context,const VkfTri *tris,uint32_t nt,const VkfNode *nodes,uint32_t nn,
                                       const VkfMat *mats,uint32_t nm,const VkfFrame *input,const VkfPoint *point,
                                       VkfPixel *out) {
    return point && point->position_active[3]==1 && render(context,tris,nt,nodes,nn,mats,nm,input,point,out,0,POINT_OR_UNLIT);
}

EXPORT int bf_vk_finals_render_texture_v1(void *context,const VkfTexTri *tris,uint32_t nt,const VkfNode *nodes,uint32_t nn,
                                         const VkfMat *mats,uint32_t nm,const VkfFrame *input,const VkfPoint *point,
                                         VkfPixel *out) {
    return (!point || point->position_active[3]==1) && render(context,tris,nt,nodes,nn,mats,nm,input,point,out,1,POINT_OR_UNLIT);
}

static int valid_directional(const VkfDirectional *light) {
    if (!light || light->incident[3]!=0 || light->power[3]!=0) return 0;
    for (unsigned i=0;i<3;i++) if (!isfinite(light->incident[i]) || !(light->power[i]>=0) ||
                                   !isfinite(light->power[i])) return 0;
    const float *n=light->incident;
    float len2=n[0]*n[0]+n[1]*n[1]+n[2]*n[2];
    return fabsf(len2-1)<1e-5f;
}

EXPORT int bf_vk_finals_render_directional_v1(void *context,const VkfTri *tris,uint32_t nt,const VkfNode *nodes,uint32_t nn,
                                             const VkfMat *mats,uint32_t nm,const VkfFrame *input,const VkfDirectional *light,
                                             VkfPixel *out) {
    return valid_directional(light) && render(context,tris,nt,nodes,nn,mats,nm,input,light,out,0,DIRECTIONAL);
}

EXPORT int bf_vk_finals_render_directional_texture_v1(void *context,const VkfTexTri *tris,uint32_t nt,
                                                     const VkfNode *nodes,uint32_t nn,const VkfMat *mats,uint32_t nm,
                                                     const VkfFrame *input,const VkfDirectional *light,VkfPixel *out) {
    return valid_directional(light) && render(context,tris,nt,nodes,nn,mats,nm,input,light,out,1,DIRECTIONAL);
}

static int valid_mixed(const VkfMixed *light) {
    if (!light || !valid_directional(&light->directional) ||
        light->point.position_active[3]!=1 || light->point.power[3]!=0) return 0;
    for (unsigned i=0;i<3;i++) if (!isfinite(light->point.position_active[i]) ||
        !(light->point.power[i]>=0) || !isfinite(light->point.power[i])) return 0;
    return 1;
}

EXPORT int bf_vk_finals_render_mixed_v1(void *context,const VkfTri *tris,uint32_t nt,const VkfNode *nodes,uint32_t nn,
                                       const VkfMat *mats,uint32_t nm,const VkfFrame *input,const VkfMixed *light,VkfPixel *out) {
    return valid_mixed(light) && render(context,tris,nt,nodes,nn,mats,nm,input,light,out,0,MIXED);
}

EXPORT int bf_vk_finals_render_mixed_texture_v1(void *context,const VkfTexTri *tris,uint32_t nt,
                                               const VkfNode *nodes,uint32_t nn,const VkfMat *mats,uint32_t nm,
                                               const VkfFrame *input,const VkfMixed *light,VkfPixel *out) {
    return valid_mixed(light) && render(context,tris,nt,nodes,nn,mats,nm,input,light,out,1,MIXED);
}

static int valid_disk(const VkfDisk *light) {
    if (!light || !(light->center_area[3]>0) || !isfinite(light->center_area[3]) || light->incident[3]!=0 ||
        light->power[3]!=0 || light->span_u[3]!=0 || light->span_v[3]!=0) return 0;
    for (unsigned i=0;i<3;i++) if (!isfinite(light->center_area[i]) || !isfinite(light->incident[i]) ||
        !isfinite(light->span_u[i]) || !isfinite(light->span_v[i]) ||
        !(light->power[i]>=0) || !isfinite(light->power[i])) return 0;
    return 1;
}

EXPORT int bf_vk_finals_render_disk_v1(void *context,const VkfTri *tris,uint32_t nt,const VkfNode *nodes,uint32_t nn,
                                      const VkfMat *mats,uint32_t nm,const VkfFrame *input,const VkfDisk *light,VkfPixel *out) {
    return valid_disk(light) && render(context,tris,nt,nodes,nn,mats,nm,input,light,out,0,DISK);
}

EXPORT int bf_vk_finals_render_disk_texture_v1(void *context,const VkfTexTri *tris,uint32_t nt,const VkfNode *nodes,uint32_t nn,
                                              const VkfMat *mats,uint32_t nm,const VkfFrame *input,const VkfDisk *light,
                                              VkfPixel *out) {
    return valid_disk(light) && render(context,tris,nt,nodes,nn,mats,nm,input,light,out,1,DISK);
}

EXPORT int bf_vk_finals_render_disk_directional_v1(void *context,const VkfTri *tris,uint32_t nt,const VkfNode *nodes,uint32_t nn,
                                                  const VkfMat *mats,uint32_t nm,const VkfFrame *input,
                                                  const VkfDiskDirectional *light,VkfPixel *out) {
    return light && valid_disk(&light->disk) && valid_directional(&light->directional) &&
        render(context,tris,nt,nodes,nn,mats,nm,input,light,out,0,DISK_DIRECTIONAL);
}

EXPORT int bf_vk_finals_render_disk_directional_texture_v1(void *context,const VkfTexTri *tris,uint32_t nt,
                                                          const VkfNode *nodes,uint32_t nn,const VkfMat *mats,uint32_t nm,
                                                          const VkfFrame *input,const VkfDiskDirectional *light,VkfPixel *out) {
    return light && valid_disk(&light->disk) && valid_directional(&light->directional) &&
        render(context,tris,nt,nodes,nn,mats,nm,input,light,out,1,DISK_DIRECTIONAL);
}
