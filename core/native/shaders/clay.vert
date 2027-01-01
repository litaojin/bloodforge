#version 450
layout(location = 0) in vec4 position_and_gray;
layout(location = 0) flat out float gray;
void main() {
    gl_Position = vec4(position_and_gray.xyz, 1.0);
    gray = position_and_gray.w;
}
