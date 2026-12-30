// Ink spreading and fading on paper, for Windows Terminal. Preview: preview/ink.frag.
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

static const float TIME_WRAP  = 3600.0;   // shortcut: the drops restart once an hour
static const int   DROPS      = 6;
static const float TEXT_DIM   = 0.55;     // how much the ink behind text is thinned
static const float3 INK_LIGHT = float3(0.085, 0.100, 0.145);  // on light paper
static const float3 INK_DARK  = float3(0.560, 0.660, 0.850);  // on a dark background: pale wash
static const float ALPHA_LIGHT = 0.42;
static const float ALPHA_DARK  = 0.20;

uint mixU(uint h) {
    h = (h ^ (h >> 15)) * 0x2c1b3c6du;
    h = (h ^ (h >> 13)) * 0x297a2d39u;
    return h ^ (h >> 16);
}
uint hash2(int2 p, uint seed) {
    return mixU(asuint(p.x) * 0x8da6b343u ^ asuint(p.y) * 0xd8163841u ^ seed * 0xcb1ab31fu);
}
float vnoise2(float2 p, uint seed) {
    float2 i = floor(p), f = p - i;
    f = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    int2 c = int2(i);
    float a = float(hash2(c, seed) >> 8), b = float(hash2(c + int2(1, 0), seed) >> 8);
    float d = float(hash2(c + int2(0, 1), seed) >> 8), e = float(hash2(c + int2(1, 1), seed) >> 8);
    return lerp(lerp(a, b, f.x), lerp(d, e, f.x), f.y) * (1.0 / 16777216.0);
}
float fbm(float2 p, int octaves, uint seed) {   // [0, 1], mean 0.5
    float sum = 0.0, amp = 0.5, total = 0.0;
    for (int o = 0; o < octaves; o++) {
        sum += amp * vnoise2(p, seed + uint(o));
        total += amp;
        amp *= 0.55;
        p = float2(1.6 * p.x + 1.2 * p.y, 1.6 * p.y - 1.2 * p.x) + 7.3;
    }
    return sum / total;
}
float bell(float x, float width) { float v = x / width; return exp(-v * v); }

// how much ink lies on the paper here, [0, 1]
float inkAmount(float2 frag, float T) {
    float2 p = frag / Resolution.y;             // screen heights
    float aspect = Resolution.x / Resolution.y;
    // capillary feathering belongs to the paper, so all drops share it
    float2 along = float2(0.83 * p.x + 0.56 * p.y, 0.83 * p.y - 0.56 * p.x);   // tilted: a level lattice looks like pixels
    float fibre = fbm(along * float2(58.0, 30.0), 3, 31u) - 0.5;
    float fibre2 = fbm(along.yx * float2(52.0, 28.0) + 11.0, 2, 37u) - 0.5;
    float amount = 0.0;
    for (int i = 0; i < DROPS; i++) {
        float period = 27.0 + 4.3 * float(i);   // different periods, so the drops never fall in step
        float t = T / period + 0.618 * float(i + 1);
        float cycle = floor(t), age = t - cycle;
        uint h = hash2(int2(int(cycle), i), 17u);
        float4 r = float4(float(h >> 24), float((h >> 16) & 255u), float((h >> 8) & 255u), float(h & 255u)) / 256.0;
        // text starts at the left, so drops lean to the right
        float2 centre = float2(lerp(0.06, 0.98, sqrt(max(r.x, 0.0))) * aspect, lerp(0.06, 0.94, r.y));
        float full = lerp(0.11, 0.30, r.z * r.z);
        float radius = full * (0.10 + 0.90 * pow(saturate(age * 1.35), 0.42));  // fast at first, then creeping
        float2 d = p - centre;
        if (dot(d, d) > 4.0 * radius * radius) continue;

        float2 q = p * 8.0 + float2(float(i) * 13.1, r.w * 47.0);
        float lobes = fbm(q, 4, 43u) - 0.5;
        float dist = length(d) / radius + lobes * 0.85 + (fibre + fibre2) * 0.17;
        float tone = fbm(q * 2.3 + 5.0, 3, 53u);
        float body = 1.0 - smoothstep(0.86, 1.00, dist);
        float ink = body * (0.14 + 0.55 * tone * tone)
                  + bell(dist - 0.92, 0.065) * 0.36                  // pigment gathers at the wet edge
                  + bell(dist - 0.52, 0.050) * tone * 0.22           // an older tide line
                  + bell(dist, 0.30) * 0.50                          // where the brush touched
                  + (1.0 - smoothstep(0.90, 1.38, dist)) * 0.10;     // water running ahead of the pigment
        float life = smoothstep(0.0, 0.045, age) * (1.0 - smoothstep(0.50, 1.0, age));
        amount = 1.0 - (1.0 - amount) * (1.0 - saturate(ink) * life);

        // a few flecks thrown off when the drop lands
        for (int k = 0; k < 3; k++) {
            uint s = hash2(int2(int(cycle), i * 3 + k), 61u);
            float angle = float(s & 1023u) * (6.2831853 / 1024.0);
            float away = full * (1.05 + 0.6 * float((s >> 10) & 255u) / 256.0);
            float size = full * (0.014 + 0.030 * float((s >> 18) & 255u) / 256.0);
            float e = length(d - float2(cos(angle), sin(angle)) * away) / size + fibre * 1.6;
            float fleck = (1.0 - smoothstep(0.65, 1.1, e)) * 0.55 * life;
            amount = 1.0 - (1.0 - amount) * (1.0 - fleck);
        }
    }
    return amount;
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
    float2 frag = tex * Resolution;
    bool paper = dot(THEME_BG, float3(0.299, 0.587, 0.114)) > 0.5;
    float alpha = inkAmount(frag, T) * (paper ? ALPHA_LIGHT : ALPHA_DARK) * (1.0 - TEXT_DIM * textMask(tex));
    float grain = float(hash2(int2(frag), 901u) >> 8) * (1.0 / 16777216.0) - 0.5;
    alpha = saturate(alpha + (alpha > 0.002 ? grain / 255.0 : 0.0));
    float under = alpha * (1.0 - term.a);       // the ink lies behind the text
    return float4(term.rgb + (paper ? INK_LIGHT : INK_DARK) * under, term.a + under);
}
