#include <fenv.h>
#include <float.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "preview_vulkan.h"

#if defined(__FAST_MATH__)
#error The directed bounds require strict IEEE arithmetic
#endif
_Static_assert(FLT_RADIX == 2 && DBL_MANT_DIG == 53 && DBL_MAX_EXP == 1024 &&
               FLT_MANT_DIG == 24 && FLT_MAX_EXP == 128 && sizeof(float) == 4 &&
               FLT_EVAL_METHOD == 0, "binary32 and binary64 arithmetic required");

/* Interval endpoints enclose the real operations on the already clipped
 * binary64 input. Each elementary, RN operation expands out by one ULP;
 * no fused contraction of separate multiply and add operations is allowed.
 * Do not use a relative determinant cutoff: small, well-conditioned triangles
 * can have meaningful planes, and an ill-conditioned one might never win. */
typedef struct { double lo, hi; } Bound;
typedef struct { double x, y, q; Bound sx, sy; } DepthPlane;

static Bound outward(double lo, double hi)
{
    return (Bound){nextafter(lo, -INFINITY), nextafter(hi, INFINITY)};
}

static Bound delta(double x, double y)
{
    if (x == y) return (Bound){0, 0};
    double d = x - y;
    return outward(d, d);
}

static Bound sub(Bound a, Bound b)
{
    return outward(a.lo - b.hi, a.hi - b.lo);
}

static Bound add(Bound a, Bound b)
{
    return outward(a.lo + b.lo, a.hi + b.hi);
}

static Bound mul(Bound a, Bound b)
{
    double ll = a.lo * b.lo, lh = a.lo * b.hi, hl = a.hi * b.lo, hh = a.hi * b.hi;
    return outward(fmin(fmin(ll, lh), fmin(hl, hh)), fmax(fmax(ll, lh), fmax(hl, hh)));
}

static bool bound_finite(Bound a)
{
    return isfinite(a.lo) && isfinite(a.hi);
}

static bool make_plane(DepthPlane *p, const double *xy, const double *q)
{
    for (unsigned i = 0; i < 3; ++i)
        if (!(fabs(xy[2*i]) <= 0x1p32 && fabs(xy[2*i+1]) <= 0x1p32 && q[i] > 0 && q[i] <= 2))
            return false;
    Bound bx = delta(xy[2], xy[0]), by = delta(xy[3], xy[1]);
    Bound cx = delta(xy[4], xy[0]), cy = delta(xy[5], xy[1]);
    Bound d = sub(mul(bx, cy), mul(by, cx));
    if (!bound_finite(d) || !(d.lo > 0 || d.hi < 0)) return false;
    Bound invdet = outward(1 / d.hi, 1 / d.lo);
    if (!bound_finite(invdet)) return false;
    Bound bq = delta(q[1], q[0]), cq = delta(q[2], q[0]);
    Bound sx = mul(sub(mul(bq, cy), mul(by, cq)), invdet);
    Bound sy = mul(sub(mul(bx, cq), mul(bq, cx)), invdet);
    if (!bound_finite(sx) || !bound_finite(sy)) return false;
    *p = (DepthPlane){xy[0], xy[1], q[0], sx, sy};
    return true;
}

/* The image is row-major, top-first: exact logical centers (x+.5,y+.5).
 * In-place conversion keeps the existing four-byte per-pixel budget. Only
 * the integer attachment selects a primitive; this never scans a triangle's
 * coverage or compares two depths. D32 and draw order remain untouched. */
uint32_t bf_vulkan_resolve_depth(uint32_t w, uint32_t h, double near_m,
    const double *xy, uint64_t nxy, const double *q, uint64_t nq, uint8_t *image, uint64_t bytes)
{
    volatile double min_normal = DBL_MIN, min_subnormal = DBL_TRUE_MIN;
    if (!w || !h || !(near_m > 0) || !isfinite(near_m) || !image ||
        bytes % 4 || bytes / 4 != (uint64_t)w*h || nq > BF_VULKAN_MAX_FLOATS / 4 ||
        nq % 3 || nxy != 2*nq || (nq && (!xy || !q)) || fegetround() != FE_TONEAREST ||
        !(min_normal * 0.5 > 0) || !(min_subnormal * 2 > 0))
        return 1;
    uint32_t last = 0;
    DepthPlane p;
    for (uint32_t y = 0; y < h; ++y) {
        for (uint32_t x = 0; x < w; ++x, image += 4) {
            uint32_t key = (uint32_t)image[0] | (uint32_t)image[1] << 8 |
                (uint32_t)image[2] << 16 | (uint32_t)image[3] << 24;
            if (!key) continue;
            if (key != last) {
                if (key > nq/3 || !make_plane(&p, xy + 6*(key-1), q + 3*(key-1))) return 1;
                last = key;
            }
            // Quantized raster coverage can extend beyond the mathematical
            // triangle. Extrapolate, not clamp; explicitly refuse a nonpositive
            // or uncertifiable value rather than changing mask or using D32.
            Bound z = add((Bound){p.q, p.q}, add(mul(p.sx, delta(x + .5, p.x)),
                                                   mul(p.sy, delta(y + .5, p.y))));
            if (!bound_finite(z) || !(z.lo > 0)) return 1;
            Bound metres = outward(near_m / z.hi, near_m / z.lo);
            if (!bound_finite(metres) || metres.lo < FLT_MIN || metres.hi > FLT_MAX ||
                metres.hi - metres.lo > 0x1p-22 * metres.lo) return 1;
            // Midpoint then one binary32 rounding, with relative rounding
            // <= 2^-24. The arithmetic budget is smaller than the external
            // parity gate; that gate additionally measures geometry error.
            float value = (float)(metres.lo + .5 * (metres.hi - metres.lo));
            uint32_t bits;
            memcpy(&bits, &value, sizeof(bits));
            for (unsigned b = 0; b < 4; ++b) image[b] = (uint8_t)(bits >> (8*b));
        }
    }
    return 0;
}
