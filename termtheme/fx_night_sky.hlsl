// Night sky for Windows Terminal (experimental.pixelShaderPath). Port of preview/night_sky.frag.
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

// ---------------- tunables ----------------
static const float BRIGHTNESS      = 1.0;
static const float STAR_DENSITY    = 1.0;
static const float MILKYWAY        = 1.0;
static const float METEOR_INTERVAL = 12.0;             // mean seconds between shooting stars
static const float TEXT_DIM        = 0.45;             // how much the sky behind text is dimmed
static const float DRIFT           = 0.9;              // logical px per second, along the Milky Way
static const float TIME_WRAP       = 131072.0;         // seconds; keeps float time finer than 1/60 s
static const float2 BAND_CENTER    = float2(0.60, 0.40); // fraction of Resolution
static const float2 BAND_AXIS      = float2(0.866, -0.5);// y is down, so the band rises to the right
static const float BAND_WIDTH      = 0.17;             // in screen heights
static const float3 SKY_TOP        = float3(0.012, 0.018, 0.040);
static const float3 SKY_MID        = float3(0.026, 0.040, 0.082);
static const float3 SKY_HORIZON    = float3(0.112, 0.124, 0.186);
static const float BG_TINT         = 0.15;             // share of the terminal background colour at the zenith
static const float3 MILKY_COOL     = float3(0.070, 0.092, 0.150);
static const float3 MILKY_WARM     = float3(0.182, 0.142, 0.122);
// star layers, one column each: dust, faint, medium, bright
static const float4 STAR_CELL      = float4(6.0, 19.0, 61.0, 197.0);     // logical px
static const float4 STAR_PROB      = float4(0.10, 0.28, 0.34, 0.34);     // share of cells with a star
static const float4 STAR_BAND      = float4(0.62, 0.35, 0.20, 0.08);     // extra share inside the Milky Way
static const float4 STAR_AMP_MIN   = float4(0.06, 0.18, 0.45, 0.75);
static const float4 STAR_AMP_MAX   = float4(0.52, 0.78, 0.92, 1.15);
static const float4 STAR_SIZE_MIN  = float4(0.36, 0.46, 0.66, 0.90);     // gaussian sigma, logical px
static const float4 STAR_SIZE_MAX  = float4(0.56, 0.80, 1.05, 1.55);
static const float4 STAR_TWINKLE   = float4(0.10, 0.30, 0.45, 0.40);     // deepest twinkle
// mountain ridges, far to near (heights in screen heights, y down)
static const float3 RIDGE_BASE     = float3(0.905, 0.955, 1.025);
static const float3 RIDGE_TALL     = float3(0.135, 0.125, 0.115);
static const float3 RIDGE_FREQ     = float3(1.55, 1.95, 1.35);
static const float3 RIDGE_SHIFT    = float3(3.7, 19.2, 8.45);
static const float3 RIDGE_INK[3]   = { float3(0.056, 0.073, 0.118), float3(0.034, 0.047, 0.080), float3(0.014, 0.020, 0.036) };
static const float3 RIDGE_HAZE[3]  = { float3(0.102, 0.120, 0.178), float3(0.070, 0.090, 0.138), float3(0.030, 0.042, 0.070) };
static const float3 MIST_COLOR     = float3(0.105, 0.128, 0.185);

// ---------------- hashing and noise ----------------
uint hashU(uint x) {
    x ^= x >> 16; x *= 0x7feb352du;
    x ^= x >> 15; x *= 0x846ca68bu;
    return x ^ (x >> 16);
}
uint mixU(uint h) {                             // cheaper than hashU; enough for noise and star cells
    h = (h ^ (h >> 15)) * 0x2c1b3c6du;
    h = (h ^ (h >> 13)) * 0x297a2d39u;
    return h ^ (h >> 16);
}
uint hash2(int2 p, uint seed) {
    return mixU(asuint(p.x) * 0x8da6b343u ^ asuint(p.y) * 0xd8163841u ^ seed * 0xcb1ab31fu);
}
float nextRand(inout uint h) {                  // next random number in [0, 1)
    h = hashU(h + 0x9e3779b9u);
    return float(h >> 8) * (1.0 / 16777216.0);
}
float rnd(int i, uint seed) {
    return float(hash2(int2(i, 0), seed) >> 8) * (1.0 / 16777216.0);
}
float vnoise1(float x, uint seed) {
    float i = floor(x), f = x - i;
    f = f * f * (3.0 - 2.0 * f);
    return lerp(rnd(int(i), seed), rnd(int(i) + 1, seed), f);
}
float gnoise1(float x, uint seed) {             // gradient noise, about [-0.5, 0.5]
    float i = floor(x), f = x - i;
    float a = (rnd(int(i), seed) * 2.0 - 1.0) * f;
    float b = (rnd(int(i) + 1, seed) * 2.0 - 1.0) * (f - 1.0);
    return lerp(a, b, f * f * f * (f * (f * 6.0 - 15.0) + 10.0));
}
float vnoise2(float2 p, uint seed) {
    float2 i = floor(p), f = p - i;
    f = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    uint2 c = asuint(int2(i)) * uint2(0x8da6b343u, 0xd8163841u);    // same values as hash2 at the corners
    uint x1 = c.x + 0x8da6b343u, y1 = c.y + 0xd8163841u, k = seed * 0xcb1ab31fu;
    float a = float(mixU(c.x ^ c.y ^ k) >> 8), b = float(mixU(x1 ^ c.y ^ k) >> 8);
    float d = float(mixU(c.x ^ y1 ^ k) >> 8), e = float(mixU(x1 ^ y1 ^ k) >> 8);
    return lerp(lerp(a, b, f.x), lerp(d, e, f.x), f.y) * (1.0 / 16777216.0);
}
float fbm(float2 p, int octaves, uint seed) {   // [0, 1], mean 0.5
    float sum = 0.0, amp = 0.5, total = 0.0;
    for (int o = 0; o < octaves; o++) {
        sum += amp * vnoise2(p, seed + uint(o));
        total += amp;
        amp *= 0.55;
        p = float2(1.6 * p.x + 1.2 * p.y, 1.6 * p.y - 1.2 * p.x) + 7.3; // rotate to hide the lattice
    }
    return sum / total;
}

// ---------------- Milky Way ----------------
// q is (along, across) the band in screen heights
float bandProfile(float2 q) {
    float w = BAND_WIDTH * (0.65 + 0.8 * vnoise1(q.x * 1.9, 11u));
    float v = q.y / w;
    return exp(-v * v);
}
float2 bandCoords(float2 px, float drift) {     // px in device px
    float2 d = (px - BAND_CENTER * Resolution) / Resolution.y;
    return float2(dot(d, BAND_AXIS) - drift * Scale / Resolution.y, dot(d, float2(-BAND_AXIS.y, BAND_AXIS.x)));
}
// lane returns how much dust sits in front, so faint stars can be hidden by it too
float3 milkyWay(float2 q, float still, out float lane) {   // still: position along the band without drift
    lane = 0.0;
    if (abs(q.y) > BAND_WIDTH * 3.2) return float3(0.0, 0.0, 0.0);
    float2 warp = float2(fbm(q * 5.0, 2, 21u), fbm(q * 5.0, 2, 41u)) - 0.5;
    float2 p = q + warp * 0.13;
    float across = q.y + warp.y * 0.11;
    float profile = bandProfile(float2(q.x, across));
    float clouds = smoothstep(0.28, 0.76, fbm(p * float2(4.5, 10.0), 4, 61u));    // star clouds
    float mottle = fbm(p * float2(19.0, 30.0), 2, 71u) - 0.5;                     // unresolved grain
    float inner = across / (BAND_WIDTH * 0.45);
    float bulge = (still + 0.12) / 0.48;                                          // stays put while the texture flows
    float core = exp(-inner * inner - bulge * bulge) * (0.55 + 0.45 * vnoise1(q.x * 3.1, 12u));

    if (abs(across) < BAND_WIDTH * 1.6) {       // no dust shows further out, so skip the work there
        // one great rift wandering along the mid-plane, broken up, plus small dark clouds
        float wander = (vnoise1(q.x * 3.4, 13u) - 0.5) * 0.09 + warp.x * 0.10;
        float rift = (across - wander) / (BAND_WIDTH * 0.17 * (0.5 + vnoise1(q.x * 5.0, 14u)));
        float torn = smoothstep(0.36, 0.62, fbm(p * float2(9.0, 20.0) + warp * 1.8, 3, 81u) + mottle * 0.42);
        float mid = across / (BAND_WIDTH * 0.75);
        float patches = smoothstep(0.55, 0.75, fbm(p * float2(8.0, 16.0) + 31.0, 3, 91u) + mottle * 0.35);
        lane = clamp(exp(-rift * rift) * torn + patches * exp(-mid * mid) * 0.8, 0.0, 1.0);
    }

    float3 tint = lerp(MILKY_COOL, MILKY_WARM, min(core * 1.35, 1.0));
    float density = profile * (0.30 + 0.85 * clouds) * (1.0 + 1.1 * mottle) + core * (0.30 + 0.65 * clouds);
    return tint * density * (1.0 - 0.78 * lane) * float3(1.0, 1.0 - 0.06 * lane, 1.0 - 0.14 * lane); // dust reddens
}

// ---------------- stars ----------------
float3 starColor(float t) {
    if (t < 0.22) return lerp(float3(0.66, 0.76, 1.00), float3(0.82, 0.88, 1.00), t / 0.22);
    if (t < 0.70) return lerp(float3(0.82, 0.88, 1.00), float3(1.00, 0.98, 0.96), (t - 0.22) / 0.48);
    if (t < 0.90) return lerp(float3(1.00, 0.98, 0.96), float3(1.00, 0.88, 0.68), (t - 0.70) / 0.20);
    return lerp(float3(1.00, 0.88, 0.68), float3(1.00, 0.72, 0.52), (t - 0.90) / 0.10);
}

// One jittered star per cell at most. A star never reaches further than half a cell,
// so the four cells nearest to the pixel are enough and nothing gets clipped.
float3 starLayer(float2 p, int layer, uint seed, float T) {
    float cell = STAR_CELL[layer], prob = STAR_PROB[layer], bandBoost = STAR_BAND[layer];
    float twinkle = STAR_TWINKLE[layer];
    float glow = layer == 3 ? 1.0 : 0.0;        // only the brightest layer has a halo
    float2 amp = float2(STAR_AMP_MIN[layer], STAR_AMP_MAX[layer]);
    float2 size = float2(STAR_SIZE_MIN[layer], STAR_SIZE_MAX[layer]);
    float2 c = p / cell;
    float2 base = floor(c);
    float2 toward = step(0.5, c - base) * 2.0 - 1.0;
    float3 sum = float3(0.0, 0.0, 0.0);
    for (int k = 0; k < 4; k++) {
        float2 id = base + toward * float2(float(k & 1), float(k >> 1));
        uint h = hash2(int2(id), seed);         // 8 bits each: exists, x, y, brightness
        float4 r = float4(float(h >> 24), float((h >> 16) & 255u), float((h >> 8) & 255u), float(h & 255u)) / 256.0;
        float exists = r.x;
        float2 pos = id + r.yz;
        float2 d = (c - pos) * cell * Scale;    // device px
        float bright = r.w * r.w * r.w;         // many faint, few bright
        float sigma = max(0.62, lerp(size.x, size.y, bright) * Scale);
        float halo = glow * (7.0 + 11.0 * bright) * Scale;
        float reach = max(3.2 * sigma, halo);
        float r2 = dot(d, d);
        if (r2 >= reach * reach) continue;
        // density is judged at the star, not at the pixel, so a star is never half there
        float band = bandProfile(bandCoords(pos * cell * Scale, 0.0)); // sky position: drift already in it
        float clump = cell < 30.0 ? 0.25 + 1.5 * vnoise2(pos * cell / 70.0, seed + 9u) : 1.0;
        if (exists >= (prob + bandBoost * band * min(MILKYWAY, 1.0)) * clump * STAR_DENSITY) continue;

        float light = max(exp(-r2 / (2.0 * sigma * sigma)) - 0.006, 0.0);
        if (glow > 0.0) {
            float g = max(1.0 - sqrt(max(r2, 0.0)) / max(halo, 1e-3), 0.0);
            light += g * g * g * 0.22 * (0.3 + 0.7 * bright);
        }
        float depth = nextRand(h);
        depth = twinkle * (0.06 + 0.94 * depth * depth * depth * depth);
        float rate = 0.7 + 3.3 * nextRand(h);
        float phase = nextRand(h) * 512.0;
        float n = 0.65 * vnoise1(T * rate + phase, seed + 5u) + 0.35 * vnoise1(T * rate * 2.73 + phase, seed + 6u);
        float flicker = 1.0 + depth * (n - 0.5) * 2.4;
        sum += starColor(nextRand(h)) * (light * lerp(amp.x, amp.y, bright) * flicker);
    }
    return sum;
}

float3 stars(float2 frag, float drift, float T, float lane) {
    float2 p = frag / Scale - BAND_AXIS * drift;  // logical px, fixed to the sky
    float3 s = starLayer(p, 0, 101u, T) + starLayer(p, 1, 211u, T);
    s *= 1.0 - 0.6 * lane;                        // only the far, faint stars sit behind the dust
    s += starLayer(p, 2, 307u, T) + starLayer(p, 3, 401u, T);
    return s;
}

// ---------------- shooting stars ----------------
float3 meteor(float2 frag, float T) {
    float slot = 0.5 * METEOR_INTERVAL;         // half the slots fire: irregular gaps, right average
    float k = floor(T / slot);
    uint h = hash2(int2(int(k), 0), 601u);
    if (nextRand(h) >= 0.5) return float3(0.0, 0.0, 0.0);
    float dur = min(lerp(0.55, 1.15, nextRand(h)), slot);
    float age = (T - k * slot - nextRand(h) * (slot - dur)) / dur;
    if (age <= 0.0 || age >= 1.0) return float3(0.0, 0.0, 0.0);

    float side = nextRand(h) < 0.5 ? -1.0 : 1.0;
    float angle = lerp(0.22, 1.05, nextRand(h));
    float2 dir = float2(side * cos(angle), sin(angle));
    float x = nextRand(h);
    x = side > 0.0 ? lerp(0.06, 0.68, x) : lerp(0.32, 0.94, x);
    float fromY = lerp(0.04, 0.40, nextRand(h));
    float2 from = float2(x, fromY) * Resolution;
    float travel = lerp(0.22, 0.48, nextRand(h)) * Resolution.y;
    float tailMax = lerp(0.09, 0.22, nextRand(h)) * Resolution.y;
    float bright = nextRand(h);
    bright = 0.45 + 0.55 * bright * bright;

    float2 head = from + dir * travel * age;
    float tail = max(min(tailMax, travel * age), 1.0);
    float2 d = frag - head;
    float back = clamp(-dot(d, dir), 0.0, tail);
    float taper = saturate(1.0 - back / tail);  // GPU rounding can go just below 0, and pow() of that is NaN (black)
    float off = length(d + dir * back);
    float sigma = max(0.6, (0.30 + 0.85 * taper) * Scale);
    float trail = exp(-off * off / (2.0 * sigma * sigma)) * pow(taper, 1.6);
    float r = length(d) / Scale;
    float tip = exp(-r * r / 4.5) + 0.20 * exp(-r / 5.0);
    float env = smoothstep(0.0, 0.14, age) * (1.0 - smoothstep(0.55, 1.0, age));
    float3 col = lerp(float3(0.55, 0.68, 1.0), float3(0.95, 0.97, 1.0), taper);
    return (col * trail * 0.85 + float3(0.92, 0.95, 1.0) * tip) * env * bright;
}

// ---------------- mountains and mist ----------------
// height of a ridge above its base, about [0, 1]; x in screen heights
float ridgeShape(float x, uint seed) {
    float sum = 0.0, amp = 0.55, freq = 1.0;
    for (int o = 0; o < 7; o++) {
        float n = gnoise1(x * freq, seed + uint(o));
        // the two largest octaves are folded into peaks, the rest roughen the slopes
        if (o < 2) { n = 1.0 - min(sqrt(n * n * 6.8 + 0.012), 1.0); sum += amp * n * n * 1.15; }
        else sum += amp * n * 1.1;
        amp *= 0.47;
        freq *= 2.17;
    }
    return sum;
}

// soft halo around anything the terminal drew: default background cells arrive with alpha 0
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

float3 sky(float2 frag, float mask) {
    float time = Time * SPEED;
    float T = time - TIME_WRAP * floor(time / TIME_WRAP);
    float y = frag.y / Resolution.y;
    float x = frag.x / Resolution.y;
    float drift = DRIFT * T;

    float3 top = lerp(SKY_TOP, Background.rgb, BG_TINT * Background.a);
    float3 col = lerp(top, SKY_MID, smoothstep(0.0, 0.62, y));
    float low = smoothstep(0.42, 0.90, y);
    col = lerp(col, SKY_HORIZON, low * low);

    float dim = 1.0 - TEXT_DIM * mask;
    float clearness = 1.0 - 0.75 * smoothstep(0.55, 0.90, y);  // haze swallows light near the horizon
    float lane;
    float3 milky = milkyWay(bandCoords(frag, drift), bandCoords(frag, 0.0).x, lane) * MILKYWAY * clearness * dim;
    col += milky;
    float3 light = stars(frag, drift, T, lane * min(MILKYWAY, 1.0)) * clearness * dim * dim + meteor(frag, T) * lerp(1.0, dim, 0.6);
    col += light * (1.0 - col);

    // three ink-wash ridges, far to near
    if (y > 0.60) {
        for (int i = 0; i < 3; i++) {
            float fi = float(i);
            float base = RIDGE_BASE[i], tall = RIDGE_TALL[i];
            float level = (y - (base - 0.045)) / 0.028;     // for the veil in front of this ridge
            float ridge = 2.0;                              // below the screen unless the pixel is low enough
            if (y > base - tall - 0.015) ridge = base - tall * ridgeShape(x * RIDGE_FREQ[i] + RIDGE_SHIFT[i], 700u + uint(i) * 20u);
            if (i == 2 && ridge < 2.0) {        // a ragged tree line on the nearest ridge
                float t = x * 247.0, t2 = x * 139.0 + 0.37;   // two spacings, so trees are uneven
                float a = rnd(int(floor(t)), 790u), b = rnd(int(floor(t2)), 792u);
                float tree = max(a * (1.0 - abs(frac(t) - 0.5) * 2.0), 1.6 * b * b * (1.0 - abs(frac(t2) - 0.5) * 2.0));
                ridge -= tree * 0.009 * smoothstep(0.38, 0.66, vnoise1(x * 6.0, 791u));
            }
            float below = (y - ridge) * Resolution.y;
            float cover = saturate(below + 0.5);
            // mist pools at the foot of each ridge and creeps sideways
            float wisp = 0.0;
            if (cover > 0.0 || abs(level) < 2.5) wisp = fbm(float2(x * 2.4 - T * (0.010 + 0.004 * fi) + fi * 9.0, y * 11.0), 3, 801u + uint(i) * 7u);
            if (cover > 0.0) {
                float depth = max(y - ridge, 0.0);
                float foot = smoothstep(0.0, 0.11, depth + (wisp - 0.5) * 0.07);
                float grain = fbm(float2(x * 38.0 + fi * 5.0, y * 70.0), 2, 851u) - 0.5;
                float3 wash = lerp(RIDGE_INK[i] * (1.0 + grain * 0.30), RIDGE_HAZE[i], foot * (i == 2 ? 0.45 : 0.85));
                wash += float3(0.030, 0.040, 0.062) * exp(-depth * Resolution.y / (1.6 * Scale)) * (1.0 - 0.35 * fi);
                col = lerp(col, wash, cover);
            }
            // thin veil drifting in front of this ridge
            float veil = exp(-level * level) * smoothstep(0.45, 0.80, wisp);
            col = lerp(col, MIST_COLOR, veil * (0.50 - 0.12 * fi));
        }
    }

    col *= BRIGHTNESS;

    // triangular dither, fixed per pixel so it never crawls
    uint h = hash2(int2(frag), 901u);
    float a = nextRand(h), b = nextRand(h);
    return col + (a + b - 1.0) / 255.0;
}

float4 main(float4 pos : SV_POSITION, float2 tex : TEXCOORD) : SV_TARGET {
    float4 term = shaderTexture.Sample(samplerState, tex);  // premultiplied alpha
    float3 luma = float3(0.299, 0.587, 0.114);
    // the sky is dark, so a light theme's dark text gets its lightness flipped (contrast within a cell stays)
    if (dot(THEME_BG, luma) > 0.5 && term.a > 0.0) {
        float3 c = term.rgb / max(term.a, 1e-4);
        term.rgb = saturate(c + 1.0 - 2.0 * dot(c, luma)) * term.a;
    }
    float3 col = sky(tex * Resolution, textMask(tex));
    return float4(term.rgb + col * (1.0 - term.a), 1.0);
}
