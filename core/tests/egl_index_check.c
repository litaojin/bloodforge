/* Check exact corner reconstruction and coplanar draw order through EGL. */
#include <assert.h>
#include "../native/preview_egl.c"

static void (*real_upload)(uint, ptrdiff_t, const void *, uint);
static Vertex submitted[48];
static uint uploaded_vertices, uploaded_indices;
static const Vertex *expected;
static uint expected_count;

static void observe_upload(uint target, ptrdiff_t bytes, const void *data, uint usage) {
    if (target==GL_ARRAY_BUFFER) {
        assert(bytes>=0 && (size_t)bytes<=sizeof submitted && bytes%sizeof(Vertex)==0);
        uploaded_vertices=(uint)(bytes/sizeof(Vertex));
        memcpy(submitted,data,(size_t)bytes);
    } else if (target==0x8893) { // GL_ELEMENT_ARRAY_BUFFER
        const uint *indices=data;
        assert(bytes==(ptrdiff_t)(expected_count*sizeof(uint)));
        uploaded_indices=(uint)(bytes/sizeof(uint));
        for (uint i=0;i<uploaded_indices;++i) {
            assert(indices[i]<uploaded_vertices);
            assert(memcmp(submitted+indices[i],expected+i,sizeof(Vertex))==0);
        }
    }
    real_upload(target,bytes,data,usage);
}

static void check_scene(int reuse) {
    const uint64_t id=bf_egl_open(2,80,64);
    assert(id);
    Egl *e=(Egl *)(uintptr_t)id;
    real_upload=e->glBufferData;
    e->glBufferData=observe_upload;
    for (uint i=0;i<16;++i) {
        // Repeated positions have different colors and (independently) UVs.
        const uint color=i==0 || (reuse && i%2==0) ? 0xcc5533 : 0x2288dd+(reuse ? 0 : i);
        const double uv=reuse ? (i/2)%2 : i;
        const double tri[15]={-1,-1,0, 1,-1,0, 0,1,0, uv,0, 1,0, .5,1};
        assert(bf_egl_triangle(id,0,tri,15,color,0));
    }
    Vertex original[48];
    memcpy(original,e->vertices,sizeof original);
    expected=original;
    expected_count=48;
    uploaded_vertices=uploaded_indices=0;
    assert(bf_egl_upload(id));
    if (reuse) {
        assert(uploaded_vertices==8 && uploaded_indices==expected_count);
    } else {
        assert(uploaded_vertices==expected_count && uploaded_indices==0);
        assert(memcmp(submitted,original,sizeof original)==0);
    }
    const double cam[]={1,0,0,0, 0,1,0,0, 0,0,-1,3, .1,10,1./3,1./3,0,0};
    byte pixels[80*64*3];
    assert(bf_egl_render(id,cam,18,pixels,sizeof pixels));
    const byte *center=pixels+3*(32*80+40);
    // All triangles occupy the same plane; the first (red) one must win.
    assert(center[0]>130 && center[0]>center[1] && center[1]>center[2]);
    bf_egl_close(id);
}

static void check_morph(void) {
    const uint64_t id=bf_egl_open(2,80,64);
    assert(id);
    const double model[]={1,0,0,0, 0,1,0,0, 0,0,1,0};
    const double tri[15]={-1,-1,0, 1,-1,0, 0,1,0};
    const double cam[]={1,0,0,0, 0,1,0,0, 0,0,-1,3, .1,10,1./3,1./3,0,0};
    byte pixels[80*64*3];
    const byte *center=pixels+3*(32*80+40);
    assert(bf_egl_model(id,0,model,12));
    assert(bf_egl_triangle(id,0,tri,15,0xffffff,0));
    assert(bf_egl_tint(id,0,0xff0000));
    assert(!bf_egl_morph(id,1,tri,9));
    assert(bf_egl_morph(id,0,tri,9));
    assert(bf_egl_model(id,1,model,12));
    assert(bf_egl_triangle(id,0,tri,15,0x00ff00,0));
    assert(bf_egl_upload(id));
    assert(bf_egl_render(id,cam,18,pixels,sizeof pixels));
    assert(center[0]>100 && center[1]==0);
    assert(bf_egl_tint(id,0,0x0000ff));
    assert(bf_egl_render(id,cam,18,pixels,sizeof pixels));
    assert(center[2]>100 && center[0]==0);
    const double shifted[]={2,-1,0, 4,-1,0, 3,1,0};
    assert(!bf_egl_morph(id,0,shifted,8));
    assert(bf_egl_morph(id,0,shifted,9));
    assert(bf_egl_render(id,cam,18,pixels,sizeof pixels));
    assert(center[1]>100 && center[0]==0);
    bf_egl_close(id);
}

int main(void) {
    check_morph();
    check_scene(1);
    check_scene(0);
    return 0;
}
