#version 450
// The shared xyzw vertex shader passes the fourth component flat. Here it
// is a frame-wide power of two, not a shade. gl_FragCoord.z is the affine
// interpolation of numerator / axial_metres, also used by the D32 test.
layout(location = 0) flat in float numerator;
layout(location = 0) out float axial_metres;
void main() {
    axial_metres = numerator / gl_FragCoord.z;
}
