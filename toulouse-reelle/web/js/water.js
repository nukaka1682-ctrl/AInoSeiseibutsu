// 水面: 川と運河。近くの水面の高さで鏡に映した景色を描き、さざ波でゆらす
import * as T from 'three';
import { U, mk } from './mats.js';
const f = v => ({ value: v }), un = { uRefl: f(null), uReflM: f(new T.Matrix4()), uReflY: f(0), uReflOn: f(0) };
export const SKYF = /* glsl */`uniform sampler2D uLut, uNs; vec3 skyc(vec3 d) { float y = max(d.y, 0.); vec2 a = normalize(d.xz + 1e-5), b = normalize(uSunDir.xz + 1e-5); float az = acos(clamp(dot(a, b), -1., 1.)) / 3.14159265; return texture(uLut, vec2(az * 63. / 64. + .5 / 64., sqrt(y) * 31. / 32. + .5 / 32.)).rgb; }`;
// 遠くの水面（鏡に映した景色なし）。近くの水面と同じ色になるように、同じ式を使う
export const WATF = SKYF + /* glsl */`
vec2 rip(vec2 p, float k, vec2 v) { vec2 q = p * k + v * uTime; float e = 1. / 256.; float a = texture(uNs, q).r; return vec2(texture(uNs, q + vec2(e * 2., 0.)).r - a, texture(uNs, q + vec2(0., e * 2.)).r - a); }
vec3 farWater(vec3 W, vec3 V) { vec2 p = W.xz; float gust = .45 + .9 * texture(uNs, p * .0031 + uTime * .0007).g; vec2 s = rip(p, .021, vec2(.0035, .0021)) * .55 * gust * 1.15; vec3 n = normalize(vec3(-s.x, 1., -s.y)); float c = max(dot(n, -V), .015), F = .02 + .98 * pow(1. - c, 5.); vec3 r = reflect(V, n); r.y = abs(r.y) + .004; vec3 h = normalize(uSunDir - V); float q = max(dot(n, h), 0.); return mix(vec3(.047, .053, .030) * (uSunCol * max(uSunDir.y, 0.) + uSkyUp) * (.9 + .3 * gust), skyc(normalize(r)), F) + uSunCol * (pow(q, 900.) * 14. + pow(q, 160.) * .7) * F * 6.; }
`;
export const matWater = mk(/* glsl */`in vec4 position; out vec3 vW; void main() { vec4 w = modelMatrix * vec4(position.xyz, 1.); vW = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }`, WATF + /* glsl */`in vec3 vW; uniform sampler2D uRefl; uniform mat4 uReflM; uniform float uReflY, uReflOn;
void main() {
  vec3 g = normalize(cross(dFdx(vW), dFdy(vW))); if (g.y < 0.) g = -g; float fall = smoothstep(.9985, .985, g.y); vec3 V = vW - uCam; float d = length(V); V /= d; vec2 p = vW.xz; float near = clamp(1.3 - d / 90., 0., 1.), mid = clamp(1.4 - d / 420., 0., 1.);
  vec2 s = rip(p, .021, vec2(.0035, .0021)) * .55 + rip(p, .083, vec2(-.006, .009)) * .5 * mid + rip(p.yx, .31, vec2(.021, -.017)) * .42 * near; float gust = .45 + .9 * texture(uNs, p * .0031 + uTime * .0007).g; s *= gust * 1.15; vec3 n = normalize(vec3(-s.x, 1., -s.y)); n = normalize(mix(n, vec3(n.x * 4., 1., n.z * 4.), fall));
  float c = max(dot(n, -V), .015), F = .02 + .98 * pow(1. - c, 5.); vec3 r = reflect(V, n); r.y = abs(r.y) + .004; vec3 R = skyc(normalize(r));
  if (uReflOn > .5 && abs(vW.y - uReflY) < 1.2) { vec4 q = uReflM * vec4(vW.x + s.x * min(d, 60.) * .9, uReflY, vW.z + s.y * min(d, 60.) * .9, 1.); vec2 t = q.xy / q.w; t.y -= abs(s.x + s.y) * .12; vec3 m = texture(uRefl, clamp(t, .002, .998)).rgb; R = (toLin(m) + .02) / uExpo; }
  float sh = shadowAt(vW, vec3(0., 1., 0.)); vec3 L = uSunCol * max(uSunDir.y, 0.) * (.25 + .75 * sh) + uSkyUp; vec3 body = vec3(.047, .053, .030) * L * (.9 + .3 * gust); vec3 h = normalize(uSunDir - V); float sp = pow(max(dot(n, h), 0.), 900.) * 14. + pow(max(dot(n, h), 0.), 160.) * .7;
  vec3 o = mix(body, R, F) + uSunCol * sp * sh * F * 6.; float fo = fall * (.45 + .55 * texture(uNs, p * .13 + vec2(0., uTime * .12)).b); o = mix(o, vec3(.75) * L, clamp(fo * 1.3 - .15, 0., .9)); oC = done(o, vW); }`, un);

export class Water {
  constructor(gl, scene, o = {}) { this.gl = gl; this.scene = scene; this.on = o.reflect !== false; const s = o.size ?? 1024; this.rt = new T.WebGLRenderTarget(s, s >> 1, { generateMipmaps: false }); this.cam = new T.PerspectiveCamera(); this.L = new Set(); this.hide = []; un.uRefl.value = this.rt.texture; this.fr = new T.Frustum(); this.k = 0; }
  // 見えている水面のうち、いちばん近いもの
  pick(cam) { let b = null, bd = 420; this.fr.setFromProjectionMatrix(new T.Matrix4().multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse)); for (const m of this.L) { if (!this.fr.intersectsSphere(m.userData.s)) continue; const d = Math.max(0, m.userData.s.center.distanceTo(cam.position) - m.userData.s.radius); if (d < bd) { bd = d; b = m; } } return b; }
  update(cam) {
    if (!this.on) { un.uReflOn.value = 0; return; } cam.updateMatrixWorld(); const m = this.pick(cam); if (!m || cam.position.y < m.userData.y + .05) { un.uReflOn.value = 0; return; } const y = m.userData.y, C = this.cam, gl = this.gl;
    const p = cam.position, t = new T.Vector3(), up = new T.Vector3(0, 1, 0).applyQuaternion(cam.quaternion); cam.getWorldDirection(t); C.position.set(p.x, 2 * y - p.y, p.z); C.up.set(up.x, -up.y, up.z).negate(); C.lookAt(p.x + t.x, 2 * y - (p.y + t.y), p.z + t.z); C.up.set(up.x, -up.y, up.z); C.lookAt(p.x + t.x, 2 * y - (p.y + t.y), p.z + t.z); C.projectionMatrix.copy(cam.projectionMatrix); C.near = cam.near; C.far = cam.far; C.updateMatrixWorld(); C.matrixWorldInverse.copy(C.matrixWorld).invert();
    un.uReflM.value.set(.5, 0, 0, .5, 0, .5, 0, .5, 0, 0, .5, .5, 0, 0, 0, 1).multiply(C.projectionMatrix).multiply(C.matrixWorldInverse);
    // 水面より下を切る（斜めの手前の面）
    const pl = new T.Plane(new T.Vector3(0, 1, 0), -(y - .12)).applyMatrix4(C.matrixWorldInverse), c = new T.Vector4(pl.normal.x, pl.normal.y, pl.normal.z, pl.constant), M = C.projectionMatrix.elements, q = new T.Vector4((Math.sign(c.x) + M[8]) / M[0], (Math.sign(c.y) + M[9]) / M[5], -1, (1 + M[10]) / M[14]); c.multiplyScalar(2 / c.dot(q)); M[2] = c.x; M[6] = c.y; M[10] = c.z + 1; M[14] = c.w; C.projectionMatrixInverse.copy(C.projectionMatrix).invert();
    const keep = U.uCam.value.clone(), hid = []; for (const w of this.L) { w.visible = false; hid.push(w); } for (const f of this.hide) for (const o of f()) if (o.visible) { o.visible = false; hid.push(o); } U.uCam.value.copy(C.position); const old = gl.getRenderTarget(); gl.setRenderTarget(this.rt); const aa = U.uAA.value; U.uAA.value = 0; gl.clear(); gl.render(this.scene, C); U.uAA.value = aa; gl.setRenderTarget(old); U.uCam.value.copy(keep); for (const o of hid) o.visible = true; un.uReflY.value = y; un.uReflOn.value = 1;
  }
}
