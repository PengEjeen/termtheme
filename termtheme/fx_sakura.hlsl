// Cherry petals falling in the wind, for Windows Terminal. Preview: preview/sakura.frag.
// The app prepends SPEED and THEME_BG; the defaults below let the file work on its own.
// Keep this file ASCII: it is compiled by d3dcompiler as it is.
#ifndef SPEED
#define SPEED 1.0
#endif
#ifndef THEME_BG
#define THEME_BG float3(0.027, 0.043, 0.094)
#endif

Texture2D shaderTexture;
SamplerState samplerState;
cbuffer PixelShaderSettings {
    float  Time;
    float  Scale;
    float2 Resolution;
    float4 Background;
};

static const float TIME_WRAP = 3600.0;  // shortcut: the petals jump once an hour
static const float TEXT_DIM  = 0.55;    // how much a petal behind text is thinned
// layers far to near: cell and petal length (logical px), share of cells used, fall and wind (px/s), opacity, soft edge (px)
static const float3 CELL  = float3(92.0, 165.0, 310.0);
static const float3 SIZE  = float3(11.0, 19.0, 32.0);
static const float3 SHARE = float3(0.30, 0.34, 0.26);
static const float3 FALL  = float3(11.0, 19.0, 31.0);
static const float3 WIND  = float3(6.0, 11.0, 19.0);
static const float3 ALPHA = float3(0.42, 0.72, 0.56);
static const float3 SOFT  = float3(1.0, 1.0, 3.0);

uint hashU(uint x) {
    x ^= x >> 16; x *= 0x7feb352du;
    x ^= x >> 15; x *= 0x846ca68bu;
    return x ^ (x >> 16);
}
uint hash2(int2 p, uint seed) {
    return hashU(asuint(p.x) * 0x8da6b343u ^ asuint(p.y) * 0xd8163841u ^ seed * 0xcb1ab31fu);
}
float nextRand(inout uint h) {
    h = hashU(h + 0x9e3779b9u);
    return float(h >> 8) * (1.0 / 16777216.0);
}

// One petal per cell at most, and it never leaves its cell, so one lookup per layer is enough.
// Returns straight colour and coverage.
float4 petals(float2 frag, int layer, float T, bool paper) {
    float cell = CELL[layer];
    float gust = 26.0 * sin(T * 0.11) + 12.0 * sin(T * 0.29 + 1.7);
    float2 q = frag / Scale - float2(WIND[layer] * T + gust * (0.4 + 0.3 * float(layer)), FALL[layer] * T);
    float2 id = floor(q / cell);
    uint h = hash2(int2(id), 71u + uint(layer));
    if (nextRand(h) >= SHARE[layer]) return float4(0.0, 0.0, 0.0, 0.0);

    float2 centre;
    centre.x = lerp(0.28, 0.72, nextRand(h));
    centre.y = lerp(0.28, 0.72, nextRand(h));
    float phase = nextRand(h) * 6.2831853;
    float rate = lerp(0.5, 1.1, nextRand(h));
    centre.x += 0.11 * sin(T * rate * 0.8 + phase);          // side to side
    centre.y += 0.045 * sin(T * rate * 1.6 + phase * 2.0);   // it lifts a little at each turn
    float size = SIZE[layer] * lerp(0.75, 1.2, nextRand(h));
    float angle = phase + T * lerp(-0.55, 0.55, nextRand(h)) + 0.6 * sin(T * rate + phase);
    float flip = cos(T * rate * 1.3 + phase * 3.0);          // tumbling: seen edge on, then face on
    float squash = lerp(0.40, 1.0, abs(flip));

    float2 d = q - (id + centre) * cell;
    float ca = cos(angle), sa = sin(angle);
    float2 l = float2(ca * d.x + sa * d.y, -sa * d.x + ca * d.y);
    l.y /= squash;
    float u = l.x / size + 0.5;                              // 0 at the stem, 1 at the notched tip
    float v = l.y / size + 0.10 * (u - 0.5) * (u - 0.5);     // slightly curled
    float w = 0.43 * sqrt(max(sin(3.14159265 * pow(saturate(u), 0.82)), 0.0));
    float tip = 1.0 - 0.23 * max(1.0 - abs(v) / 0.19, 0.0);
    float sd = max(abs(v) - w, max(u - tip, -u)) * size * lerp(1.0, squash, 0.5) * Scale;
    float cover = saturate(0.5 - sd / (SOFT[layer] * Scale));
    if (cover <= 0.0) return float4(0.0, 0.0, 0.0, 0.0);

    float3 stem = paper ? float3(0.80, 0.30, 0.47) : float3(0.93, 0.52, 0.66);
    float3 edge = paper ? float3(0.95, 0.62, 0.72) : float3(1.00, 0.85, 0.89);
    float3 col = lerp(stem, edge, smoothstep(0.05, 0.75, u));
    float vein = v / 0.035;
    col *= 1.0 - 0.10 * exp(-vein * vein) * (1.0 - smoothstep(0.3, 0.85, u));
    col = flip < 0.0 ? lerp(col, float3(1.0, 0.93, 0.95), 0.22) : col;   // paler underside
    col *= 0.86 + 0.14 * abs(flip);
    return float4(saturate(col), cover * ALPHA[layer]);
}

float textMask(float2 uv) {
    float sum = 0.0;
    for (int k = 0; k < 12; k++) {
        float angle = 0.5236 * float(k);
        float radius = (k & 1) ? 14.0 : 5.0;
        float2 off = float2(cos(angle), sin(angle)) * radius * Scale / Resolution;
        sum += shaderTexture.SampleLevel(samplerState, uv + off, 0).a;
    }
    return saturate(sum / 12.0 * 3.5);
}

float4 main(float4 pos : SV_POSITION, float2 tex : TEXCOORD) : SV_TARGET {
    float4 term = shaderTexture.Sample(samplerState, tex);  // premultiplied; default background has alpha 0
    float time = Time * SPEED;
    float T = time - TIME_WRAP * floor(time / TIME_WRAP);
    bool paper = dot(THEME_BG, float3(0.299, 0.587, 0.114)) > 0.5;
    float4 acc = float4(0.0, 0.0, 0.0, 0.0);                // premultiplied, far to near
    for (int i = 0; i < 3; i++) {
        float4 p = petals(tex * Resolution, i, T, paper);
        acc = float4(p.rgb * p.a, p.a) + acc * (1.0 - p.a);
    }
    float thin = 1.0 - TEXT_DIM * textMask(tex);
    return term + acc * thin * (1.0 - term.a);              // petals pass behind the text
}
