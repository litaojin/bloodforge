layout(set = 0, binding = PACKED_IMAGES_BINDING, std430) readonly buffer PackedImages {
    uint data[];
} images;

vec3 decode_srgb(vec3 c) {
    return mix(pow((c + 0.055) / 1.055, vec3(2.4)), c / 12.92, lessThanEqual(c, vec3(0.04045)));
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

vec3 sample_packed_image(uint id, vec2 ratio) {
    // Table triples are (byte offset, width, height). Repeat and flip V once.
    uint entry = 3u * (id - 1u);
    uint offset = images.data[entry];
    ivec2 size = ivec2(images.data[entry + 1u], images.data[entry + 2u]);
    // Keep addresses in range even if precision is lost on extreme triangles.
    if (any(isnan(ratio))) discard;
    vec2 uv = fract(clamp(ratio, vec2(-2e12), vec2(2e12)));
    vec2 p = vec2(uv.x, 1.0 - uv.y) * vec2(size) - 0.5;
    ivec2 a = ivec2(floor(p));
    vec2 t = fract(p);
    vec3 top = mix(texel(offset, size, a), texel(offset, size, a + ivec2(1, 0)), t.x);
    vec3 bottom = mix(texel(offset, size, a + ivec2(0, 1)), texel(offset, size, a + ivec2(1, 1)), t.x);
    return mix(top, bottom, t.y);
}