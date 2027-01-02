#version 450
layout(location = 0) flat in uint id;
layout(location = 0) out uint object_id;
void main() {
    object_id = id;
}