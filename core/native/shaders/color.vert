#version 450
layout(location = 0) in vec4 position_rgb;
layout(location = 1) in vec4 uvq_image;
layout(location = 0) flat out uint rgb;
layout(location = 1) flat out uint image_id;
layout(location = 2) noperspective out vec3 uvq;

void main() {
    gl_Position = vec4(position_rgb.xyz, 1.0);
    rgb = uint(position_rgb.w);
    image_id = uint(uvq_image.w);
    uvq = uvq_image.xyz;
}
