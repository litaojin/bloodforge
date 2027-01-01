#version 450
layout(location = 0) in vec3 position;
layout(location = 1) in uint object_id;
layout(location = 0) flat out uint id;
void main() {
    gl_Position = vec4(position, 1.0);
    id = object_id;
}