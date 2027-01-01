#version 450
#extension GL_GOOGLE_include_directive : require
#define PACKED_IMAGES_BINDING 0
#include "packed_images.glsl"
layout(location = 0) flat in uint rgb;
layout(location = 1) flat in uint image_id;
layout(location = 2) noperspective in vec3 uvq;
layout(location = 0) out vec4 color;

vec3 unpack_rgb(uint word) {
    return vec3(uvec3(word >> 16, word >> 8, word) & 255u) / 255.0;
}

vec3 encode_srgb(vec3 c) {
    return mix(1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, 12.92 * c, lessThanEqual(c, vec3(0.0031308)));
}

void main() {
    if (image_id == 0u) {
        color = vec4(unpack_rgb(rgb), 1.0);
        return;
    }
    // Reconstruct perspective UV on the already projected Color geometry.
    vec2 ratio = uvq.xy / max(uvq.z, 1.17549435e-38);
    color = vec4(encode_srgb(sample_packed_image(image_id, ratio)), 1.0);
}
