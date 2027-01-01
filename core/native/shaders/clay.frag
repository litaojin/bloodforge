#version 450
layout(location = 0) flat in float gray;
layout(location = 0) out vec4 color;
void main() {
    color = vec4(gray, gray, gray, 1.0);
}
