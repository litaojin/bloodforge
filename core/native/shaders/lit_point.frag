#version 450
#extension GL_GOOGLE_include_directive : require
#include "lit_point_light.glsl"
#ifdef PACKED_TEXTURES
#define PACKED_IMAGES_BINDING 1
#include "packed_images.glsl"
layout(location=2) in vec2 corner_uv;
layout(location=3) flat in uint image_id;
#endif
layout(location=0) in vec3 world;
layout(location=1) flat in vec3 albedo;
layout(location=0) out vec4 color;
layout(push_constant) uniform Point {
    layout(offset=64) vec4 positionRange;
    vec4 powerNear;
} pc;
layout(set=0, binding=0) uniform samplerCubeShadow shadowDepth;

void main() {
    vec3 n = normalize(cross(dFdx(world), dFdy(world)));
    vec3 base = mix(albedo / 12.92, pow((albedo + 0.055) / 1.055, vec3(2.4)),
                    greaterThan(albedo, vec3(0.04045)));
#ifdef PACKED_TEXTURES
    if (image_id != 0u) base *= sample_packed_image(image_id, corner_uv);
#endif
    vec3 lit = base * 0.39;
    lit = add_point_light(lit, base, n, world, pc.positionRange, pc.powerNear, shadowDepth);
    color = vec4(mix(12.92 * lit, 1.055 * pow(lit, vec3(1.0 / 2.4)) - 0.055,
                     greaterThan(lit, vec3(0.0031308))), 1.0);
}