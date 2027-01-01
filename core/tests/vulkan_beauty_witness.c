/* Test module only: capture completed device output before the host display transform.
 * Use the production shader and render() verbatim, never fabricate output. */
#define bf_vk_finals_render_v1 bf_vk_finals_render_v1_unobserved
#include "../native/vulkan_finals.c"
#undef bf_vk_finals_render_v1

EXPORT int bf_vk_finals_render_v1(void *context,const VkfTri *tris,uint32_t nt,const VkfNode *nodes,uint32_t nn,
                                  const VkfMat *mats,uint32_t nm,const VkfFrame *frame,VkfPixel *out) {
    if (!bf_vk_finals_render_v1_unobserved(context,tris,nt,nodes,nn,mats,nm,frame,out)) return 0;
    const char *path=getenv("BF_TEST_BEAUTY_RAW");
    FILE *f=path?fopen(path,"wbx"):NULL;
    if (!f) return 0;
    size_t count=(size_t)frame->dims[0]*frame->dims[1];
    int ok=fwrite(out,sizeof *out,count,f)==count;
    return fclose(f)==0 && ok;
}
