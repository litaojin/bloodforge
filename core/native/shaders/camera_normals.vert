#version 450
layout(location = 0) in vec3 ndc;
layout(location = 1) in vec3 face_normal;
layout(location = 0) flat out vec3 winding_normal;

void main() {
    gl_Position = vec4(ndc, 1.0);
    winding_normal = face_normal;
}
