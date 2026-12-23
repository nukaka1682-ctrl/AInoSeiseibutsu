import * as T from 'three';
import { U } from './mats.js';
import { Sky, sunAt } from './sky.js';
import { Shadows } from './shadow.js';
import { City } from './stream.js';
import { Veg } from './veg.js';
import { Props } from './props.js';
import { Water } from './water.js';
import { World } from './world.js';
import { Input } from './input.js';
import { Bike, Rig } from './bike.js';

const Q = new URLSearchParams(location.search), N = (k, d) => Q.has(k) ? +Q.get(k) : d;
const gl = new T.WebGLRenderer({ antialias: true, powerPreference: 'high-performance', preserveDrawingBuffer: Q.has('v') }); gl.setPixelRatio(Q.has('v') ? 1 : Math.min(devicePixelRatio, 2)); gl.setSize(innerWidth, innerHeight); gl.toneMapping = T.NoToneMapping; gl.outputColorSpace = T.LinearSRGBColorSpace; document.body.append(gl.domElement); gl.info.autoReset = false;
const scene = new T.Scene(), cam = new T.PerspectiveCamera(N('fov', 65), innerWidth / innerHeight, .15, 9000), DATA = Q.get('data') || './city';
const sky = new Sky(scene), sh = new Shadows(N('sh', 2048));
const setTime = h => { const [az, el] = sunAt(N('day', 150), h); sky.set(az, el, N('cloud', .4), N('haze', 1)); }; setTime(N('h', 15));
const ix = await fetch(DATA + '/index.json').then(r => r.json()); const city = new City(gl, scene, sh, DATA, ix, { R0: N('r0', 115), R1: N('r1', 340), size: N('tex', 2048) }), water = city.water = new Water(gl, scene, { reflect: N('refl', 1) > 0 }), veg = new Veg(city, scene, sh), props = new Props(city, scene, sh), world = new World(city, props), bike = new Bike(world, scene, sh), rig = new Rig(cam, world), input = new Input(gl.domElement);
addEventListener('resize', () => { gl.setSize(innerWidth, innerHeight); cam.aspect = innerWidth / innerHeight; cam.updateProjectionMatrix(); });
const v = (Q.get('v') || '335,95,18.7,300,8').split(',').map(Number), look = () => { const h = v[3] * Math.PI / 180, p = v[4] * Math.PI / 180; cam.position.set(v[0], v[2], -v[1]); cam.lookAt(v[0] + Math.sin(h) * Math.cos(p), v[2] + Math.sin(p), -(v[1] + Math.cos(h) * Math.cos(p))); };
const play = !Q.has('v') || Q.has('ride'); bike.place(v[0], -v[1], v[3] * Math.PI / 180); rig.fresh = true; input.on.KeyC = () => { rig.mode = (rig.mode + 1) % 3; }; if (!play) look(); const fwd = new T.Vector3(); let last = performance.now(), t0 = last, quiet = 0; window.G = { water, bike, rig, world, input, props, veg, T, gl, scene, cam, city, sky, sh, U, setTime, look(a) { a.forEach((x, i) => { v[i] = x; }); look(); quiet = 0; window.READY = 0; } };
gl.setAnimationLoop(t => {
  const dt = Math.min(.1, (t - last) / 1000); last = t; U.uTime.value = (t - t0) / 1000; if (play) { const I = Q.has('ride') ? { go: 1, steer: 0, brake: 0, sprint: 0, lx: 0, ly: 0, zoom: 0 } : input.read(); if (bike.w.height(bike.p.x, bike.p.z) !== null) { if (bike.wait !== 0) { bike.wait = 0; bike.p.y = world.height(bike.p.x, bike.p.z); } if (!window.HOLD) bike.update(dt, I); } rig.update(dt, bike, I); } city.update(play ? bike.p : cam.position); city.tick(dt); veg.update(); props.update(play ? bike.p : cam.position); U.uCam.value.copy(cam.position); cam.getWorldDirection(fwd); fwd.y = 0; fwd.normalize(); gl.info.reset(); sh.update(gl, cam.position, fwd); water.update(cam); gl.render(scene, cam);
  if (city.busy || !city.t.size || (city.fd && city.fd.size) || sh.C.some((c, i) => i && c.dirty)) quiet = 0; else if (++quiet === 4) { window.READY = 1; window.info = { calls: gl.info.render.calls, tris: gl.info.render.triangles, tex: gl.info.memory.textures, fmt: city.fmt, ms: Math.round(t - t0) }; }
});
