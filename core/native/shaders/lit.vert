#version 450
layout(location=0) in vec4 position_rgb;
layout(location=0) out vec3 shadow_position;
layout(location=1) flat out vec3 albedo;
layout(location=2) out vec3 normal_position;
layout(push_constant) uniform Matrices { mat4 camera; mat4 light; } pc;

void main() {
    vec3 world = position_rgb.xyz;
    uint rgb = uint(position_rgb.w);
    albedo = vec3((rgb >> 16) & 255u, (rgb >> 8) & 255u, rgb & 255u) / 255.0;
    if (pc.light[3].w != 0.0) {
        vec3 center = vec3(pc.camera[0].w, pc.camera[1].w, pc.camera[2].w);
        normal_position = world - center;
        // Interpolate the same normalized light-space coordinates that the
        // shadow draw computes, rather than projecting rounded world samples.
        shadow_position = (pc.light * vec4(world, 1.0)).xyz;
        vec3 p = mat3(pc.camera) * normal_position;
        // p.z is positive eye depth, not clip Z. Apply the near plane
        // before scaling by far/(far-near); the result is Vulkan clip Z.
        precise float z = (p.z - pc.camera[3].x) * pc.camera[3].y;
        gl_Position = vec4(p.x, -p.y, z, p.z);
    } else {
        shadow_position = world;
        normal_position = world;
        vec4 p = pc.camera * vec4(world, 1.0);
        gl_Position = vec4(p.x, -p.y, 0.5 * (p.z + p.w), p.w);
    }
}
