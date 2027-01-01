/* Internal implementation included by preview_vulkan.c: uses its device,
 * owned allocations, dispatch and quarantine path. No independent loader. */
static VkResult setup_lit_shadow(ClaySession *s, const VkGraphicsPipelineCreateInfo *base,
    LitShadow *shadow, VkBool32 point)
{
    VkDevice d = s->d;
    const uint32_t layers = point ? POINT_SHADOW_FACES : 1;
    const uint32_t side = point ? POINT_SHADOW_SIDE : SHADOW_SIDE;
    VkShaderModule vert = VK_NULL_HANDLE, frag = VK_NULL_HANDLE;
    VkResult result;
    const char *step;
    VK(attachment_layers(d, &s->memory, (VkExtent3D){side, side, 1}, CLAY_DEPTH,
                         SHADOW_USAGE, VK_IMAGE_ASPECT_DEPTH_BIT, layers, &shadow->image));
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
    VK(vkCreateRenderPass(d, &pass, NULL, &shadow->pass));
    VkFramebufferCreateInfo fb = { .sType = VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO, .renderPass = shadow->pass,
        .attachmentCount = 1, .pAttachments = &shadow->image.view, .width = side, .height = side, .layers = 1 };
    for (uint32_t i = 0; i < layers; ++i) {
        if (point) {
            VkImageViewCreateInfo face = { .sType = VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,
                .image = shadow->image.image, .viewType = VK_IMAGE_VIEW_TYPE_2D, .format = CLAY_DEPTH,
                .subresourceRange = {VK_IMAGE_ASPECT_DEPTH_BIT, 0, 1, i, 1} };
            VK(vkCreateImageView(d, &face, NULL, &shadow->face[i]));
            fb.pAttachments = &shadow->face[i];
        }
        VK(vkCreateFramebuffer(d, &fb, NULL, &shadow->fb[i]));
    }
    VkShaderModuleCreateInfo shader = { .sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,
        .codeSize = point ? sizeof(bf_lit_point_shadow_vert) : sizeof(bf_lit_shadow_vert),
        .pCode = point ? bf_lit_point_shadow_vert : bf_lit_shadow_vert };
    VK(vkCreateShaderModule(d, &shader, NULL, &vert));
    if (point) {
        shader.codeSize = sizeof(bf_lit_point_shadow_frag);
        shader.pCode = bf_lit_point_shadow_frag;
        VK(vkCreateShaderModule(d, &shader, NULL, &frag));
    }
    VkPipelineShaderStageCreateInfo stages[] = {
        { .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
          .stage = VK_SHADER_STAGE_VERTEX_BIT, .module = vert, .pName = "main" },
        { .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
          .stage = VK_SHADER_STAGE_FRAGMENT_BIT, .module = frag, .pName = "main" },
    };
    VkViewport view = {0, 0, (float)side, (float)side, 0, 1};
    VkRect2D rect = {{0, 0}, {side, side}};
    VkPipelineViewportStateCreateInfo viewport = *base->pViewportState;
    viewport.pViewports = &view;
    viewport.pScissors = &rect;
    VkPipelineColorBlendStateCreateInfo blend = { .sType = VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO };
    VkGraphicsPipelineCreateInfo pipeline = *base;
    VkPipelineVertexInputStateCreateInfo input = *base->pVertexInputState;
    input.vertexAttributeDescriptionCount = 1; // Position only; preserve the camera stream stride.
    pipeline.pVertexInputState = &input;
    pipeline.renderPass = shadow->pass;
    pipeline.stageCount = point ? 2 : 1;
    pipeline.pStages = stages;
    pipeline.pViewportState = &viewport;
    pipeline.pColorBlendState = &blend;
    VkPipelineDepthStencilStateCreateInfo ds = *base->pDepthStencilState;
    if (point) ds.depthCompareOp = VK_COMPARE_OP_GREATER;
    pipeline.pDepthStencilState = &ds;
    VK(vkCreateGraphicsPipelines(d, VK_NULL_HANDLE, 1, &pipeline, NULL, &shadow->pipeline));
    VkSamplerCreateInfo sampler = { .sType = VK_STRUCTURE_TYPE_SAMPLER_CREATE_INFO,
        .magFilter = VK_FILTER_NEAREST, .minFilter = VK_FILTER_NEAREST,
        .addressModeU = VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE, .addressModeV = VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE,
        .addressModeW = VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE,
        .compareEnable = point, .compareOp = VK_COMPARE_OP_GREATER_OR_EQUAL };
    VK(vkCreateSampler(d, &sampler, NULL, &shadow->sampler));
done:
    (void)step;
    vkDestroyShaderModule(d, vert, NULL);
    vkDestroyShaderModule(d, frag, NULL);
    return result;
}

static VkResult bind_lit_shadows(ClaySession *s)
{
    VkDevice d = s->d;
    VkResult result;
    const char *step;
    const VkBool32 mixed = lit_mixed_mode(s->mode);
    // Each map consumes one sampler, not one per cube face. Binding 1
    // remains reserved for the packed Base Color atlas when textured.
    VkDescriptorPoolSize pool_sizes[] = {
        {VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, 1u + mixed},
        {VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, 1}, {VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1}
    };
    if (!mixed) pool_sizes[1] = pool_sizes[2];
    VkDescriptorPoolCreateInfo pool = { .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
        .maxSets = 1, .poolSizeCount = 1u + mixed + lit_texture_mode(s->mode), .pPoolSizes = pool_sizes };
    VK(vkCreateDescriptorPool(d, &pool, NULL, &s->images_pool));
    VkDescriptorSetAllocateInfo set = { .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
        .descriptorPool = s->images_pool, .descriptorSetCount = 1, .pSetLayouts = &s->images_layout };
    VK(vkAllocateDescriptorSets(d, &set, &s->images_set));
    VkDescriptorImageInfo images[] = {
        {s->shadow.sampler, s->shadow.image.view, VK_IMAGE_LAYOUT_DEPTH_STENCIL_READ_ONLY_OPTIMAL},
        {s->mixed_cube.sampler, s->mixed_cube.image.view, VK_IMAGE_LAYOUT_DEPTH_STENCIL_READ_ONLY_OPTIMAL},
    };
    if (mixed) VK(host_buffer(d, &s->memory, sizeof(s->mixed_lights), VK_BUFFER_USAGE_UNIFORM_BUFFER_BIT, &s->mixed_uniform));
    VkDescriptorBufferInfo uniform = {s->mixed_uniform.buffer, 0, sizeof(s->mixed_lights)};
    VkWriteDescriptorSet writes[] = {
        { .sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = s->images_set, .dstBinding = 0,
          .descriptorCount = 1, .descriptorType = VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, .pImageInfo = &images[0] },
        { .sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = s->images_set, .dstBinding = 2,
          .descriptorCount = 1, .descriptorType = VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, .pImageInfo = &images[1] },
        { .sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = s->images_set, .dstBinding = 3,
          .descriptorCount = 1, .descriptorType = VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, .pBufferInfo = &uniform },
    };
    vkUpdateDescriptorSets(d, 1u + 2u*mixed, writes, 0, NULL);
done:
    (void)step;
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
        if (!out) continue; // A point needs validation but no directional fit.
        for (int j = 0; j < 3; ++j) {
            double q = axes[j][0]*p[0] + axes[j][1]*p[1] + axes[j][2]*p[2];
            if (q < lo[j]) lo[j] = q;
            if (q > hi[j]) hi[j] = q;
        }
    }
    if (!out) return 1;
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
    const LitShadow *shadow = &s->shadow;
    VkClearValue clear = {.depthStencil = {1, 0}};
    VkRenderPassBeginInfo drawing = { .sType = VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO,
        .renderPass = shadow->pass, .framebuffer = shadow->fb[0],
        .renderArea = {{0, 0}, {SHADOW_SIDE, SHADOW_SIDE}}, .clearValueCount = 1, .pClearValues = &clear };
    vkCmdBeginRenderPass(s->cmd, &drawing, VK_SUBPASS_CONTENTS_INLINE);
    if (vertex_count) {
        const VkDeviceSize offset = 0;
        vkCmdBindPipeline(s->cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, shadow->pipeline);
        vkCmdPushConstants(s->cmd, s->layout, LIT_STAGES, 64, 64, light);
        vkCmdBindVertexBuffers(s->cmd, 0, 1, &s->vb.buffer, &offset);
        vkCmdDraw(s->cmd, vertex_count, 1, 0, 0);
    }
    vkCmdEndRenderPass(s->cmd);
}

static double point_shadow_near(double range)
{
    return range > 0 ? fmax(1e-6, fmin(1e-3, range*.01)) : 1e-3;
}

static void record_point_shadow(const ClaySession *s, const LitShadow *shadow, uint32_t vertex_count, const float light[16])
{
    // Cube layer order (+X,-X,+Y,-Y,+Z,-Z). The rows project to the
    // cube sampler's (s,t,major) axes, not to a flipped camera image.
    static const int axes[POINT_SHADOW_FACES][3][3] = {
        {{0,0,-1},{0,-1,0},{1,0,0}}, {{0,0,1},{0,-1,0},{-1,0,0}},
        {{1,0,0},{0,0,1},{0,1,0}}, {{1,0,0},{0,0,-1},{0,-1,0}},
        {{1,0,0},{0,-1,0},{0,0,1}}, {{-1,0,0},{0,-1,0},{0,0,-1}},
    };
    const double range = light[3], near = point_shadow_near(range);
    const double a = range > near ? range/(range-near) : 1;
    const float origin[4] = {light[0], light[1], light[2], light[7]};
    const VkClearValue clear = {.depthStencil = {0, 0}};
    VkRenderPassBeginInfo drawing = { .sType = VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO,
        .renderPass = shadow->pass, .renderArea = {{0, 0}, {POINT_SHADOW_SIDE, POINT_SHADOW_SIDE}},
        .clearValueCount = 1, .pClearValues = &clear };
    const VkDeviceSize offset = 0;
    vkCmdBindPipeline(s->cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, shadow->pipeline);
    vkCmdPushConstants(s->cmd, s->layout, LIT_STAGES, 0, sizeof(origin), origin);
    vkCmdBindVertexBuffers(s->cmd, 0, 1, &s->vb.buffer, &offset);
    for (uint32_t face = 0; face < POINT_SHADOW_FACES; ++face) {
        drawing.framebuffer = shadow->fb[face];
        vkCmdBeginRenderPass(s->cmd, &drawing, VK_SUBPASS_CONTENTS_INLINE);
        if (range == 0 || range > near) {
            float p[16] = {0};
            for (int k = 0; k < 3; ++k) {
                p[4*k] = (float)axes[face][0][k];
                p[4*k+1] = (float)axes[face][1][k];
                p[4*k+2] = (float)(a*axes[face][2][k]);
                p[4*k+3] = (float)axes[face][2][k];
            }
            // Same finite/infinite frustum as EGL, with Vulkan's [0,w] clip Z.
            p[14] = (float)(-near*a);
            vkCmdPushConstants(s->cmd, s->layout, LIT_STAGES, 64, sizeof(p), p);
            vkCmdDraw(s->cmd, vertex_count, 1, 0, 0);
        }
        vkCmdEndRenderPass(s->cmd);
    }
}
