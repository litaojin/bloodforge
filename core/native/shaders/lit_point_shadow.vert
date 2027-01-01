#version 450
layout(location=0) in vec3 position;
layout(push_constant) uniform Face {
    vec4 originNear;
    layout(offset=64) mat4 projection;
} pc;

void main() {
    gl_Position = pc.projection * vec4(position - pc.originNear.xyz, 1.0);
}