#version 300 es
// Preview of termtheme/fx_sakura.hlsl. Keep the two in step.
precision highp float;
precision highp int;

const float TIME_WRAP = 3600.0;
const float TEXT_DIM  = 0.55;
const vec3 CELL  = vec3(92.0, 165.0, 310.0);
const vec3 SIZE  = vec3(11.0, 19.0, 32.0);
const vec3 SHARE = vec3(0.30, 0.34, 0.26);
const vec3 FALL  = vec3(11.0, 19.0, 31.0);
const vec3 WIND  = vec3(6.0, 11.0, 19.0);
const vec3 ALPHA = vec3(0.42, 0.72, 0.56);
const vec3 SOFT  = vec3(1.0, 1.0, 3.0);

uniform float Time;
uniform float Scale;
uniform vec2  Resolution;
uniform vec4  Background;
uniform float uBrightness;
uniform float uStars;
uniform float uMilky;
uniform float uMeteor;
uniform float uTextDim;
uniform vec4  uTextRect;                        // x, y, w, h in device px from the top left; w = 0: none

out vec4 outColor;

uint hashU(uint x) {
    x ^= x >> 16; x *= 0x7feb352du;
    x ^= x >> 15; x *= 0x846ca68bu;
    return x ^ (x >> 16);
}
uint hash2(ivec2 p, uint seed) {
    return hashU(uint(p.x) * 0x8da6b343u ^ uint(p.y) * 0xd8163841u ^ seed * 0xcb1ab31fu);
}
float nextRand(inout uint h) {
    h = hashU(h + 0x9e3779b9u);
    return float(h >> 8) * (1.0 / 16777216.0);
}

vec4 petals(vec2 frag, int layer, float T, bool paper) {
    float cell = CELL[layer];
    float gust = 26.0 * sin(T * 0.11) + 12.0 * sin(T * 0.29 + 1.7);
    vec2 q = frag / Scale - vec2(WIND[layer] * T + gust * (0.4 + 0.3 * float(layer)), FALL[layer] * T);
    vec2 id = floor(q / cell);
    uint h = hash2(ivec2(id), 71u + uint(layer));
    if (nextRand(h) >= SHARE[layer]) return vec4(0.0);

    vec2 centre;
    centre.x = mix(0.28, 0.72, nextRand(h));
    centre.y = mix(0.28, 0.72, nextRand(h));
    float phase = nextRand(h) * 6.2831853;
    float rate = mix(0.5, 1.1, nextRand(h));
    centre.x += 0.11 * sin(T * rate * 0.8 + phase);
    centre.y += 0.045 * sin(T * rate * 1.6 + phase * 2.0);
    float size = SIZE[layer] * mix(0.75, 1.2, nextRand(h));
    float angle = phase + T * mix(-0.55, 0.55, nextRand(h)) + 0.6 * sin(T * rate + phase);
    float flip = cos(T * rate * 1.3 + phase * 3.0);
    float squash = mix(0.40, 1.0, abs(flip));

    vec2 d = q - (id + centre) * cell;
    float ca = cos(angle), sa = sin(angle);
    vec2 l = vec2(ca * d.x + sa * d.y, -sa * d.x + ca * d.y);
    l.y /= squash;
    float u = l.x / size + 0.5;
    float v = l.y / size + 0.10 * (u - 0.5) * (u - 0.5);
    float w = 0.43 * sqrt(max(sin(3.14159265 * pow(clamp(u, 0.0, 1.0), 0.82)), 0.0));
    float tip = 1.0 - 0.23 * max(1.0 - abs(v) / 0.19, 0.0);
    float sd = max(abs(v) - w, max(u - tip, -u)) * size * mix(1.0, squash, 0.5) * Scale;
    float cover = clamp(0.5 - sd / (SOFT[layer] * Scale), 0.0, 1.0);
    if (cover <= 0.0) return vec4(0.0);

    vec3 stem = paper ? vec3(0.80, 0.30, 0.47) : vec3(0.93, 0.52, 0.66);
    vec3 edge = paper ? vec3(0.95, 0.62, 0.72) : vec3(1.00, 0.85, 0.89);
    vec3 col = mix(stem, edge, smoothstep(0.05, 0.75, u));
    float vein = v / 0.035;
    col *= 1.0 - 0.10 * exp(-vein * vein) * (1.0 - smoothstep(0.3, 0.85, u));
    col = flip < 0.0 ? mix(col, vec3(1.0, 0.93, 0.95), 0.22) : col;
    col *= 0.86 + 0.14 * abs(flip);
    return vec4(clamp(col, 0.0, 1.0), cover * ALPHA[layer]);
}

float textMask(vec2 frag) {
    if (uTextRect.z <= 0.0) return 0.0;
    float radius = 40.0 * Scale;
    vec2 half_ = uTextRect.zw * 0.5;
    vec2 q = abs(frag - uTextRect.xy - half_) - half_ + radius;
    float sd = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - radius;
    return 1.0 - smoothstep(-30.0 * Scale, 90.0 * Scale, sd);
}

void main() {
    vec2 frag = vec2(gl_FragCoord.x, Resolution.y - gl_FragCoord.y);
    float T = Time - TIME_WRAP * floor(Time / TIME_WRAP);
    bool paper = dot(Background.rgb, vec3(0.299, 0.587, 0.114)) > 0.5;
    vec4 acc = vec4(0.0);
    for (int i = 0; i < 3; i++) {
        vec4 p = petals(frag, i, T, paper);
        acc = vec4(p.rgb * p.a, p.a) + acc * (1.0 - p.a);
    }
    acc *= (1.0 - TEXT_DIM * uTextDim * textMask(frag)) * min(uBrightness, 1.0);
    outColor = vec4(acc.rgb + Background.rgb * (1.0 - acc.a), 1.0);
}
