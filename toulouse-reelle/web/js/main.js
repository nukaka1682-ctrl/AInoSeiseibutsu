// 起動と、毎フレームの流れ。?v=x,y,高さ,方位,上下 で、決まった場所からの眺めだけを出す（確認用）
import { dir } from './box.js';
import * as T from 'three';
import { U } from './mats.js';
import { makeDetail } from './detail.js';
import { Sky, sunAt } from './sky.js';
import { Shadows } from './shadow.js';
import { City } from './stream.js';
import { Veg } from './veg.js';
import { Props } from './props.js';
import { Wires } from './wires.js';
import { Water } from './water.js';
import { World } from './world.js';
import { Input } from './input.js';
import { Bike, Rig } from './bike.js';
import { Far } from './far.js';
import { Life } from './life.js';
import { Mons } from './mons.js';
import { Capi } from './capi.js';
import { Eye } from './eye.js';
import { Game } from './game.js';
import { D, save } from './save.js';

const Q = new URLSearchParams(location.search), N = (k, d) => Q.has(k) ? +Q.get(k) : d, DEV = Q.has('v'), touch = matchMedia('(pointer: coarse)').matches, DATA = Q.has('data') ? new URL(Q.get('data'), location.href).href : new URL('../city', import.meta.url).href;
// 画質: [画素の細かさの上限, 細かい絵の範囲, 街の範囲, 絵の大きさ, 影の大きさ, 水の映り込み, 遠景の範囲]
const QL = { low: [1, 55, 200, 1024, 1024, 0, 1100], mid: [1.5, 80, 260, 1024, 1536, 1, 1700], high: [2, 115, 340, 2048, 2048, 1, 2600] }, lvl = () => { const q = D.set.q || 'auto'; return q === 'auto' ? (touch ? 'mid' : 'high') : q; };
const [PR, R0, R1, TX, SH, RF, RX] = QL[lvl()]; const dpr = devicePixelRatio || 1; let pr = DEV ? 1 : Math.min(dpr, PR);
const boot = document.getElementById('boot'), bp = p => document.getElementById('bbar')?.style.setProperty('--p', Math.round(p * 100) + '%'), unboot = () => { if (boot && !boot.classList.contains('off')) { boot.classList.add('off'); setTimeout(() => boot.remove(), 900); } }; if (DEV) boot?.remove(); bp(.15);
const gl = new T.WebGLRenderer({ antialias: !touch || dpr < 2, powerPreference: 'high-performance', preserveDrawingBuffer: DEV }); gl.setPixelRatio(pr); gl.setSize(innerWidth, innerHeight); U.uAA.value = gl.getContextAttributes().antialias ? 1 : 0; gl.toneMapping = T.NoToneMapping; gl.outputColorSpace = T.LinearSRGBColorSpace; document.body.prepend(gl.domElement); gl.info.autoReset = false;
const scene = new T.Scene(), cam = new T.PerspectiveCamera(N('fov', 65), innerWidth / innerHeight, .15, 12000), sky = new Sky(scene), sh = new Shadows(N('sh', SH));
const setTime = (h, cloud = N('cloud', .4), day = N('day', 150)) => { const [az, el] = sunAt(day, h); sky.hour = h; sky.set(az, el, cloud, N('haze', 1)); }; setTime(N('h', D.set.h ?? 16), D.set.cloud ?? .4);
const get = p => fetch(DATA + p).then(r => { if (!r.ok) throw new Error(p); return r.json(); }), [ix, data] = await Promise.all([get('/index.json'), DEV && !Q.has('life') ? get('/city.json').catch(() => null) : get('/city.json')]);
dir.ix = ix; dir.base = DATA;
bp(.3);
U.uDet.value = makeDetail(gl, touch ? 512 : 1024, 8);
const city = new City(gl, scene, sh, DATA, ix, { R0: N('r0', R0), R1: N('r1', R1), size: N('tex', TX), touch, fmt: Q.get('fmt') }), water = city.water = new Water(gl, scene, { reflect: N('refl', RF) > 0 }), veg = new Veg(city, scene, sh), props = new Props(city, scene, sh, { R: R1 * .68 }), wires = new Wires(city, scene), world = new World(city, props), bike = new Bike(world, scene, sh), rig = new Rig(cam, world), input = new Input(gl.domElement), far = new Far(city, scene, sh, DATA, ix, { R: N('far', RX) });
const eye = new Eye(gl, sky); let mons = null, capi = null, mload = Promise.all([get('/mons.json').then(d => { mons = O.mons = new Mons(scene, sh, world, d); if (window.G) window.G.mons = mons; }).catch(e => console.warn('mons', e.message)), get('/capi.json').then(async d => { const u = DATA + '/capi.webp'; let t; if (touch) t = city.tex(await city.pool.run('pic', { url: u, fmt: city.fmt }, 60)); else { t = new T.Texture(await createImageBitmap(await (await fetch(u)).blob(), { premultiplyAlpha: 'none', colorSpaceConversion: 'none' })); t.flipY = false; t.anisotropy = 8; t.needsUpdate = true; } capi = O.capi = new Capi(scene, sh, d, t); }).catch(e => console.warn('capi', e.message))]).finally(() => { mload = null; });
addEventListener('resize', () => { gl.setSize(innerWidth, innerHeight); cam.aspect = innerWidth / innerHeight; cam.updateProjectionMatrix(); });

const fwd = new T.Vector3(), O = { T, gl, scene, cam, eye, city, city3: city, sky, sh, U, water, veg, props, world, bike, rig, input, far, setTime }; let G = null, life = null, v = null, look = null, play = true;
if (DEV) {
  v = Q.get('v').split(',').map(Number); look = () => { const h = v[3] * Math.PI / 180, p = v[4] * Math.PI / 180; cam.position.set(v[0], v[2], -v[1]); cam.lookAt(v[0] + Math.sin(h) * Math.cos(p), v[2] + Math.sin(p), -(v[1] + Math.cos(h) * Math.cos(p))); }; play = Q.has('ride'); bike.place(v[0], -v[1], v[3] * Math.PI / 180); rig.fresh = true; if (!play) look(); if (Q.has('life') && data) life = O.life = new Life(data, null, world, scene, sh, N('life', 1)); window.G = { ...O, look(a) { a.forEach((x, i) => { v[i] = x; }); look(); O.quiet = 0; window.READY = 0; } };
} else {
  // タイトルの間は、ポン・ヌフのまわりをゆっくり飛ぶ
  const titleCam = (t, c) => { const x = -158 + Math.sin(t * .031) * 42, y = 232 + Math.cos(t * .023) * 30; c.position.set(x, 12 + Math.sin(t * .05) * 3.5, -y); c.lookAt(-128 + Math.sin(t * .02) * 18, 10, -45); c.fov = c.aspect < 1 ? 66 : 48; c.updateProjectionMatrix(); };
  const quality = () => { const q = QL[lvl()]; pr = Math.min(dpr, q[0]); gl.setPixelRatio(pr); [, city.R0, city.R1, city.size] = q; water.on = q[5] > 0; props.R = q[2] * .68; far.R = q[6]; };
  G = new Game({ ...O, city: data, base: DATA, start: [-164.5, 32.9, 1.344], titleCam, quality }); life = O.life = G.life = new Life(data, G.geo, world, scene, sh, D.set.life); G.setTime(D.set.h, D.set.cloud); rig.mode = D.set.cam || 0; cam.position.set(-158, 12, -262); window.G = G;
}

// 重い時は、画素の細かさを自動で下げる
let ft = 16, slow = 0; const adapt = dt => { if (DEV || (D.set.q || 'auto') !== 'auto') return; ft += (dt * 1000 - ft) * .03; slow += dt; if (slow < 2.5 || city.busy > 3) return; slow = 0; const mx = Math.min(dpr, QL[lvl()][0]); if (ft > 27 && pr > .62) { pr = Math.max(.6, pr * .86); gl.setPixelRatio(pr); } else if (ft < 18.5 && pr < mx) { pr = Math.min(mx, pr * 1.08); gl.setPixelRatio(pr); } };
let last = performance.now(), t0 = last, quiet = 0, p0 = 0; const at = new T.Vector3(), vel = new T.Vector3(); O.quiet = 0;
gl.setAnimationLoop(t => {
  const dt = Math.min(.1, (t - last) / 1000); last = t; U.uTime.value = (t - t0) / 1000; if (G?.state === 'map') return; let own = !play;
  if (play) {
    const go = !G || G.state === 'play', on = !G || G.on; if (on && world.height(bike.p.x, bike.p.z) !== null) { if (bike.wait !== 0) { bike.wait = 0; bike.p.y = world.height(bike.p.x, bike.p.z); rig.fresh = true; } if (go && !window.HOLD) { const I = Q.has('ride') ? { go: 1, steer: 0, brake: 0, sprint: 0, lx: 0, ly: 0, zoom: 0 } : input.read(); if (G?.tour && !G.tour.run) { I.go = I.sprint = 0; I.brake = 1; } bike.update(dt, I); if (!G?.free) rig.update(dt, bike, I); } else if (G && !G.free && G.on) rig.update(dt, bike, { lx: 0, ly: 0, zoom: 0 }); } else if (on) rig.update(dt, bike, { lx: 0, ly: 0, zoom: 0 }); if (G?.view(dt, cam)) own = true;
  }
  at.copy(own ? cam.position : bike.p); if (own && G) { cam.getWorldDirection(fwd); at.addScaledVector(fwd, G.on ? 20 : 130); } vel.set(Math.sin(bike.h) * bike.v, 0, -Math.cos(bike.h) * bike.v); city.update(at, own ? null : vel); city.tick(dt); veg.update(); props.update(at); mons?.update(cam.position); capi?.update(cam.position, sky.hour); life?.update(dt, at, bike, G); G?.update(dt); U.uCam.value.copy(cam.position); far.update(at, dt);
  cam.getWorldDirection(fwd); fwd.y = 0; fwd.normalize(); gl.info.reset(); sh.update(gl, cam.position, fwd); water.update(cam); gl.render(scene, cam); if (N('eye', 1)) eye.update(dt, DEV); adapt(dt); if (G && !G.on && p0 < 1) { let a = 0, b = 0; for (const q of city.t.values()) { b++; if (q.st === 2) a++; } p0 = b > 5 && city.near(at, 90) ? 1 : Math.min(.96, a / Math.max(b, 8)); G.ready(p0); bp(.3 + .7 * p0); if (p0 > .55 || t - t0 > 15000) unboot(); }
  if (city.busy || far.busy || mload || !city.t.size || (city.fd && city.fd.size) || sh.C.some((c, i) => i && c.dirty)) O.quiet = 0; else if (++O.quiet === (DEV && N('eye', 1) ? 34 : 4)) { window.READY = 1; window.info = { calls: gl.info.render.calls, tris: gl.info.render.triangles, tex: gl.info.memory.textures, fmt: city.fmt, ms: Math.round(t - t0) }; }
});
