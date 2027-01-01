#version 450
layout(location = 0) flat in uint rgb;
layout(location = 1) flat in uint image_id;
layout(location = 2) noperspective in vec3 uvq;
layout(location = 0) out vec4 color;
layout(set = 0, binding = 0, std430) readonly buffer PackedImages {
    uint data[];
} images;

vec3 unpack_rgb(uint word) {
    return vec3(uvec3(word >> 16, word >> 8, word) & 255u) / 255.0;
}

vec3 decode_srgb(vec3 c) {
    return mix(pow((c + 0.055) / 1.055, vec3(2.4)), c / 12.92, lessThanEqual(c, vec3(0.04045)));
}

vec3 encode_srgb(vec3 c) {
    return mix(1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, 12.92 * c, lessThanEqual(c, vec3(0.0031308)));
}

int wrap_adjacent(int p, int size) {
    return p < 0 ? p + size : (p >= size ? p - size : p);
}

vec3 texel(uint offset, ivec2 size, ivec2 p) {
    int x = wrap_adjacent(p.x, size.x), y = wrap_adjacent(p.y, size.y);
    uint at = offset + 3u * uint(y * size.x + x);
    uint shift = 8u * (at & 3u);
    uint rgb8 = images.data[at >> 2] >> shift;
    if (shift >= 16u) rgb8 |= images.data[(at >> 2) + 1u] << (32u - shift);
    return decode_srgb(vec3(uvec3(rgb8, rgb8 >> 8, rgb8 >> 16) & 255u) / 255.0);
}

void main() {
    if (image_id == 0u) {
        color = vec4(unpack_rgb(rgb), 1.0);
        return;
    }
    // Table triples are (byte offset, width, height). Interpolate UV/z and
    // 1/z on the projected triangle, then repeat-wrap and flip V once.
    uint entry = 3u * (image_id - 1u);
    uint offset = images.data[entry];
    ivec2 size = ivec2(images.data[entry + 1u], images.data[entry + 2u]);
    // The authored UVs, shifted by one integer offset per triangle, are
    // bounded by 2e12. Keep texture addresses in range even if hardware
    // interpolation on an extreme/sliver primitive loses precision.
    vec2 ratio = uvq.xy / max(uvq.z, 1.17549435e-38);
    if (any(isnan(ratio))) discard;
    vec2 uv = fract(clamp(ratio, vec2(-2e12), vec2(2e12)));
    vec2 p = vec2(uv.x, 1.0 - uv.y) * vec2(size) - 0.5;
    ivec2 a = ivec2(floor(p));
    vec2 t = fract(p);
    vec3 top = mix(texel(offset, size, a), texel(offset, size, a + ivec2(1, 0)), t.x);
    vec3 bottom = mix(texel(offset, size, a + ivec2(0, 1)), texel(offset, size, a + ivec2(1, 1)), t.x);
    color = vec4(encode_srgb(mix(top, bottom, t.y)), 1.0);
}
