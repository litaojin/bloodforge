#version 450
layout(location = 0) flat in vec3 winding_normal;
layout(location = 0) out vec4 normal;

void main() {
    normal = vec4(winding_normal, 0.0);
}
