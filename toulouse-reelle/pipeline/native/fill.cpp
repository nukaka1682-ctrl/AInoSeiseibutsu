// 穴埋め: 似た模様の場所を探して写し取る（PatchMatch + 段階的に細かく）
// g++ -O3 -march=native -shared -fPIC fill.cpp -o fill.so
#include <vector>
#include <cstdint>
#include <cmath>
#include <algorithm>
#include <cstring>
struct Rng { uint32_t s; uint32_t n() { s ^= s << 13; s ^= s >> 17; s ^= s << 5; return s; } int r(int k) { return k > 0 ? int(n() % uint32_t(k)) : 0; } };
struct Lv { int w, h; std::vector<float> I, G; std::vector<uint8_t> H, S; };   // 絵、穴、写し元にしてよい所
static const int P = 3;                                                     // 7x7
static float GW = 1.f;                                                       // 大きな濃淡（見本）が似た所を選ぶ強さ
static float dist(const Lv& L, int x, int y, int u, int v, float best) {
    float d = 0; int n = 0;
    for (int j = -P; j <= P; j++) { int yy = y + j, vv = v + j; if (yy < 0 || yy >= L.h) continue;
        for (int i = -P; i <= P; i++) { int xx = x + i; if (xx < 0 || xx >= L.w) continue; const float* a = &L.I[3 * (yy * L.w + xx)]; const float* b = &L.I[3 * (vv * L.w + u + i)]; float e = 0; for (int c = 0; c < 3; c++) { float t = a[c] - b[c]; e += t * t; } d += L.H[yy * L.w + xx] ? e : 2.5f * e; n++; }
        if (d > best * 49 * 2.6f) return 1e9f; }
    const float* g = &L.G[3 * (y * L.w + x)]; const float* q = &L.G[3 * (v * L.w + u)]; float e = 0; for (int c = 0; c < 3; c++) { float t = g[c] - q[c]; e += t * t; }
    return d / std::max(n, 1) + GW * e;
}
extern "C" void fill(int w, int h, const float* img, const float* guide, float gw, const uint8_t* hole, const uint8_t* src, int levels, int iters, int32_t* nnf, float* out, uint32_t seed) {
    std::vector<Lv> Y(levels); Y[0].w = w; Y[0].h = h; Y[0].I.assign(img, img + 3 * w * h); Y[0].G.assign(guide, guide + 3 * w * h); GW = gw; Y[0].H.assign(hole, hole + w * h); Y[0].S.assign(src, src + w * h);
    for (int l = 1; l < levels; l++) { Lv &a = Y[l - 1], &b = Y[l]; b.w = a.w / 2; b.h = a.h / 2; b.I.assign(3 * b.w * b.h, 0); b.G.assign(3 * b.w * b.h, 0); b.H.assign(b.w * b.h, 0); b.S.assign(b.w * b.h, 0);
        for (int y = 0; y < b.h; y++) for (int x = 0; x < b.w; x++) { float s[3] = {0, 0, 0}, n = 0; int hh = 0, ss = 0; for (int j = 0; j < 2; j++) for (int i = 0; i < 2; i++) { int k = (2 * y + j) * a.w + 2 * x + i; hh += a.H[k]; ss += a.S[k]; if (!a.H[k]) { for (int c = 0; c < 3; c++) s[c] += a.I[3 * k + c]; n++; } } int k = y * b.w + x; for (int c = 0; c < 3; c++) b.G[3 * k + c] = a.G[3 * ((2 * y) * a.w + 2 * x) + c]; b.H[k] = hh >= 2; b.S[k] = ss == 4; for (int c = 0; c < 3; c++) b.I[3 * k + c] = n > 0 ? s[c] / n : 0; } }
    Rng R{seed | 1}; std::vector<int32_t> N, Np; int pw = 0, ph = 0;
    for (int l = levels - 1; l >= 0; l--) { Lv& L = Y[l]; int W = L.w, Hh = L.h; std::vector<int32_t> hp; for (int y = 0; y < Hh; y++) for (int x = 0; x < W; x++) if (L.H[y * W + x]) hp.push_back(y * W + x);
        // 写し元の中心になれる所（7x7 が全部そろっている）
        std::vector<int> in((W + 1) * (Hh + 1), 0); for (int y = 0; y < Hh; y++) for (int x = 0; x < W; x++) in[(y + 1) * (W + 1) + x + 1] = in[y * (W + 1) + x + 1] + in[(y + 1) * (W + 1) + x] - in[y * (W + 1) + x] + (L.S[y * W + x] && !L.H[y * W + x]);
        std::vector<uint8_t> ok(W * Hh, 0); std::vector<int32_t> so; for (int y = P; y < Hh - P; y++) for (int x = P; x < W - P; x++) { int a = in[(y + P + 1) * (W + 1) + x + P + 1] - in[(y - P) * (W + 1) + x + P + 1] - in[(y + P + 1) * (W + 1) + x - P] + in[(y - P) * (W + 1) + x - P]; if (a == 49) { ok[y * W + x] = 1; so.push_back(y * W + x); } }
        N.assign(W * Hh, -1); if (so.empty()) { if (l == 0) { std::memcpy(out, L.I.data(), sizeof(float) * 3 * W * Hh); for (int k = 0; k < W * Hh; k++) nnf[k] = -1; } pw = 0; continue; }
        // 近い写し元を優先して選ぶための乱数
        auto rnd = [&](int x, int y) { for (int t = 0; t < 40; t++) { int r = 6 + t * t; int u = x + R.r(2 * r + 1) - r, v = y + R.r(2 * r + 1) - r; if (u >= 0 && u < W && v >= 0 && v < Hh && ok[v * W + u]) return v * W + u; } return so[R.r(so.size())]; };
        std::vector<float> D(W * Hh, 1e9f);
        for (int k : hp) { int x = k % W, y = k / W, c = -1; if (pw) { int px = std::min(x / 2, pw - 1), py = std::min(y / 2, ph - 1); int q = Np[py * pw + px]; if (q >= 0) { int u = (q % pw) * 2 + (x & 1), v = (q / pw) * 2 + (y & 1); if (u < W && v < Hh && ok[v * W + u]) c = v * W + u; } } N[k] = c >= 0 ? c : rnd(x, y); }
        auto vote = [&]() { std::vector<float> A(hp.size() * 3);
            #pragma omp parallel for schedule(static)
            for (size_t z = 0; z < hp.size(); z++) { int k = hp[z], x = k % W, y = k / W; float s[3] = {0, 0, 0}, ws = 0; for (int j = -P; j <= P; j++) for (int i = -P; i <= P; i++) { int xx = x + i, yy = y + j; if (xx < 0 || yy < 0 || xx >= W || yy >= Hh) continue; int m = yy * W + xx, q = N[m]; if (q < 0) continue; int sk = q - j * W - i; float wg = std::exp(-D[m] * 60.f) + 1e-6f; wg *= std::exp(-(i * i + j * j) / 5.f); for (int c = 0; c < 3; c++) s[c] += wg * L.I[3 * sk + c]; ws += wg; } if (ws > 0) for (int c = 0; c < 3; c++) A[3 * z + c] = s[c] / ws; else for (int c = 0; c < 3; c++) A[3 * z + c] = L.I[3 * hp[z] + c]; }
            for (size_t z = 0; z < hp.size(); z++) for (int c = 0; c < 3; c++) L.I[3 * hp[z] + c] = A[3 * z + c]; };
        if (l == levels - 1) { // 一番粗い段: まわりの色をにじませて始める
            std::vector<uint8_t> F(W * Hh); for (int k = 0; k < W * Hh; k++) F[k] = !L.H[k]; for (int it = 0; it < 4000; it++) { std::vector<int> nw; std::vector<float> col; for (int k : hp) if (!F[k]) { int x = k % W, y = k / W, n = 0; float s[3] = {0, 0, 0}; for (int j = -1; j <= 1; j++) for (int i = -1; i <= 1; i++) { int xx = x + i, yy = y + j; if (xx < 0 || yy < 0 || xx >= W || yy >= Hh || !F[yy * W + xx]) continue; for (int c = 0; c < 3; c++) s[c] += L.I[3 * (yy * W + xx) + c]; n++; } if (n) { nw.push_back(k); for (int c = 0; c < 3; c++) col.push_back(s[c] / n); } } if (nw.empty()) break; for (size_t z = 0; z < nw.size(); z++) { F[nw[z]] = 1; for (int c = 0; c < 3; c++) L.I[3 * nw[z] + c] = col[3 * z + c]; } }
        } else { for (int k : hp) D[k] = 0; vote(); }
        for (int it = 0; it < iters; it++) {
            for (int k : hp) D[k] = dist(L, k % W, k / W, N[k] % W, N[k] / W, 1e9f);
            int f = (it & 1) ? -1 : 1; size_t n = hp.size();
            for (size_t zz = 0; zz < n; zz++) { int k = hp[f > 0 ? zz : n - 1 - zz], x = k % W, y = k / W; float& b = D[k]; int& c = N[k]; auto tr = [&](int u, int v) { if (u < P || v < P || u >= W - P || v >= Hh - P || !ok[v * W + u] || v * W + u == c) return; float d = dist(L, x, y, u, v, b); if (d < b) { b = d; c = v * W + u; } };
                if (x - f >= 0 && x - f < W && N[k - f] >= 0) tr(N[k - f] % W + f, N[k - f] / W); if (y - f >= 0 && y - f < Hh && N[k - f * W] >= 0) tr(N[k - f * W] % W, N[k - f * W] / W + f);
                for (int r = std::min(std::max(W, Hh), 400 >> l); r >= 1; r /= 2) tr(c % W + R.r(2 * r + 1) - r, c / W + R.r(2 * r + 1) - r); if (it < 2) { int q = rnd(x, y); tr(q % W, q / W); } }
            vote(); }
        Np = N; pw = W; ph = Hh; if (l == 0) { std::memcpy(out, L.I.data(), sizeof(float) * 3 * W * Hh); std::memcpy(nnf, N.data(), sizeof(int32_t) * W * Hh); } }
}
