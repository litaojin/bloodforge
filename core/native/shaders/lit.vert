#version 450
layout(location=0) in vec4 position_rgb;
layout(location=0) out vec3 world;
layout(location=1) flat out vec3 albedo;
#ifdef PACKED_TEXTURES
layout(location=1) in vec3 corner_uv_image;
layout(location=2) out vec2 corner_uv;
layout(location=3) flat out uint image_id;
#endif
layout(push_constant) uniform Matrices { mat4 camera; mat4 light; } pc;

void main() {
    world = position_rgb.xyz;
    uint rgb = uint(position_rgb.w);
    albedo = vec3((rgb >> 16) & 255u, (rgb >> 8) & 255u, rgb & 255u) / 255.0;
#ifdef PACKED_TEXTURES
    // Clip-space W is camera depth, so smooth interpolation computes UV/z
    // divided by 1/z on GPU-clipped triangles.
    corner_uv = corner_uv_image.xy;
    image_id = uint(corner_uv_image.z);
#endif
    vec4 p = pc.camera * vec4(world, 1.0);
    gl_Position = vec4(p.x, -p.y, 0.5 * (p.z + p.w), p.w);
}
