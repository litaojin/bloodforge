#version 450
#if defined(PACKED_TEXTURES) || defined(MIXED_LIGHTS)
#extension GL_GOOGLE_include_directive : require
#endif
#ifdef MIXED_LIGHTS
#include "lit_point_light.glsl"
layout(set=0, binding=2) uniform samplerCubeShadow pointShadow;
layout(constant_id=5) const float pointX = 0.0;
layout(constant_id=6) const float pointY = 0.0;
layout(constant_id=7) const float pointZ = 0.0;
layout(constant_id=8) const float pointRange = 0.0;
layout(constant_id=9) const float pointR = 0.0;
layout(constant_id=10) const float pointG = 0.0;
layout(constant_id=11) const float pointB = 0.0;
layout(constant_id=12) const float pointNear = 0.0;
#endif
#ifdef PACKED_TEXTURES
#define PACKED_IMAGES_BINDING 1
#include "packed_images.glsl"
layout(location=2) in vec2 corner_uv;
layout(location=3) flat in uint image_id;
layout(constant_id=4) const bool tintTexture = false;
#endif
layout(location=0) in vec3 world;
layout(location=1) flat in vec3 albedo;
layout(location=0) out vec4 color;
layout(push_constant) uniform Matrices { mat4 camera; mat4 light; } pc;
layout(set=0, binding=0) uniform sampler2D shadowDepth;
layout(constant_id=0) const float sunR = 0.0;
layout(constant_id=1) const float sunG = 0.0;
layout(constant_id=2) const float sunB = 0.0;
layout(constant_id=3) const bool savedSun = false;

// Four depth comparisons with bilinear weights, equivalent to EGL's linear
// shadow compare without requiring optional D32 linear-filter support.
float visibility(vec2 uv, float depth) {
    ivec2 size = textureSize(shadowDepth, 0);
    vec2 p = uv * vec2(size) - 0.5;
    vec2 weight = fract(p);
    ivec2 a = ivec2(floor(p));
    bvec4 lit;
    for (int i = 0; i < 4; ++i) {
        ivec2 xy = clamp(a + ivec2(i & 1, i >> 1), ivec2(0), size - 1);
        lit[i] = depth <= texelFetch(shadowDepth, xy, 0).r;
    }
    return mix(mix(float(lit.x), float(lit.y), weight.x),
               mix(float(lit.z), float(lit.w), weight.x), weight.y);
}

void main() {
    vec3 n = normalize(cross(dFdx(world), dFdy(world)));
    vec3 direction = normalize(vec3(pc.light[0].z, pc.light[1].z, pc.light[2].z));
    float cosine = abs(dot(n, direction));
    vec3 q = (pc.light * vec4(world, 1.0)).xyz * 0.5 + 0.5;
    float sun = cosine * visibility(q.xy, q.z - (0.0004 + 0.0013 * (1.0 - cosine)));
    vec3 base = mix(albedo / 12.92, pow((albedo + 0.055) / 1.055, vec3(2.4)),
                    greaterThan(albedo, vec3(0.04045)));
#ifdef PACKED_TEXTURES
    if (image_id != 0u) {
        vec3 texel = sample_packed_image(image_id, corner_uv);
        base = tintTexture ? texel * base : texel;
    }
#endif
    vec3 lit = base * (0.39 + 0.61 * sun);
    if (savedSun) lit = min(base * (0.39 + vec3(sunR, sunG, sunB) * sun), vec3(1.0));
#ifdef MIXED_LIGHTS
    lit = add_point_light(lit, base, n, world, vec4(pointX, pointY, pointZ, pointRange),
                          vec4(pointR, pointG, pointB, pointNear), pointShadow);
#endif
    color = vec4(mix(12.92 * lit, 1.055 * pow(lit, vec3(1.0 / 2.4)) - 0.055,
                     greaterThan(lit, vec3(0.0031308))), 1.0);
}
