// 目の慣れ: 画面の明るさを少しずつ読み取り、露出をゆっくり合わせる（暗い路地では明るく、広場では抑える）
import { U } from './mats.js';
export class Eye {
  constructor(gl, sky, o = {}) { this.x = gl.getContext(); this.sky = sky; this.ev = 1; this.to = 1; this.t = 0; this.min = o.min ?? .60; this.max = o.max ?? 1.75; this.aim = o.aim ?? 112; this.rows = 7; this.i = 0; this.L = []; }
  // 描いた直後に呼ぶ。横 1 行ずつ、場所を変えながら読む。読み取りは GPU を待たせないように、次の機会に受け取る
  update(dt, snap) {
    const x = this.x; if (this.f) { const s = x.clientWaitSync(this.f, 0, 0); if (s === x.ALREADY_SIGNALED || s === x.CONDITION_SATISFIED) { x.deleteSync(this.f); this.f = null; x.bindBuffer(x.PIXEL_PACK_BUFFER, this.b); x.getBufferSubData(x.PIXEL_PACK_BUFFER, 0, this.d); x.bindBuffer(x.PIXEL_PACK_BUFFER, null); this.eval(); } }
    if (!this.f && (this.t += dt) > .05) { this.t = 0; const w = x.drawingBufferWidth, h = x.drawingBufferHeight; if (this.w !== w) { this.w = w; this.d = new Uint8Array(w * 4); this.b ??= x.createBuffer(); x.bindBuffer(x.PIXEL_PACK_BUFFER, this.b); x.bufferData(x.PIXEL_PACK_BUFFER, w * 4, x.STREAM_READ); } this.i = (this.i + 3) % this.rows; x.bindFramebuffer(x.FRAMEBUFFER, null); x.bindBuffer(x.PIXEL_PACK_BUFFER, this.b); x.readPixels(0, h * (.10 + .75 * this.i / (this.rows - 1)) | 0, w, 1, x.RGBA, x.UNSIGNED_BYTE, 0); x.bindBuffer(x.PIXEL_PACK_BUFFER, null); this.f = x.fenceSync(x.SYNC_GPU_COMMANDS_COMPLETE, 0); x.flush(); }
    this.ev = snap ? this.to : this.ev + (this.to - this.ev) * (1 - Math.exp(-dt * (this.to < this.ev ? 1.8 : .9))); this.sky.ev = this.ev; U.uExpo.value = this.sky.expo * this.ev;
  }
  // 空を除いた明るさの平均（青く明るい所は弱く数える）。行ごとの値を、露出 1 の時の明るさに直して覚えておく
  eval() { const d = this.d; let s = 0, n = 0; for (let i = 0; i < d.length; i += 20) { const r = d[i], g = d[i + 1], b = d[i + 2], l = (r * .3 + g * .55 + b * .15), w = b > r * 1.25 && l > 90 ? .06 : 1; s += Math.log(l + 9) * w; n += w; } this.L[this.i] = [s - Math.log(this.ev) / 2.2 * n, n]; let S = 0, W = 0; for (const q of this.L) if (q) { S += q[0]; W += q[1]; } const L = Math.exp(S / Math.max(W, 1)) - 9; this.to = Math.max(this.min, Math.min(this.max, Math.pow(this.aim * (this.sky.dim ?? 1) / Math.max(12, L), 1.7))); }
}
