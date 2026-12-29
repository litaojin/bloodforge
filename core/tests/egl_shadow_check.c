/* Independent world-space shadow/occlusion oracle for the production EGL ABI. */
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

uint64_t bf_egl_open(uint32_t, uint32_t, uint32_t);
void bf_egl_close(uint64_t);
uint32_t bf_egl_model(uint64_t, uint32_t, const double *, size_t);
uint32_t bf_egl_triangle(uint64_t, uint64_t, const double *, size_t, uint32_t, uint32_t);
uint32_t bf_egl_upload(uint64_t);
uint32_t bf_egl_render(uint64_t, const double *, size_t, uint8_t *, size_t);

enum { W=160, H=128 };
static void quad(uint64_t e, double r, double z, uint32_t rgb) {
    const double a[15]={-r,-r,z, r,-r,z, r,r,z}, b[15]={-r,-r,z, r,r,z, -r,r,z};
    assert(bf_egl_triangle(e,0,a,15,rgb,0));
    assert(bf_egl_triangle(e,0,b,15,rgb,0));
}
static const uint8_t *pixel(const uint8_t *rgb, double x, double y) {
    return rgb + 3*((int)((1-y)*H/2)*W + (int)((1+x)*W/2));
}
int main(void) {
    uint64_t e=bf_egl_open(2,W,H);
    assert(e);
    quad(e,.14,.8,0xd02222); // nearer geometry drawn FIRST
    quad(e,.95,0,0xcccccc);
    assert(bf_egl_upload(e));
    double camera[]={1,0,0,0, 0,1,0,0, 0,0,-1,3, .1,10,1./3,1./3,0,0};
    for (int i=0;i<2;++i) {
        uint8_t rgb[W*H*3];
        double pan=i*.24;
        camera[3]=pan;
        assert(bf_egl_render(e,camera,18,rgb,sizeof rgb));
        const uint8_t *blocker=pixel(rgb,pan*3/2.2,0);
        assert(blocker[0]>150 && blocker[1]<70);
        // Fixed direction (0.36,-0.25,1): center of the shadow at z=0.
        const uint8_t *shadow=pixel(rgb,-.8*.36+pan,.8*.25);
        const uint8_t *lit=pixel(rgb,-.65+pan,.2);
        assert(lit[0]>180 && shadow[0]==shadow[1]);
        if (shadow[0]+30>=lit[0]) {
            fprintf(stderr,"expected world-space shadow in camera %d, got %u vs %u\n",i,shadow[0],lit[0]);
            bf_egl_close(e);
            return 1;
        }
    }
    bf_egl_close(e);

    e=bf_egl_open(2,W,H);
    assert(e);
    double model[12]={1,0,0,0, 0,1,0,0, 0,0,1,0};
    assert(bf_egl_model(e,0,model,12));
    quad(e,.14,.8,0xd02222);
    assert(bf_egl_model(e,1,model,12));
    quad(e,.95,0,0xcccccc);
    assert(bf_egl_upload(e));
    camera[3]=0;
    uint8_t rgb[W*H*3];
    assert(bf_egl_render(e,camera,18,rgb,sizeof rgb));
    const double shadow_x=-.8*.36, shadow_y=.8*.25, step=.48;
    const int old_shadow=pixel(rgb,shadow_x,shadow_y)[0];
    const int old_lit=pixel(rgb,shadow_x+step,shadow_y)[0];
    assert(old_shadow+30<old_lit);
    model[3]=step;
    assert(bf_egl_model(e,0,model,12));
    assert(bf_egl_render(e,camera,18,rgb,sizeof rgb));
    assert(pixel(rgb,shadow_x,shadow_y)[0]+5>=old_lit);
    assert(pixel(rgb,shadow_x+step,shadow_y)[0]<=old_shadow+5);
    assert(pixel(rgb,step*3/2.2,0)[0]>150 && pixel(rgb,step*3/2.2,0)[1]<70);
    bf_egl_close(e);
    return 0;
}
