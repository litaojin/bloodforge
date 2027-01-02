#version 450
layout(location=0) in vec3 shadow_position;
layout(location=1) flat in vec3 albedo;
layout(location=2) in vec3 normal_position;
layout(location=0) out vec4 color;
layout(push_constant) uniform Matrices { mat4 camera; mat4 light; } pc;
layout(set=0, binding=0) uniform sampler2D shadowDepth;

// Four depth comparisons with bilinear weights, equivalent to EGL's linear
// shadow compare without requiring optional D32 linear-filter support.
float visibility(vec2 uv, float depth) {
    ivec2 size = textureSize(shadowDepth, 0);
    vec2 p = uv * vec2(size) - 0.5;
    vec2 weight = fract(p);
    ivec2 a = ivec2(floor(p));
    bvec4 lit;
    for (int i = 0; i < 4; ++i) {
        ivec2 xy = clamp(a + ivec2(i & 1, i >> 1), ivec2(0), size - 1);
        lit[i] = depth <= texelFetch(shadowDepth, xy, 0).r;
    }
    return mix(mix(float(lit.x), float(lit.y), weight.x),
               mix(float(lit.z), float(lit.w), weight.x), weight.y);
}

void main() {
    // Translate before interpolation on the relative path so derivatives
    // do not subtract two rounded, large positions. Light lookup still
    // uses the projection of the original shared-space world position.
    vec3 n = normalize(cross(dFdx(normal_position), dFdy(normal_position)));
    vec3 direction = normalize(vec3(pc.light[0].z, pc.light[1].z, pc.light[2].z));
    float cosine = abs(dot(n, direction));
    vec3 light_point = pc.light[3].w != 0.0 ? shadow_position : (pc.light * vec4(shadow_position, 1.0)).xyz;
    vec3 q = light_point * 0.5 + 0.5;
    float sun = cosine * visibility(q.xy, q.z - (0.0004 + 0.0013 * (1.0 - cosine)));
    vec3 base = mix(albedo / 12.92, pow((albedo + 0.055) / 1.055, vec3(2.4)),
                    greaterThan(albedo, vec3(0.04045)));
    vec3 lit = base * (0.39 + 0.61 * sun);
    color = vec4(mix(12.92 * lit, 1.055 * pow(lit, vec3(1.0 / 2.4)) - 0.055,
                     greaterThan(lit, vec3(0.0031308))), 1.0);
}
