// Add the point contribution to linear RGB, in EGL operation order.
vec3 add_point_light(vec3 lit, vec3 base, vec3 n, vec3 world, vec4 positionRange,
                     vec4 powerNear, samplerCubeShadow shadowDepth) {
    vec3 delta = positionRange.xyz - world;
    float distance2 = dot(delta, delta);
    float d = sqrt(distance2), range = positionRange.w;
    if (range == 0.0 || d < range) {
        float ratio = range > 0.0 ? d / range : 0.0;
        float r2 = ratio * ratio;
        float cutoff = 1.0 - r2 * r2;
        float cosine = abs(dot(n, delta)) / max(d, 0.0001);
        float weight = cosine * cutoff * cutoff / max(distance2, 0.01);
        vec3 axes = abs(delta);
        float faceDistance = max(max(axes.x, axes.y), axes.z);
        float near = powerNear.w;
        float visibility = 1.0;
        if (faceDistance > near) {
            float bias = 0.003 + 0.02 * (1.0 - cosine);
            float reference = near / max(faceDistance * (1.0 - bias), near);
            visibility = texture(shadowDepth, vec4(-delta, reference));
        }
        lit = min(lit + base * powerNear.rgb * (weight * visibility), vec3(1.0));
    }
    return lit;
}
