#ifndef BF_PREVIEW_SUN_H
#define BF_PREVIEW_SUN_H

#include <float.h>
#include <math.h>

/* The preview Sun packet is a world-space direction toward the source and
 * three linear radiance components. Keep EGL and Vulkan on the same basis. */
static inline int bf_preview_sun(const double values[6], double direction[3], float radiance[3]) {
    const double length=hypot(hypot(values[0],values[1]),values[2]);
    if (!(length>0 && isfinite(length))) return 0;
    for (int i=0;i<3;++i) {
        if (!(values[3+i]>=0 && isfinite(values[3+i]))) return 0;
        direction[i]=values[i]/length;
        radiance[i]=(float)fmin(values[3+i],FLT_MAX/4);
    }
    return 1;
}

static inline void bf_preview_sun_axes(const double toward[3], double axis[3][3]) {
    const double x=-toward[0], y=-toward[1], z=-toward[2];
    axis[2][0]=x; axis[2][1]=y; axis[2][2]=z;
    // Cross with a world axis that is not nearly parallel to the light.
    const int use_y=fabs(y)<.9;
    const double right[3]={use_y ? z : 0, use_y ? 0 : -z, use_y ? -x : y};
    for (int i=0;i<3;++i) axis[0][i]=right[i];
    axis[1][0]=y*right[2]-z*right[1];
    axis[1][1]=z*right[0]-x*right[2];
    axis[1][2]=x*right[1]-y*right[0];
}

static inline void bf_preview_sun_fit(const double axis[3], double lo, double hi, float matrix[16], int j) {
    const double inv=1/fmax((hi-lo)*.501, .00001);
    for (int k=0;k<3;++k) matrix[4*k+j]=(float)(axis[k]*inv);
    matrix[12+j]=(float)(-(hi+lo)*.5*inv);
}

#endif