/* Internal implementation included by preview_vulkan.c: uses its device,
 * owned allocations, dispatch and quarantine path. No independent loader. */
static VkResult setup_lit_shadow(ClaySession *s, const VkGraphicsPipelineCreateInfo *base)
{
    VkDevice d = s->d;
    VkShaderModule vert = VK_NULL_HANDLE;
    VkResult result;
    const char *step;
    VK(attachment(d, &s->memory, (VkExtent3D){SHADOW_SIDE, SHADOW_SIDE, 1}, CLAY_DEPTH,
                  SHADOW_USAGE, VK_IMAGE_ASPECT_DEPTH_BIT, &s->shadow));
    VkAttachmentDescription depth = { .format = CLAY_DEPTH, .samples = VK_SAMPLE_COUNT_1_BIT,
        .loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR, .storeOp = VK_ATTACHMENT_STORE_OP_STORE,
        .stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE, .stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE,
        .initialLayout = VK_IMAGE_LAYOUT_UNDEFINED, .finalLayout = VK_IMAGE_LAYOUT_DEPTH_STENCIL_READ_ONLY_OPTIMAL };
    VkAttachmentReference ref = {0, VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL};
    VkSubpassDescription subpass = { .pipelineBindPoint = VK_PIPELINE_BIND_POINT_GRAPHICS, .pDepthStencilAttachment = &ref };
    const VkPipelineStageFlags tests = VK_PIPELINE_STAGE_EARLY_FRAGMENT_TESTS_BIT | VK_PIPELINE_STAGE_LATE_FRAGMENT_TESTS_BIT;
    VkSubpassDependency deps[] = {
        // A refresh discards the old depth contents, but must not transition
        // or write them before a preceding camera pass is done sampling.
        { .srcSubpass = VK_SUBPASS_EXTERNAL, .dstSubpass = 0,
          .srcStageMask = VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT, .dstStageMask = tests,
          .srcAccessMask = VK_ACCESS_SHADER_READ_BIT, .dstAccessMask = VK_ACCESS_DEPTH_STENCIL_ATTACHMENT_WRITE_BIT },
        { .srcSubpass = 0, .dstSubpass = VK_SUBPASS_EXTERNAL,
          .srcStageMask = tests, .dstStageMask = VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT,
          .srcAccessMask = VK_ACCESS_DEPTH_STENCIL_ATTACHMENT_WRITE_BIT, .dstAccessMask = VK_ACCESS_SHADER_READ_BIT },
    };
    VkRenderPassCreateInfo pass = { .sType = VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO,
        .attachmentCount = 1, .pAttachments = &depth, .subpassCount = 1, .pSubpasses = &subpass,
        .dependencyCount = 2, .pDependencies = deps };
    VK(vkCreateRenderPass(d, &pass, NULL, &s->shadow_pass));
    VkFramebufferCreateInfo fb = { .sType = VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO, .renderPass = s->shadow_pass,
        .attachmentCount = 1, .pAttachments = &s->shadow.view, .width = SHADOW_SIDE, .height = SHADOW_SIDE, .layers = 1 };
    VK(vkCreateFramebuffer(d, &fb, NULL, &s->shadow_fb));
    VkShaderModuleCreateInfo shader = { .sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,
        .codeSize = sizeof(bf_lit_shadow_vert), .pCode = bf_lit_shadow_vert };
    VK(vkCreateShaderModule(d, &shader, NULL, &vert));
    VkPipelineShaderStageCreateInfo stage = { .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
        .stage = VK_SHADER_STAGE_VERTEX_BIT, .module = vert, .pName = "main" };
    VkViewport view = {0, 0, SHADOW_SIDE, SHADOW_SIDE, 0, 1};
    VkRect2D rect = {{0, 0}, {SHADOW_SIDE, SHADOW_SIDE}};
    VkPipelineViewportStateCreateInfo viewport = *base->pViewportState;
    viewport.pViewports = &view;
    viewport.pScissors = &rect;
    VkPipelineColorBlendStateCreateInfo blend = { .sType = VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO };
    VkGraphicsPipelineCreateInfo pipeline = *base;
    VkPipelineVertexInputStateCreateInfo input = *base->pVertexInputState;
    input.vertexAttributeDescriptionCount = 1; // Position only; preserve the camera stream stride.
    pipeline.pVertexInputState = &input;
    pipeline.renderPass = s->shadow_pass;
    pipeline.stageCount = 1;
    pipeline.pStages = &stage;
    pipeline.pViewportState = &viewport;
    pipeline.pColorBlendState = &blend;
    VK(vkCreateGraphicsPipelines(d, VK_NULL_HANDLE, 1, &pipeline, NULL, &s->shadow_pipeline));
    VkSamplerCreateInfo sampler = { .sType = VK_STRUCTURE_TYPE_SAMPLER_CREATE_INFO,
        .magFilter = VK_FILTER_NEAREST, .minFilter = VK_FILTER_NEAREST,
        .addressModeU = VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE, .addressModeV = VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE,
        .addressModeW = VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE };
    VK(vkCreateSampler(d, &sampler, NULL, &s->shadow_sampler));
    VkDescriptorPoolSize pool_sizes[] = {
        {VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, 1}, {VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1}
    };
    VkDescriptorPoolCreateInfo pool = { .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
        .maxSets = 1, .poolSizeCount = s->mode == RASTER_LIT_TEXTURE ? 2 : 1, .pPoolSizes = pool_sizes };
    VK(vkCreateDescriptorPool(d, &pool, NULL, &s->images_pool));
    VkDescriptorSetAllocateInfo set = { .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
        .descriptorPool = s->images_pool, .descriptorSetCount = 1, .pSetLayouts = &s->images_layout };
    VK(vkAllocateDescriptorSets(d, &set, &s->images_set));
    VkDescriptorImageInfo image = {s->shadow_sampler, s->shadow.view, VK_IMAGE_LAYOUT_DEPTH_STENCIL_READ_ONLY_OPTIMAL};
    VkWriteDescriptorSet write = { .sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = s->images_set,
        .descriptorCount = 1, .descriptorType = VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, .pImageInfo = &image };
    vkUpdateDescriptorSets(d, 1, &write, 0, NULL);
done:
    (void)step;
    vkDestroyShaderModule(d, vert, NULL);
    return result;
}

static int lit_shadow_projection(const float *verts, uint64_t count, uint32_t stride, const double *toward, float out[16])
{
    // Fit against all world-space casters before any camera frustum is known.
    const double x = .36, y = -.25;
    double axes[3][3] = {{1, 0, -x}, {-x*y, 1+x*x, -y}, {-x, -y, -1}};
    if (toward) bf_preview_sun_axes(toward, axes);
    double lo[3] = {DBL_MAX, DBL_MAX, DBL_MAX}, hi[3] = {-DBL_MAX, -DBL_MAX, -DBL_MAX};
    for (uint64_t i = 0; i < count; i += stride) {
        const float *p = verts+i;
        if (!(p[3] >= 0 && p[3] <= 16777215 && p[3] == (uint32_t)p[3])) return 0;
        for (int k = 0; k < 3; ++k) if (!isfinite(p[k]) || fabsf(p[k]) > 1e12f) return 0;
        for (int j = 0; j < 3; ++j) {
            double q = axes[j][0]*p[0] + axes[j][1]*p[1] + axes[j][2]*p[2];
            if (q < lo[j]) lo[j] = q;
            if (q > hi[j]) hi[j] = q;
        }
    }
    memset(out, 0, 16*sizeof(float));
    for (int j = 0; j < 3; ++j) {
        if (!count) { lo[j] = -1; hi[j] = 1; }
        bf_preview_sun_fit(axes[j], lo[j], hi[j], out, j);
    }
    out[15] = 1;
    return 1;
}

static void record_lit_shadow(const ClaySession *s, uint32_t vertex_count, const float light[16])
{
    VkClearValue clear = {.depthStencil = {1, 0}};
    VkRenderPassBeginInfo drawing = { .sType = VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO,
        .renderPass = s->shadow_pass, .framebuffer = s->shadow_fb,
        .renderArea = {{0, 0}, {SHADOW_SIDE, SHADOW_SIDE}}, .clearValueCount = 1, .pClearValues = &clear };
    vkCmdBeginRenderPass(s->cmd, &drawing, VK_SUBPASS_CONTENTS_INLINE);
    if (vertex_count) {
        const VkDeviceSize offset = 0;
        vkCmdBindPipeline(s->cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, s->shadow_pipeline);
        vkCmdPushConstants(s->cmd, s->layout, LIT_STAGES, 64, 64, light);
        vkCmdBindVertexBuffers(s->cmd, 0, 1, &s->vb.buffer, &offset);
        vkCmdDraw(s->cmd, vertex_count, 1, 0, 0);
    }
    vkCmdEndRenderPass(s->cmd);
}
