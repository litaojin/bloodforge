#version 450
layout(push_constant) uniform Face { vec4 originNear; } pc;

void main() {
    // Match EGL reciprocal face depth, independent of finite/infinite clipping.
    gl_FragDepth = pc.originNear.w * gl_FragCoord.w;
}