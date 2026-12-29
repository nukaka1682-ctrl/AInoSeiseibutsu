// 架線・電線: 細い線を、いつもカメラの方を向く帯にして描く。1 画素より細い所は、細さのぶん薄くする（遠くの線がちらつかない）
// 太さで色を分ける: 鉄道の門の形の柱（38・16・70・95 mm）は、さびた茶色。トラムの腕は青みの灰色。線は黒
// 100 を足した太さは、黒いまとめ線（電柱の間の太い線）
// タイルの w = [太さ（半径 mm）, x, y, z（cm）, x, y, z, …]
import * as T from 'three';
import { mk } from './mats.js';
const V = /* glsl */`in vec3 position, aD; in vec2 aS; uniform vec3 uCam; uniform float uH; out vec3 vW; out vec2 vA; out float vR;
void main() { vec3 v = position - uCam; float d = length(v), px = 2. * d / (projectionMatrix[1][1] * uH), R = abs(aS.y), h = max(R, px * .62); vec3 s = cross(aD, v / max(d, .01)); float l = length(s); s = l > 1e-3 ? s / l : vec3(0.); vW = position + s * aS.x * h; vA = vec2(min(1., R / h) * smoothstep(260., 170., d), aS.x); vR = aS.y; gl_Position = projectionMatrix * viewMatrix * vec4(vW, 1.); }`;
const F = /* glsl */`in vec3 vW; in vec2 vA; in float vR; void main() { if (vA.x < .02) discard; vec3 v = normalize(uCam - vW), n = normalize(v * sqrt(max(0., 1. - vA.y * vA.y)) + vec3(0., 1., 0.) * abs(vA.y) * .6), c = vR < 0. ? vec3(.021, .021, .022) : vR > .035 || abs(vR - .016) < .001 ? vec3(.105, .068, .045) : vR > .012 ? vec3(.14, .15, .165) : vec3(.030, .029, .028); float s = shadowAt(vW, vec3(0., 1., 0.)); oC = vec4(done(c * (uSunCol * max(dot(n, uSunDir), 0.) * s + ambient(n, .85)), vW).rgb, vA.x); }`;
const v2 = new T.Vector2();
export class Wires {
  constructor(city, scene) {
    this.scene = scene; this.t = new Map(); this.mat = mk(V, F, { uH: { value: 720 } }, { transparent: true, depthWrite: false });
    city.onTile.push((t, on) => { const m = this.t.get(t); if (m) { this.scene.remove(m); m.geometry.dispose(); this.t.delete(t); } if (on) this.add(t); });
  }
  add(t) {
    const W = t.g?.pr?.w, o = t.g?.o; if (!W || !W.length) return; const P = [], D = [], S = [], I = []; let n = 0; const p = (q, i) => [o[0] + q[i] / 100, q[i + 2] / 100, -(o[1] + q[i + 1] / 100)];
    for (const q of W) for (let i = 1; i + 5 < q.length; i += 3) { const a = p(q, i), b = p(q, i + 3), d = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], l = Math.hypot(...d) || 1; for (const e of [a, b]) for (const s of [-1, 1]) { P.push(...e); D.push(d[0] / l, d[1] / l, d[2] / l); S.push(s, (q[0] >= 100 ? 100 - q[0] : q[0]) / 1000); } I.push(n, n + 1, n + 2, n + 1, n + 3, n + 2); n += 4; }
    const g = new T.BufferGeometry(), f = (k, a, m) => g.setAttribute(k, new T.BufferAttribute(new Float32Array(a), m)); f('position', P, 3); f('aD', D, 3); f('aS', S, 2); g.setIndex(I); g.computeBoundingSphere(); g.boundingSphere.radius += 2; const m = new T.Mesh(g, this.mat); m.renderOrder = 6; m.onBeforeRender = r => { this.mat.uniforms.uH.value = r.getDrawingBufferSize(v2).y; }; this.scene.add(m); this.t.set(t, m);
  }
}
