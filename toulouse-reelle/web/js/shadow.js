// 太陽の影: 近く・中くらい・遠くの 3 枚。動かない街の影は、カメラが動いた分だけ描き直す
import * as T from 'three';
import { U } from './mats.js';
export class Shadows {
  constructor(size = 2048, R = [20, 85, 420]) {
    this.scene = new T.Scene(); this.scene.matrixWorldAutoUpdate = true; this.R = R; this.C = R.map((r, i) => {
      const s = i === 2 ? size : size, rt = new T.WebGLRenderTarget(s, s, { depthTexture: new T.DepthTexture(s, s, T.UnsignedIntType), minFilter: T.NearestFilter, magFilter: T.NearestFilter, generateMipmaps: false, stencilBuffer: false }); rt.depthTexture.compareFunction = T.LessEqualCompare; rt.depthTexture.magFilter = rt.depthTexture.minFilter = T.LinearFilter;
      const c = new T.OrthographicCamera(-r, r, r, -r, 0, 1200); c.layers.enableAll(); if (i === 0) c.layers.disable(5); return { rt, c, r, s, at: new T.Vector3(1e9, 0, 0), dirty: true }; });
    // 建物だけの影（4 枚目。遠くの 1 枚と同じ向き）: 木の葉ごしの光が、建物の日かげに入った木にまで当たらないようにする
    { const b = this.B = new T.WebGLRenderTarget(1024, 1024, { depthTexture: new T.DepthTexture(1024, 1024, T.UnsignedIntType), minFilter: T.NearestFilter, magFilter: T.NearestFilter, generateMipmaps: false, stencilBuffer: false }); b.depthTexture.compareFunction = T.LessEqualCompare; b.depthTexture.magFilter = b.depthTexture.minFilter = T.LinearFilter; }
    U.uShT.value.set(...R.map(r => 2 * r / size * 1.6)); this.dir = new T.Vector3(); this.q = 0; this.objMat = new T.RawShaderMaterial({ glslVersion: T.GLSL3, side: T.DoubleSide, colorWrite: false, vertexShader: 'precision highp float; uniform mat4 modelMatrix, viewMatrix, projectionMatrix; in vec3 position; void main() { gl_Position = projectionMatrix * viewMatrix * modelMatrix * vec4(position, 1.); }', fragmentShader: 'precision mediump float; out vec4 o; void main() { o = vec4(1.); }' });
  }
  dirty() { for (const c of this.C) c.dirty = true; }
  update(gl, cam, fwd) {
    const d = U.uSunDir.value; if (d.y < .02) { if (!this.off) { this.off = true; } } if (this.dir.distanceToSquared(d) > 1e-7) { this.dir.copy(d); this.dirty(); }
    const old = gl.getRenderTarget(); let done = 0;
    this.C.forEach((c, i) => {
      const f = new T.Vector3().copy(cam).addScaledVector(fwd, c.r * [.55, .55, .35][i]), mv = Math.hypot(f.x - c.at.x, f.z - c.at.z); if (i > 0 && !(mv > c.r * .12 || (c.dirty && this.q++ % 3 === 0))) return; if (i > 0 && done && c.at.x < 1e8) return; if (i > 0) done++;
      c.dirty = false; c.at.copy(f); const up = Math.abs(d.y) > .99 ? new T.Vector3(0, 0, 1) : new T.Vector3(0, 1, 0), M = new T.Matrix4().lookAt(new T.Vector3(), d.clone().negate(), up), X = new T.Vector3().setFromMatrixColumn(M, 0), Y = new T.Vector3().setFromMatrixColumn(M, 1), px = 2 * c.r / c.s, a = Math.round(f.dot(X) / px) * px, b = Math.round(f.dot(Y) / px) * px, z = f.dot(d);
      c.c.position.set(0, 0, 0).addScaledVector(X, a).addScaledVector(Y, b).addScaledVector(d, z + 600); c.c.quaternion.setFromRotationMatrix(new T.Matrix4().lookAt(new T.Vector3(), d.clone().negate(), up)); c.c.updateMatrixWorld(true); c.c.updateProjectionMatrix();
      gl.setRenderTarget(c.rt); gl.clear(true, true, false); gl.render(this.scene, c.c); U['uSh' + i].value = c.rt.depthTexture; U.uShM.value[i].set(.5, 0, 0, .5, 0, .5, 0, .5, 0, 0, .5, .5, 0, 0, 0, 1).multiply(c.c.projectionMatrix).multiply(c.c.matrixWorldInverse);
      if (i === 2) { c.c.layers.set(4); gl.setRenderTarget(this.B); gl.clear(true, true, false); gl.render(this.scene, c.c); c.c.layers.enableAll(); U.uShB.value = this.B.depthTexture; }
    });
    gl.setRenderTarget(old);
  }
}
