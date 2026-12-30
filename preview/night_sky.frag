#version 300 es
// Night sky. One pass, no textures, no feedback, no derivatives, integer hashes: meant to port to HLSL ps_5_0.
// Port notes: vecN->floatN, mix->lerp, fract->frac, uint(int)->asuint, const arrays->static const, main() takes SV_POSITION (already y-down,
// so drop the flip), replace the u* uniforms with 1.0 and build the text mask from the terminal texture alpha.
precision highp float;
precision highp int;

// Cost per pixel (design estimate, not measured): 16 star cells with one hash each; in the Milky Way up to
// 16 2-D value noise calls (10 outside the dust mid-plane, 0 away from the band); in the mountain strip up to
// 15 more plus 21 1-D gradient noise calls.

// ---------------- tunables (the u* uniforms scale these) ----------------
const float BRIGHTNESS      = 1.0;
const float STAR_DENSITY    = 1.0;
const float MILKYWAY        = 1.0;
const float METEOR_INTERVAL = 12.0;             // mean seconds between shooting stars
const float TEXT_DIM        = 0.45;             // how much the sky behind text is dimmed
const float DRIFT           = 0.9;              // logical px per second, along the Milky Way
const float TIME_WRAP       = 131072.0;         // seconds; keeps float time finer than 1/60 s
const vec2  BAND_CENTER     = vec2(0.60, 0.40); // fraction of Resolution
const vec2  BAND_AXIS       = vec2(0.866, -0.5);// y is down, so the band rises to the right
const float BAND_WIDTH      = 0.17;             // in screen heights
const vec3  SKY_TOP         = vec3(0.012, 0.018, 0.040);
const vec3  SKY_MID         = vec3(0.026, 0.040, 0.082);
const vec3  SKY_HORIZON     = vec3(0.112, 0.124, 0.186);
const float BG_TINT         = 0.15;             // share of the terminal background colour at the zenith
const vec3  MILKY_COOL      = vec3(0.070, 0.092, 0.150);
const vec3  MILKY_WARM      = vec3(0.182, 0.142, 0.122);
// star layers, one column each: dust, faint, medium, bright
const vec4  STAR_CELL       = vec4(6.0, 19.0, 61.0, 197.0);     // logical px
const vec4  STAR_PROB       = vec4(0.10, 0.28, 0.34, 0.34);     // share of cells with a star
const vec4  STAR_BAND       = vec4(0.62, 0.35, 0.20, 0.08);     // extra share inside the Milky Way
const vec4  STAR_AMP_MIN    = vec4(0.06, 0.18, 0.45, 0.75);
const vec4  STAR_AMP_MAX    = vec4(0.52, 0.78, 0.92, 1.15);
const vec4  STAR_SIZE_MIN   = vec4(0.36, 0.46, 0.66, 0.90);     // gaussian sigma, logical px
const vec4  STAR_SIZE_MAX   = vec4(0.56, 0.80, 1.05, 1.55);
const vec4  STAR_TWINKLE    = vec4(0.10, 0.30, 0.45, 0.40);     // deepest twinkle
// mountain ridges, far to near (heights in screen heights, y down)
const vec3  RIDGE_BASE      = vec3(0.905, 0.955, 1.025);
const vec3  RIDGE_TALL      = vec3(0.135, 0.125, 0.115);
const vec3  RIDGE_FREQ      = vec3(1.55, 1.95, 1.35);
const vec3  RIDGE_SHIFT     = vec3(3.7, 19.2, 8.45);
const vec3  RIDGE_INK[3]    = vec3[3](vec3(0.056, 0.073, 0.118), vec3(0.034, 0.047, 0.080), vec3(0.014, 0.020, 0.036));
const vec3  RIDGE_HAZE[3]   = vec3[3](vec3(0.102, 0.120, 0.178), vec3(0.070, 0.090, 0.138), vec3(0.030, 0.042, 0.070));
const vec3  MIST_COLOR      = vec3(0.105, 0.128, 0.185);

// ---------------- inputs ----------------
uniform float Time;
uniform float Scale;
uniform vec2  Resolution;
uniform vec4  Background;
// preview controls
uniform float uBrightness;
uniform float uStars;
uniform float uMilky;
uniform float uMeteor;
uniform float uTextDim;
uniform vec4  uTextRect;                        // x, y, w, h in device px from the top left; w = 0: none

out vec4 outColor;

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
uint hash2(ivec2 p, uint seed) {
    return mixU(uint(p.x) * 0x8da6b343u ^ uint(p.y) * 0xd8163841u ^ seed * 0xcb1ab31fu);
}
float next(inout uint h) {                      // next random number in [0, 1)
    h = hashU(h + 0x9e3779b9u);
    return float(h >> 8) * (1.0 / 16777216.0);
}
float rnd(int i, uint seed) {
    return float(hash2(ivec2(i, 0), seed) >> 8) * (1.0 / 16777216.0);
}
float vnoise1(float x, uint seed) {
    float i = floor(x), f = x - i;
    f = f * f * (3.0 - 2.0 * f);
    return mix(rnd(int(i), seed), rnd(int(i) + 1, seed), f);
}
float gnoise1(float x, uint seed) {             // gradient noise, about [-0.5, 0.5]
    float i = floor(x), f = x - i;
    float a = (rnd(int(i), seed) * 2.0 - 1.0) * f;
    float b = (rnd(int(i) + 1, seed) * 2.0 - 1.0) * (f - 1.0);
    return mix(a, b, f * f * f * (f * (f * 6.0 - 15.0) + 10.0));
}
float vnoise2(vec2 p, uint seed) {
    vec2 i = floor(p), f = p - i;
    f = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    uvec2 c = uvec2(ivec2(i)) * uvec2(0x8da6b343u, 0xd8163841u);    // same values as hash2 at the corners
    uint x1 = c.x + 0x8da6b343u, y1 = c.y + 0xd8163841u, k = seed * 0xcb1ab31fu;
    float a = float(mixU(c.x ^ c.y ^ k) >> 8), b = float(mixU(x1 ^ c.y ^ k) >> 8);
    float d = float(mixU(c.x ^ y1 ^ k) >> 8), e = float(mixU(x1 ^ y1 ^ k) >> 8);
    return mix(mix(a, b, f.x), mix(d, e, f.x), f.y) * (1.0 / 16777216.0);
}
float fbm(vec2 p, int octaves, uint seed) {     // [0, 1], mean 0.5
    float sum = 0.0, amp = 0.5, total = 0.0;
    for (int o = 0; o < octaves; o++) {
        sum += amp * vnoise2(p, seed + uint(o));
        total += amp;
        amp *= 0.55;
        p = vec2(1.6 * p.x + 1.2 * p.y, 1.6 * p.y - 1.2 * p.x) + 7.3; // rotate to hide the lattice
    }
    return sum / total;
}

// ---------------- Milky Way ----------------
// q is (along, across) the band in screen heights
float bandProfile(vec2 q) {
    float w = BAND_WIDTH * (0.65 + 0.8 * vnoise1(q.x * 1.9, 11u));
    float v = q.y / w;
    return exp(-v * v);
}
vec2 bandCoords(vec2 px, float drift) {         // px in device px
    vec2 d = (px - BAND_CENTER * Resolution) / Resolution.y;
    return vec2(dot(d, BAND_AXIS) - drift * Scale / Resolution.y, dot(d, vec2(-BAND_AXIS.y, BAND_AXIS.x)));
}
// lane returns how much dust sits in front, so faint stars can be hidden by it too
vec3 milkyWay(vec2 q, float still, out float lane) {   // still: position along the band without drift
    lane = 0.0;
    if (abs(q.y) > BAND_WIDTH * 3.2) return vec3(0.0);
    vec2 warp = vec2(fbm(q * 5.0, 2, 21u), fbm(q * 5.0, 2, 41u)) - 0.5;
    vec2 p = q + warp * 0.13;
    float across = q.y + warp.y * 0.11;
    float profile = bandProfile(vec2(q.x, across));
    float clouds = smoothstep(0.28, 0.76, fbm(p * vec2(4.5, 10.0), 4, 61u));    // star clouds
    float mottle = fbm(p * vec2(19.0, 30.0), 2, 71u) - 0.5;                     // unresolved grain
    float inner = across / (BAND_WIDTH * 0.45);
    float bulge = (still + 0.12) / 0.48;                                        // stays put while the texture flows
    float core = exp(-inner * inner - bulge * bulge) * (0.55 + 0.45 * vnoise1(q.x * 3.1, 12u));

    if (abs(across) < BAND_WIDTH * 1.6) {       // no dust shows further out, so skip the work there
        // one great rift wandering along the mid-plane, broken up, plus small dark clouds
        float wander = (vnoise1(q.x * 3.4, 13u) - 0.5) * 0.09 + warp.x * 0.10;
        float rift = (across - wander) / (BAND_WIDTH * 0.17 * (0.5 + vnoise1(q.x * 5.0, 14u)));
        float torn = smoothstep(0.36, 0.62, fbm(p * vec2(9.0, 20.0) + warp * 1.8, 3, 81u) + mottle * 0.42);
        float mid = across / (BAND_WIDTH * 0.75);
        float patches = smoothstep(0.55, 0.75, fbm(p * vec2(8.0, 16.0) + 31.0, 3, 91u) + mottle * 0.35);
        lane = clamp(exp(-rift * rift) * torn + patches * exp(-mid * mid) * 0.8, 0.0, 1.0);
    }

    vec3 tint = mix(MILKY_COOL, MILKY_WARM, min(core * 1.35, 1.0));
    float density = profile * (0.30 + 0.85 * clouds) * (1.0 + 1.1 * mottle) + core * (0.30 + 0.65 * clouds);
    return tint * density * (1.0 - 0.78 * lane) * vec3(1.0, 1.0 - 0.06 * lane, 1.0 - 0.14 * lane); // dust reddens
}

// ---------------- stars ----------------
vec3 starColor(float t) {
    if (t < 0.22) return mix(vec3(0.66, 0.76, 1.00), vec3(0.82, 0.88, 1.00), t / 0.22);
    if (t < 0.70) return mix(vec3(0.82, 0.88, 1.00), vec3(1.00, 0.98, 0.96), (t - 0.22) / 0.48);
    if (t < 0.90) return mix(vec3(1.00, 0.98, 0.96), vec3(1.00, 0.88, 0.68), (t - 0.70) / 0.20);
    return mix(vec3(1.00, 0.88, 0.68), vec3(1.00, 0.72, 0.52), (t - 0.90) / 0.10);
}

// One jittered star per cell at most. A star never reaches further than half a cell,
// so the four cells nearest to the pixel are enough and nothing gets clipped.
vec3 starLayer(vec2 p, int layer, uint seed, float T) {
    float cell = STAR_CELL[layer], prob = STAR_PROB[layer], bandBoost = STAR_BAND[layer];
    float twinkle = STAR_TWINKLE[layer];
    float glow = layer == 3 ? 1.0 : 0.0;        // only the brightest layer has a halo
    vec2 amp = vec2(STAR_AMP_MIN[layer], STAR_AMP_MAX[layer]);
    vec2 size = vec2(STAR_SIZE_MIN[layer], STAR_SIZE_MAX[layer]);
    vec2 c = p / cell;
    vec2 base = floor(c);
    vec2 toward = step(vec2(0.5), c - base) * 2.0 - 1.0;
    vec3 sum = vec3(0.0);
    for (int k = 0; k < 4; k++) {
        vec2 id = base + toward * vec2(float(k & 1), float(k >> 1));
        uint h = hash2(ivec2(id), seed);        // 8 bits each: exists, x, y, brightness
        vec4 r = vec4(float(h >> 24), float((h >> 16) & 255u), float((h >> 8) & 255u), float(h & 255u)) / 256.0;
        float exists = r.x;
        vec2 pos = id + r.yz;
        vec2 d = (c - pos) * cell * Scale;      // device px
        float bright = r.w * r.w * r.w;         // many faint, few bright
        float sigma = max(0.62, mix(size.x, size.y, bright) * Scale);
        float halo = glow * (7.0 + 11.0 * bright) * Scale;
        float reach = max(3.2 * sigma, halo);
        float r2 = dot(d, d);
        if (r2 >= reach * reach) continue;
        // density is judged at the star, not at the pixel, so a star is never half there
        float band = bandProfile(bandCoords(pos * cell * Scale, 0.0)); // sky position: drift already in it
        float clump = cell < 30.0 ? 0.25 + 1.5 * vnoise2(pos * cell / 70.0, seed + 9u) : 1.0;
        if (exists >= (prob + bandBoost * band * min(MILKYWAY * uMilky, 1.0)) * clump * STAR_DENSITY * uStars) continue;

        float light = max(exp(-r2 / (2.0 * sigma * sigma)) - 0.006, 0.0);
        if (glow > 0.0) {
            float g = max(1.0 - sqrt(r2) / halo, 0.0);
            light += g * g * g * 0.22 * (0.3 + 0.7 * bright);
        }
        float depth = next(h);
        depth = twinkle * (0.06 + 0.94 * depth * depth * depth * depth);
        float rate = 0.7 + 3.3 * next(h);
        float phase = next(h) * 512.0;
        float n = 0.65 * vnoise1(T * rate + phase, seed + 5u) + 0.35 * vnoise1(T * rate * 2.73 + phase, seed + 6u);
        float flicker = 1.0 + depth * (n - 0.5) * 2.4;
        sum += starColor(next(h)) * (light * mix(amp.x, amp.y, bright) * flicker);
    }
    return sum;
}

vec3 stars(vec2 frag, float drift, float T, float lane) {
    vec2 p = frag / Scale - BAND_AXIS * drift;  // logical px, fixed to the sky
    vec3 s = starLayer(p, 0, 101u, T) + starLayer(p, 1, 211u, T);
    s *= 1.0 - 0.6 * lane;                      // only the far, faint stars sit behind the dust
    s += starLayer(p, 2, 307u, T) + starLayer(p, 3, 401u, T);
    return s;
}

// ---------------- shooting stars ----------------
vec3 meteor(vec2 frag, float T) {
    float rate = uMeteor;
    if (rate <= 0.0) return vec3(0.0);
    float slot = 0.5 * METEOR_INTERVAL / rate;  // half the slots fire: irregular gaps, right average
    float k = floor(T / slot);
    uint h = hash2(ivec2(int(k), 0), 601u);
    if (next(h) >= 0.5) return vec3(0.0);
    float dur = min(mix(0.55, 1.15, next(h)), slot);
    float age = (T - k * slot - next(h) * (slot - dur)) / dur;
    if (age <= 0.0 || age >= 1.0) return vec3(0.0);

    float side = next(h) < 0.5 ? -1.0 : 1.0;
    float angle = mix(0.22, 1.05, next(h));
    vec2 dir = vec2(side * cos(angle), sin(angle));
    float x = next(h);
    x = side > 0.0 ? mix(0.06, 0.68, x) : mix(0.32, 0.94, x);
    vec2 from = vec2(x, mix(0.04, 0.40, next(h))) * Resolution;
    float travel = mix(0.22, 0.48, next(h)) * Resolution.y;
    float tailMax = mix(0.09, 0.22, next(h)) * Resolution.y;
    float bright = next(h);
    bright = 0.45 + 0.55 * bright * bright;

    vec2 head = from + dir * travel * age;
    float tail = max(min(tailMax, travel * age), 1.0);
    vec2 d = frag - head;
    float back = clamp(-dot(d, dir), 0.0, tail);
    float taper = clamp(1.0 - back / tail, 0.0, 1.0);   // GPU rounding can go just below 0, and pow() of that is NaN (black)
    float off = length(d + dir * back);
    float sigma = max(0.6, (0.30 + 0.85 * taper) * Scale);
    float line = exp(-off * off / (2.0 * sigma * sigma)) * pow(taper, 1.6);
    float r = length(d) / Scale;
    float tip = exp(-r * r / 4.5) + 0.20 * exp(-r / 5.0);
    float env = smoothstep(0.0, 0.14, age) * (1.0 - smoothstep(0.55, 1.0, age));
    vec3 col = mix(vec3(0.55, 0.68, 1.0), vec3(0.95, 0.97, 1.0), taper);
    return (col * line * 0.85 + vec3(0.92, 0.95, 1.0) * tip) * env * bright;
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
    float y = frag.y / Resolution.y;
    float x = frag.x / Resolution.y;
    float drift = DRIFT * T;

    vec3 top = mix(SKY_TOP, Background.rgb, BG_TINT);
    vec3 col = mix(top, SKY_MID, smoothstep(0.0, 0.62, y));
    float low = smoothstep(0.42, 0.90, y);
    col = mix(col, SKY_HORIZON, low * low);

    float dim = 1.0 - TEXT_DIM * uTextDim * textMask(frag);
    float clear_ = 1.0 - 0.75 * smoothstep(0.55, 0.90, y);  // haze swallows light near the horizon
    float lane;
    vec3 milky = milkyWay(bandCoords(frag, drift), bandCoords(frag, 0.0).x, lane) * (MILKYWAY * uMilky) * clear_ * dim;
    col += milky;
    vec3 light = stars(frag, drift, T, lane * min(MILKYWAY * uMilky, 1.0)) * clear_ * dim * dim + meteor(frag, T) * mix(1.0, dim, 0.6);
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
                float tree = max(a * (1.0 - abs(fract(t) - 0.5) * 2.0), 1.6 * b * b * (1.0 - abs(fract(t2) - 0.5) * 2.0));
                ridge -= tree * 0.009 * smoothstep(0.38, 0.66, vnoise1(x * 6.0, 791u));
            }
            float below = (y - ridge) * Resolution.y;
            float cover = clamp(below + 0.5, 0.0, 1.0);
            // mist pools at the foot of each ridge and creeps sideways
            float wisp = 0.0;
            if (cover > 0.0 || abs(level) < 2.5) wisp = fbm(vec2(x * 2.4 - T * (0.010 + 0.004 * fi) + fi * 9.0, y * 11.0), 3, 801u + uint(i) * 7u);
            if (cover > 0.0) {
                float depth = max(y - ridge, 0.0);
                float foot = smoothstep(0.0, 0.11, depth + (wisp - 0.5) * 0.07);
                float grain = fbm(vec2(x * 38.0 + fi * 5.0, y * 70.0), 2, 851u) - 0.5;
                vec3 wash = mix(RIDGE_INK[i] * (1.0 + grain * 0.30), RIDGE_HAZE[i], foot * (i == 2 ? 0.45 : 0.85));
                wash += vec3(0.030, 0.040, 0.062) * exp(-depth * Resolution.y / (1.6 * Scale)) * (1.0 - 0.35 * fi);
                col = mix(col, wash, cover);
            }
            // thin veil drifting in front of this ridge
            float veil = exp(-level * level) * smoothstep(0.45, 0.80, wisp);
            col = mix(col, MIST_COLOR, veil * (0.50 - 0.12 * fi));
        }
    }

    col *= BRIGHTNESS * uBrightness;

    // triangular dither, fixed per pixel so it never crawls
    uint h = hash2(ivec2(frag), 901u);
    float a = next(h), b = next(h);
    col += (a + b - 1.0) / 255.0;
    outColor = vec4(col, 1.0);
}
