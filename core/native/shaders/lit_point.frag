#version 450
#ifdef PACKED_TEXTURES
#extension GL_GOOGLE_include_directive : require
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
    vec3 delta = pc.positionRange.xyz - world;
    float distance2 = dot(delta, delta);
    float d = sqrt(distance2), range = pc.positionRange.w;
    if (range == 0.0 || d < range) {
        float ratio = range > 0.0 ? d / range : 0.0;
        float r2 = ratio * ratio;
        float cutoff = 1.0 - r2 * r2;
        float cosine = abs(dot(n, delta)) / max(d, 0.0001);
        float weight = cosine * cutoff * cutoff / max(distance2, 0.01);
        vec3 axes = abs(delta);
        float faceDistance = max(max(axes.x, axes.y), axes.z);
        float near = pc.powerNear.w;
        float visibility = 1.0;
        if (faceDistance > near) {
            float bias = 0.003 + 0.02 * (1.0 - cosine);
            float reference = near / max(faceDistance * (1.0 - bias), near);
            visibility = texture(shadowDepth, vec4(-delta, reference));
        }
        lit = min(lit + base * pc.powerNear.rgb * (weight * visibility), vec3(1.0));
    }
    color = vec4(mix(12.92 * lit, 1.055 * pow(lit, vec3(1.0 / 2.4)) - 0.055,
                     greaterThan(lit, vec3(0.0031308))), 1.0);
}