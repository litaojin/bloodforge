#version 450
layout(location=0) in vec4 position_rgb;
layout(push_constant) uniform Matrices { mat4 camera; mat4 light; } pc;

void main() {
    vec4 p = pc.light * vec4(position_rgb.xyz, 1.0);
    // Shadow texture coordinates follow the light's axes, not the camera.
    gl_Position = vec4(p.xy, 0.5 * (p.z + 1.0), 1.0);
}
