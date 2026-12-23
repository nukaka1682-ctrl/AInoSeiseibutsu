// キャンバスで手続き的に作るテクスチャ。画像ファイルを持たずに「ばら色の街」らしい見た目を出す。
// 建物の正面（窓のある壁）は facades.js で色付きで描く。それ以外は色を頂点カラーで付けるので、ほぼ白で描いておく。
import * as THREE from 'three';
import { mulberry32 } from '../geo.js';
import { makeCapitoleTexture, makeChurchTexture, makeFacadeAtlases } from './facades.js';
import { makeTowerTexture } from './towers.js';
import { makeMonumentTexture } from './monuments.js';

function canvas(w, h) {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  return [c, c.getContext('2d')];
}

function toTexture(c, { repeat = true, srgb = true, anisotropy = 8 } = {}) {
  const t = new THREE.CanvasTexture(c);
  if (repeat) t.wrapS = t.wrapT = THREE.RepeatWrapping;
  if (srgb) t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = anisotropy;
  t.needsUpdate = true;
  return t;
}

// トゥールーズの薄いレンガ（brique foraine）の壁を描く。写真（Wikimedia Commons の Toulouse の煉瓦壁）を手本に:
// レンガは長さ約 36 cm・厚さ約 5.5 cm、目地は 2 cm 前後と太く、砂色の石灰モルタル。縦目地の位置は段ごとに不規則。
// レンガは焼きムラで濃淡があり、角が丸く下の縁に影ができる。ppm: 1 m あたりのピクセル数
function brickWall(ctx, W, H, ppm, rnd, { bricks, mortar, grain = 0.18 }) {
  const course = Math.round(0.078 * ppm), bh = Math.max(2, Math.round(0.05 * ppm));
  ctx.fillStyle = mortar;
  ctx.fillRect(0, 0, W, H);
  // モルタルのざらつき
  for (let i = 0; i < (W * H) / 14; i++) {
    ctx.fillStyle = rnd() < 0.5 ? 'rgba(90,70,50,0.18)' : 'rgba(255,250,235,0.22)';
    ctx.fillRect(rnd() * W, rnd() * H, 1, 1);
  }
  for (let y = 0; y < H; y += course) {
    let x = -Math.floor(rnd() * 0.3 * ppm);
    while (x < W) {
      const len = Math.round((0.3 + rnd() * 0.12) * ppm);
      const gap = Math.max(1, Math.round((0.012 + rnd() * 0.012) * ppm));
      const c = bricks[Math.floor(rnd() * bricks.length)];
      const k = 0.93 + rnd() * 0.12;
      const top = y + Math.round((course - bh) / 2) + (rnd() < 0.2 ? 1 : 0);
      ctx.fillStyle = shade(c, k);
      ctx.fillRect(x, top, len, bh);
      // 下の縁の影・上の縁の明るさ（角の丸み）
      ctx.fillStyle = 'rgba(40,20,10,0.28)';
      ctx.fillRect(x, top + bh - 1, len, 1);
      ctx.fillStyle = 'rgba(255,235,210,0.18)';
      ctx.fillRect(x, top, len, 1);
      // 焼きムラ（端が濃い・中ほどに斑点）
      if (rnd() < 0.5) {
        ctx.fillStyle = 'rgba(60,25,10,0.18)';
        ctx.fillRect(rnd() < 0.5 ? x : x + len - len * 0.25, top, len * 0.25, bh);
      }
      for (let k2 = 0; k2 < len / 6; k2++) {
        ctx.fillStyle = rnd() < 0.5 ? `rgba(70,30,15,${grain})` : `rgba(255,225,190,${grain})`;
        ctx.fillRect(x + rnd() * len, top + rnd() * bh, 1 + rnd() * 2, 1);
      }
      // 角の欠け
      if (rnd() < 0.15) {
        ctx.fillStyle = mortar;
        ctx.fillRect(rnd() < 0.5 ? x : x + len - 2, top, 2, 1 + Math.floor(rnd() * 2));
      }
      x += len + gap;
    }
  }
}

// 16 進数の色を k 倍した sRGB の色。shade() は THREE.Color が線形の色に直した値をそのまま使うので、書いた色より
// かなり暗く・濃くなる（既存のテクスチャはその色合いで合わせてある）。通りの石は写真の色をそのまま書けるようこちらを使う
function shadeSrgb(hex, k) {
  const v = parseInt(hex.slice(1), 16);
  const f = (x) => Math.min(255, Math.round(x * k));
  return `rgb(${f((v >> 16) & 255)},${f((v >> 8) & 255)},${f(v & 255)})`;
}

function shade(hex, k) {
  const c = new THREE.Color(hex);
  return `rgb(${Math.min(255, Math.round(c.r * 255 * k))},${Math.min(255, Math.round(c.g * 255 * k))},${Math.min(255, Math.round(c.b * 255 * k))})`;
}

// 窓のない壁（教会・切妻部分・隣と接する壁など）。色は頂点カラーで付けるので、明るさの模様だけ（4 m で 1 周）。
// 真ん中の 2×2 画素（1.6 cm の点）は白: 模様のない面（打ち放しのコンクリート・手すり。UV が (0.5, 0.5) の 1 点だけの面）は、
// 頂点カラーの色がそのまま出る（たまたま暗いレンガの点に当たり、コンクリートが茶色く暗くなっていた）
export function makePlainWallTexture() {
  const S = 512;
  const [c, ctx] = canvas(S, S);
  brickWall(ctx, S, S, S / 4, mulberry32(11), { bricks: ['#d8d0cc', '#cfc4bf', '#e2dad5', '#c6bbb5', '#ddd2c9'], mortar: '#fffaf2', grain: 0.12 });
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(S / 2 - 1, S / 2 - 1, 2, 2);
  return toTexture(c);
}

// 敷地の塀（4 m で 1 周、v = 0 が地面）。brick: レンガむき出し、render: 漆喰（ところどころはがれてレンガが見える）
export function makeEnclosureTexture(kind) {
  const S = 512, ppm = S / 4;
  const [c, ctx] = canvas(S, S);
  const rnd = mulberry32(kind === 'brick' ? 21 : kind === 'concrete' ? 23 : 22);
  if (kind === 'concrete') {
    // 打ち放しのコンクリート（写真帖 K07-084・099・103: Boulevard Richard Wagner の堤防の壁。明るい灰色がかったベージュで、
    // 型枠の横の継ぎ目、ところどころの染み、上からの黒い雨だれ）。色は頂点カラーで掛ける
    ctx.fillStyle = '#d9d5cb';
    ctx.fillRect(0, 0, S, S);
    for (let i = 0; i < 50; i++) {
      const r = 30 + rnd() * 110, x = rnd() * S, y = rnd() * S;
      const g = ctx.createRadialGradient(x, y, 0, x, y, r);
      g.addColorStop(0, rnd() < 0.55 ? 'rgba(110,105,95,0.13)' : 'rgba(250,248,240,0.12)');
      g.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = g;
      ctx.fillRect(x - r, y - r, r * 2, r * 2);
    }
    for (let i = 0; i < S * 10; i++) {
      ctx.fillStyle = rnd() < 0.5 ? 'rgba(70,65,60,0.1)' : 'rgba(255,255,250,0.12)';
      ctx.fillRect(rnd() * S, rnd() * S, 1, 1);
    }
    // 型枠の継ぎ目（約 1 m おきの横の線と、2 m おきの縦の線）
    ctx.fillStyle = 'rgba(90,85,78,0.22)';
    for (let y = ppm; y < S; y += ppm) ctx.fillRect(0, y, S, 2);
    for (let x = 0; x < S; x += ppm * 2) ctx.fillRect(x, 0, 2, S);
    // 上からの雨だれ（黒く長い筋）
    for (let i = 0; i < 26; i++) {
      const x = rnd() * S, len = (0.6 + rnd() * 2.2) * ppm, top = rnd() * S * 0.5;
      const sg = ctx.createLinearGradient(0, top, 0, top + len);
      sg.addColorStop(0, 'rgba(45,42,38,0.26)');
      sg.addColorStop(1, 'rgba(45,42,38,0)');
      ctx.fillStyle = sg;
      ctx.fillRect(x, top, 2 + rnd() * 14, len);
    }
    return toTexture(c);
  }
  brickWall(ctx, S, S, ppm, rnd, {
    bricks: ['#c58a68', '#cc9471', '#b97c5a', '#d29e7e', '#bf835f', '#b27556', '#cd9374', '#bd8463'],
    mortar: '#cdb99b',
  });
  if (kind === 'render') {
    // 漆喰: 大きな面で覆い、はがれた所だけレンガを残す
    const [m, mctx] = canvas(S, S);
    mctx.fillStyle = '#ddcaa8';
    mctx.fillRect(0, 0, S, S);
    for (let i = 0; i < 40; i++) {
      const r = 20 + rnd() * 80, x = rnd() * S, y = rnd() * S;
      const g = mctx.createRadialGradient(x, y, 0, x, y, r);
      g.addColorStop(0, rnd() < 0.5 ? 'rgba(120,100,70,0.12)' : 'rgba(255,248,230,0.14)');
      g.addColorStop(1, 'rgba(0,0,0,0)');
      mctx.fillStyle = g;
      mctx.fillRect(x - r, y - r, r * 2, r * 2);
    }
    for (let i = 0; i < S * 12; i++) {
      mctx.fillStyle = rnd() < 0.5 ? 'rgba(80,60,40,0.12)' : 'rgba(255,255,245,0.15)';
      mctx.fillRect(rnd() * S, rnd() * S, 1, 1);
    }
    // はがれ（不規則な形）
    mctx.globalCompositeOperation = 'destination-out';
    for (let i = 0; i < 7; i++) {
      const cx = rnd() * S, cy = S - rnd() * S * 0.5;
      mctx.beginPath();
      for (let k = 0; k < 12; k++) {
        const a = (k / 12) * Math.PI * 2, r = (12 + rnd() * 30) * (0.6 + rnd() * 0.6);
        mctx.lineTo(cx + Math.cos(a) * r * 1.6, cy + Math.sin(a) * r);
      }
      mctx.fill();
    }
    mctx.globalCompositeOperation = 'source-over';
    ctx.drawImage(m, 0, 0);
  }
  // 地面から 0.5 m ほどの湿気・泥はね、上から雨だれ
  const g = ctx.createLinearGradient(0, S, 0, S - 0.6 * ppm);
  g.addColorStop(0, 'rgba(50,40,30,0.35)');
  g.addColorStop(1, 'rgba(50,40,30,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, S - 0.6 * ppm, S, 0.6 * ppm);
  for (let i = 0; i < 14; i++) {
    const x = rnd() * S, len = (0.3 + rnd() * 1.2) * ppm;
    const top = S - (1.6 + rnd() * 1.4) * ppm;
    const sg = ctx.createLinearGradient(0, top, 0, top + len);
    sg.addColorStop(0, 'rgba(40,35,30,0.18)');
    sg.addColorStop(1, 'rgba(40,35,30,0)');
    ctx.fillStyle = sg;
    ctx.fillRect(x, top, 3 + rnd() * 10, len);
  }
  return toTexture(c);
}

// 樹冠の葉（trees.js が 2.4 m 四方で三方向から投影する）。明るさだけの絵: 奥の暗いすき間（0）から、手前の光の当たった小枝の葉（1）まで
// 5 層に重ねる。値は葉の重なりの高さでもあり、樹冠の縁では低い所から透けて、葉の形のぎざぎざの輪郭になる。userData.mean: 平均の値
export const LEAF_TILE = 2.4;
export function makeLeafTexture() {
  const S = 512;
  const [c, ctx] = canvas(S, S);
  const rnd = mulberry32(77);
  ctx.fillStyle = '#080808';
  ctx.fillRect(0, 0, S, S);
  const leaf = (x, y, a, len, w, v) => {
    for (const ox of x < len ? [0, S] : x > S - len ? [0, -S] : [0]) for (const oy of y < len ? [0, S] : y > S - len ? [0, -S] : [0]) {
      ctx.setTransform(Math.cos(a), Math.sin(a), -Math.sin(a), Math.cos(a), x + ox, y + oy);
      const g = Math.round(v * 255), d = Math.round(v * 200);
      ctx.fillStyle = `rgb(${g},${g},${g})`;
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.quadraticCurveTo(len * 0.35, -w, len, 0);
      ctx.quadraticCurveTo(len * 0.35, w, 0, 0);
      ctx.fill();
      // 葉の片側は少し暗い（主脈で折れる）
      ctx.fillStyle = `rgb(${d},${d},${d})`;
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.quadraticCurveTo(len * 0.35, w, len, 0);
      ctx.fill();
    }
  };
  for (const [n, lo, hi] of [[560, 0.14, 0.26], [520, 0.26, 0.42], [430, 0.42, 0.6], [300, 0.6, 0.8], [170, 0.8, 1]]) {
    for (let i = 0; i < n; i++) {
      // 小枝: 葉が左右に交互に 5〜9 枚
      let x = rnd() * S, y = rnd() * S, a = rnd() * Math.PI * 2;
      const v = lo + rnd() * (hi - lo), k = 5 + Math.floor(rnd() * 5), len = 15 + rnd() * 9;
      for (let j = 0; j < k; j++) {
        a += (rnd() - 0.5) * 0.3;
        x += Math.cos(a) * len * 0.36;
        y += Math.sin(a) * len * 0.36;
        leaf((x + S) % S, (y + S) % S, a + (j % 2 ? 1 : -1) * (0.5 + rnd() * 0.5), len * (0.75 + rnd() * 0.4), len * (0.24 + rnd() * 0.12), v * (0.86 + rnd() * 0.2));
      }
    }
  }
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  const d = ctx.getImageData(0, 0, S, S).data;
  let sum = 0;
  for (let i = 0; i < d.length; i += 4) sum += d[i];
  const t = toTexture(c, { srgb: false });
  t.userData.mean = sum / (d.length / 4) / 255;
  return t;
}

// 生け垣（街路写真帖 E08・F08・G07: 郊外の家の前の、刈り込んだトキワサンザシ・ゲッケイジュ・イボタノキの生け垣）。
// 暗い葉の奥に、大きさと緑の違う小さな葉の重なり、ところどころ明るい新芽と深い影。512 px = 4 m（塀と同じ。色は頂点カラーで掛ける）
export function makeHedgeTexture() {
  const S = 512;
  const [c, ctx] = canvas(S, S);
  const rnd = mulberry32(31);
  ctx.fillStyle = '#1d2d13';
  ctx.fillRect(0, 0, S, S);
  // 葉の塊の濃淡（直径 20〜60 cm）
  for (let i = 0; i < 160; i++) {
    const r = 12 + rnd() * 40, x = rnd() * S, y = rnd() * S;
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, rnd() < 0.6 ? 'rgba(70,98,40,0.55)' : 'rgba(12,22,8,0.5)');
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g;
    ctx.fillRect(x - r, y - r, r * 2, r * 2);
  }
  // 小さな葉（4〜7 cm）。下から上へ明るく重ねる
  const greens = ['#2f4a1e', '#3a5724', '#46662b', '#526f31', '#5f7d38', '#3f5e2a', '#6b8a3f'];
  for (let k = 0; k < 2; k++) {
    for (let i = 0; i < 14000; i++) {
      const x = rnd() * S, y = rnd() * S, w = 2.5 + rnd() * 3.5, h = 1.5 + rnd() * 2;
      ctx.fillStyle = greens[Math.floor(rnd() * greens.length)];
      ctx.globalAlpha = k ? 0.85 : 0.6;
      ctx.beginPath();
      ctx.ellipse(x, y, w, h, rnd() * Math.PI, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  // 光の当たった葉先と、奥の暗いすき間
  ctx.globalAlpha = 1;
  for (let i = 0; i < 2500; i++) {
    ctx.fillStyle = rnd() < 0.5 ? 'rgba(150,178,92,0.55)' : 'rgba(8,14,5,0.6)';
    ctx.fillRect(rnd() * S, rnd() * S, 1 + rnd() * 2, 1 + rnd() * 2);
  }
  return toTexture(c);
}

// 庭の低い塀の上の鉄の格子柵（街路写真帖 F08-031・F08-163・E08-116: 郊外の家の前は低い漆喰の塀に黒・濃い灰色の格子）。
// 透過（アルファ）の 1 枚の面に描く。横 128 px = 1 m（縦の桟 12.5 cm おき）、縦 128 px = 柵の高さ全体（上下に横の棒）。白で描き、色は頂点カラーで
export function makeGrilleTexture() {
  const S = 128;
  const [c, ctx] = canvas(S, S);
  ctx.clearRect(0, 0, S, S);
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 3, S, 7); // 上の横の棒
  ctx.fillRect(0, S - 12, S, 6); // 下の横の棒
  for (let x = 0; x < S; x += 16) ctx.fillRect(x + 6, 3, 4, S - 9); // 縦の桟
  for (let x = 0; x < S; x += 64) ctx.fillRect(x + 4, 0, 8, S); // 支柱（50 cm おきに太く）
  return toTexture(c);
}

// 瓦屋根（トゥールーズの丸瓦 = tuile canal）。u: 棟と平行（1.6 m で 1 周）, v: 勾配方向（2 m で 1 周）。
// 下向きの瓦（谷）と上向きの瓦（山）が交互に並び、瓦ごとに焼き色が違い、古い瓦は黒ずむ。色は頂点カラーで付ける
export function makeRoofTileTexture() {
  const W = 256, H = 256;
  const [c, ctx] = canvas(W, H);
  const rnd = mulberry32(5);
  ctx.fillStyle = '#7a645c';
  ctx.fillRect(0, 0, W, H);
  // 平均の明るさは 1 に近く（色は屋根の色 ROOF_TILE が決める。暗すぎると上から見た瓦の屋根が茶色く沈む）
  const tw = 32, th = 52; // 瓦 1 枚: 幅約 20 cm・長さ約 40 cm
  const tint = () => {
    const r = rnd();
    // 焼き色のばらつき: 明るい橙・濃い赤・黄土・黒ずみ
    const hue = r < 0.55 ? [1, 0.97, 0.93] : r < 0.75 ? [0.93, 0.84, 0.8] : r < 0.9 ? [1, 1, 0.86] : [0.72, 0.7, 0.68];
    const k = 0.88 + rnd() * 0.12;
    return hue.map((v) => Math.round(255 * v * k));
  };
  for (const cover of [false, true]) {
    for (let x = cover ? tw / 2 : 0; x < W + tw; x += tw) {
      for (let y = -th + ((x / tw) % 2) * (th / 2) * (cover ? 1 : 0); y < H + th; y += th * 0.8) {
        const [r, g, b] = tint();
        const w = cover ? tw * 0.62 : tw * 0.9;
        const x0 = x - w / 2;
        const grad = ctx.createLinearGradient(x0, 0, x0 + w, 0);
        // 丸みの陰影（山は中央が明るく、谷は中央が暗い）
        const dk = (k) => `rgb(${Math.round(r * k)},${Math.round(g * k)},${Math.round(b * k)})`;
        if (cover) {
          grad.addColorStop(0, dk(0.68));
          grad.addColorStop(0.45, dk(1));
          grad.addColorStop(1, dk(0.72));
        } else {
          grad.addColorStop(0, dk(0.95));
          grad.addColorStop(0.5, dk(0.8));
          grad.addColorStop(1, dk(0.95));
        }
        ctx.fillStyle = grad;
        for (const dx of [-W, 0, W]) for (const dy of [-H, 0, H]) ctx.fillRect(x0 + dx, y + dy, w, th);
        // 瓦の下端の影
        ctx.fillStyle = 'rgba(30,15,10,0.35)';
        for (const dx of [-W, 0, W]) for (const dy of [-H, 0, H]) ctx.fillRect(x0 + dx, y + dy + th - 3, w, 3);
      }
    }
  }
  // 地衣類・苔の斑点
  for (let i = 0; i < 260; i++) {
    ctx.fillStyle = rnd() < 0.6 ? 'rgba(60,55,45,0.25)' : 'rgba(230,220,170,0.25)';
    ctx.beginPath();
    ctx.arc(rnd() * W, rnd() * H, 1 + rnd() * 3, 0, Math.PI * 2);
    ctx.fill();
  }
  return toTexture(c);
}

export function makeNoiseTexture({ base, spots, size = 256, seed = 1, count = 4000, spotSize = 3, alpha = 0.25 }) {
  const [c, ctx] = canvas(size, size);
  const rnd = mulberry32(seed);
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, size, size);
  for (let i = 0; i < count; i++) {
    ctx.fillStyle = spots[Math.floor(rnd() * spots.length)];
    ctx.globalAlpha = alpha * rnd();
    const s = 1 + rnd() * spotSize;
    ctx.fillRect(rnd() * size, rnd() * size, s, s);
  }
  ctx.globalAlpha = 1;
  return toTexture(c);
}

// 石畳（歩行者天国・広場）: 旧市街の歩行者専用の通り（Rue Saint-Rome など）は、淡いベージュ〜灰色の石の板を
// 段ごとにずらして敷き詰めたもの。板は幅 40 cm・長さ 50〜90 cm、色は石ごとに少しずつ違い、目地は細く暗い（4 m で 1 周）
export function makePavingTexture() {
  const S = 512, ppm = S / 4;
  const [c, ctx] = canvas(S, S);
  const rnd = mulberry32(3);
  ctx.fillStyle = '#8f8676';
  ctx.fillRect(0, 0, S, S);
  const stones = ['#d9d1c2', '#cfc6b5', '#e0d8ca', '#c8bfae', '#d4cab6', '#bfb7a8', '#dcd6cc'];
  const row = 0.4 * ppm;
  for (let y = 0; y < S; y += row) {
    let x = -rnd() * 0.6 * ppm;
    while (x < S) {
      const len = (0.5 + rnd() * 0.4) * ppm;
      ctx.fillStyle = shade(stones[Math.floor(rnd() * stones.length)], 0.94 + rnd() * 0.1);
      ctx.fillRect(x + 1, y + 1, len - 2, row - 2);
      // 石の表面のざらつき・すり減り
      for (let k = 0; k < len / 2; k++) {
        ctx.fillStyle = rnd() < 0.5 ? 'rgba(90,80,65,0.12)' : 'rgba(255,255,250,0.14)';
        ctx.fillRect(x + rnd() * len, y + rnd() * row, 1 + rnd() * 2, 1 + rnd() * 2);
      }
      if (rnd() < 0.2) {
        ctx.fillStyle = 'rgba(60,50,40,0.10)';
        ctx.beginPath();
        ctx.ellipse(x + rnd() * len, y + rnd() * row, 4 + rnd() * 10, 3 + rnd() * 6, 0, 0, Math.PI * 2);
        ctx.fill();
      }
      x += len;
    }
  }
  wrapEdges(ctx, S);
  return toTexture(c);
}

// アスファルト（車道）: 細かい骨材の粒、補修の跡（色の違う四角）、細いひび割れ、タイヤの通り道のすり減り。4 m で 1 周
export function makeAsphaltTexture() {
  const S = 512;
  const [c, ctx] = canvas(S, S);
  const rnd = mulberry32(12);
  ctx.fillStyle = '#5f5b57';
  ctx.fillRect(0, 0, S, S);
  // 大きなムラ
  for (let i = 0; i < 30; i++) {
    const r = 30 + rnd() * 110, x = rnd() * S, y = rnd() * S;
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, rnd() < 0.5 ? 'rgba(30,30,32,0.18)' : 'rgba(150,148,145,0.12)');
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g;
    for (const dx of [-S, 0, S]) for (const dy of [-S, 0, S]) ctx.fillRect(x + dx - r, y + dy - r, r * 2, r * 2);
  }
  // 補修の跡
  for (let i = 0; i < 2; i++) {
    const w = 40 + rnd() * 100, h = 30 + rnd() * 70, x = rnd() * (S - w), y = rnd() * (S - h);
    ctx.fillStyle = rnd() < 0.6 ? 'rgba(25,25,28,0.14)' : 'rgba(130,128,124,0.12)';
    ctx.fillRect(x, y, w, h);
    ctx.strokeStyle = 'rgba(20,20,20,0.25)';
    ctx.lineWidth = 1;
    ctx.strokeRect(x, y, w, h);
  }
  // 骨材の粒
  for (let i = 0; i < S * S * 0.35; i++) {
    const v = rnd();
    ctx.fillStyle = v < 0.45 ? 'rgba(35,35,38,0.55)' : v < 0.9 ? 'rgba(120,118,115,0.5)' : 'rgba(185,180,172,0.7)';
    ctx.fillRect(rnd() * S, rnd() * S, 1, 1);
  }
  // ひび割れ
  ctx.strokeStyle = 'rgba(20,20,22,0.55)';
  ctx.lineWidth = 1;
  for (let i = 0; i < 9; i++) {
    let x = rnd() * S, y = rnd() * S;
    ctx.beginPath();
    ctx.moveTo(x, y);
    const a0 = rnd() * Math.PI * 2;
    for (let k = 0; k < 10; k++) {
      const a = a0 + (rnd() - 0.5) * 1.6;
      x += Math.cos(a) * (5 + rnd() * 12);
      y += Math.sin(a) * (5 + rnd() * 12);
      ctx.lineTo(x, y);
    }
    ctx.stroke();
  }
  wrapEdges(ctx, S);
  return toTexture(c);
}

// 歩道: 明るい灰色のアスファルト（トゥールーズの歩道に多い）に細かい粒。4 m で 1 周
export function makeSidewalkTexture() {
  const S = 512;
  const [c, ctx] = canvas(S, S);
  const rnd = mulberry32(13);
  ctx.fillStyle = '#8c8a86';
  ctx.fillRect(0, 0, S, S);
  for (let i = 0; i < 24; i++) {
    const r = 40 + rnd() * 120, x = rnd() * S, y = rnd() * S;
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, rnd() < 0.5 ? 'rgba(60,58,55,0.16)' : 'rgba(200,196,188,0.14)');
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g;
    for (const dx of [-S, 0, S]) for (const dy of [-S, 0, S]) ctx.fillRect(x + dx - r, y + dy - r, r * 2, r * 2);
  }
  for (let i = 0; i < S * S * 0.3; i++) {
    const v = rnd();
    ctx.fillStyle = v < 0.5 ? 'rgba(70,68,65,0.4)' : 'rgba(175,172,166,0.45)';
    ctx.fillRect(rnd() * S, rnd() * S, 1, 1);
  }
  // ガムのしみ
  for (let i = 0; i < 40; i++) {
    ctx.fillStyle = 'rgba(40,40,40,0.35)';
    ctx.beginPath();
    ctx.arc(rnd() * S, rnd() * S, 1.5 + rnd() * 2, 0, Math.PI * 2);
    ctx.fill();
  }
  wrapEdges(ctx, S);
  return toTexture(c);
}

// 石 1 個の表面: 花崗岩の細かい粒（明暗の点）と、上の縁の照り・下の縁の陰（丸みのある石の角）
// bevel: 石の縁の明暗（丸みのある小舗石・縁石）。磨いた平らな石の板では付けない
function stoneGrain(ctx, rnd, x, y, w, h, dots, alpha = 0.35, bevel = true) {
  for (let k = 0; k < dots; k++) {
    const v = rnd();
    ctx.fillStyle = v < 0.45 ? `rgba(40,34,34,${alpha})` : v < 0.9 ? `rgba(200,192,190,${alpha})` : `rgba(240,236,232,${alpha + 0.2})`;
    ctx.fillRect(x + rnd() * w, y + rnd() * h, 1 + (rnd() < 0.2 ? 1 : 0), 1);
  }
  if (!bevel) return;
  ctx.fillStyle = 'rgba(255,250,245,0.10)';
  ctx.fillRect(x, y, w, Math.max(1, h * 0.18));
  ctx.fillStyle = 'rgba(20,16,16,0.16)';
  ctx.fillRect(x, y + h * 0.78, w, h * 0.22);
}

// ガロンヌ川の丸い石（galets de Garonne）を敷き詰めた河岸の斜面（利用者の写真 NCM_0104・0138: 遊歩道から水際までの
// 灰色〜茶色がかった丸い川石の石畳）。長さ 12〜22 cm のだ円の石を、暗い砂の目地に隙間なく並べる。2 m で 1 周
export function makeGaletTexture() {
  const S = 512, ppm = S / 2;
  const [c, ctx] = canvas(S, S);
  const rnd = mulberry32(57);
  ctx.fillStyle = '#5c544b';
  ctx.fillRect(0, 0, S, S);
  const tones = ['#9a9085', '#a39a8e', '#8e857b', '#b0a596', '#968b7c', '#a8998a', '#8a8279', '#b4ab9f', '#9d9184'];
  // 行ごとに石を並べ、少しずらして詰める（端は反対の端へ回り込ませて、つなぎ目を見せない）
  const rows = 15, rowH = S / rows;
  for (let r = 0; r < rows; r++) {
    let x = rnd() * 20;
    while (x < S + 10) {
      const lw = (0.12 + rnd() * 0.1) * ppm, lh = rowH * (0.78 + rnd() * 0.22);
      const cx = x + lw / 2, cy = r * rowH + rowH / 2 + (rnd() - 0.5) * rowH * 0.18, ang = (rnd() - 0.5) * 0.5;
      const tone = tones[Math.floor(rnd() * tones.length)];
      for (const ox of [-S, 0, S]) {
        for (const oy of [-S, 0, S]) {
          ctx.save();
          ctx.translate(cx + ox, cy + oy);
          ctx.rotate(ang);
          // 影（目地の側）・石・上の明るいふくらみ
          ctx.fillStyle = 'rgba(30,26,22,0.45)';
          ctx.beginPath(); ctx.ellipse(1.5, 2, lw / 2, lh / 2, 0, 0, Math.PI * 2); ctx.fill();
          ctx.fillStyle = tone;
          ctx.beginPath(); ctx.ellipse(0, 0, lw / 2 - 1, lh / 2 - 1, 0, 0, Math.PI * 2); ctx.fill();
          ctx.fillStyle = 'rgba(255,250,240,0.16)';
          ctx.beginPath(); ctx.ellipse(-lw * 0.08, -lh * 0.12, lw * 0.3, lh * 0.26, 0, 0, Math.PI * 2); ctx.fill();
          ctx.restore();
        }
      }
      x += lw + 1 + rnd() * 2;
    }
  }
  return toTexture(c);
}

// 旧市街の小舗石（pavés）: 約 10 cm 角の灰色〜ふじ色がかった花崗岩（写真 #706c6d〜#8a8080、日陰 #5d5656）を、
// 通りを横切る浅い弧の列（segmental arcs、弦 1.28 m・高さ 12 cm）に並べたもの。目地は暗い砂。
// 通りに沿った UV（u = 横方向、v = 通りの向き）で貼り、2.56 m で 1 周
export function makeSettsTexture() {
  const S = 512, ppm = S / 2.56;
  const [c, ctx] = canvas(S, S);
  const rnd = mulberry32(21);
  ctx.fillStyle = '#4e4645';
  ctx.fillRect(0, 0, S, S);
  // 石は写真の日なたの色（#706c6d〜#8a8080、ふじ色・茶色がかった灰色 #7f675d）。日陰の青い空の光で冷たく見えすぎないよう少し暖かく
  const stones = ['#8a807d', '#928782', '#9a8f89', '#857c7a', '#968a84', '#7d7472', '#9d928c', '#8e8480', '#a2968f'];
  const P = S / 2, sag = 0.12 * ppm; // 弧の幅・高さ
  const rows = 26, rowH = S / rows;
  const arc = (x) => {
    const f = (((x % P) + P) % P) / P * 2 - 1;
    return sag * (1 - f * f);
  };
  for (let r = 0; r < rows; r++) {
    // 列の中の石の幅（8〜12 cm）。端で S にそろえて継ぎ目なく繰り返す
    const xs = [0];
    while (xs[xs.length - 1] < S - 0.13 * ppm) xs.push(xs[xs.length - 1] + (0.08 + rnd() * 0.045) * ppm);
    xs[xs.length - 1] = S;
    for (let k = 0; k + 1 < xs.length; k++) {
      const x0 = xs[k] + 1, x1 = xs[k + 1] - 1;
      const col = shadeSrgb(stones[Math.floor(rnd() * stones.length)], 0.9 + rnd() * 0.16);
      const steps = 4;
      for (const dy of [-S, 0, S]) {
        const y0 = r * rowH + dy;
        ctx.fillStyle = col;
        ctx.beginPath();
        for (let s = 0; s <= steps; s++) {
          const x = x0 + ((x1 - x0) * s) / steps;
          ctx.lineTo(x, y0 + arc(x) + 1.2);
        }
        for (let s = steps; s >= 0; s--) {
          const x = x0 + ((x1 - x0) * s) / steps;
          ctx.lineTo(x, y0 + arc(x) + rowH - 1.2);
        }
        ctx.closePath();
        ctx.fill();
      }
      const yc = r * rowH + arc((x0 + x1) / 2);
      for (const dy of [-S, 0, S]) stoneGrain(ctx, rnd, x0, yc + dy + 1, x1 - x0, rowH - 2, 14, 0.18);
    }
  }
  // 雨の跡・油じみのムラ
  for (let i = 0; i < 14; i++) {
    const r = 30 + rnd() * 90, x = rnd() * S, y = rnd() * S;
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, rnd() < 0.5 ? 'rgba(30,26,26,0.14)' : 'rgba(170,160,156,0.10)');
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g;
    for (const dx of [-S, 0, S]) for (const dy of [-S, 0, S]) ctx.fillRect(x + dx - r, y + dy - r, r * 2, r * 2);
  }
  return toTexture(c);
}

// 側溝（caniveau）: 少し大きな細長い花崗岩（約 12×25 cm）を通りに沿って 2 列に並べた帯。中央の継ぎ目に向かって
// 少しくぼむので、真ん中を暗く。u = 帯の幅（0〜1 で 0.32 m）、v = 通りの向き（2.56 m で 1 周）
export function makeGutterTexture() {
  const W = 64, H = 512, ppm = H / 2.56;
  const [c, ctx] = canvas(W, H);
  const rnd = mulberry32(22);
  ctx.fillStyle = '#4a4544';
  ctx.fillRect(0, 0, W, H);
  const stones = ['#86807e', '#8e8785', '#7f7978', '#958d8a', '#837c7b'];
  for (let col = 0; col < 2; col++) {
    const ys = [col ? -0.12 * ppm : 0];
    while (ys[ys.length - 1] < H - 0.3 * ppm) ys.push(ys[ys.length - 1] + (0.22 + rnd() * 0.08) * ppm);
    ys.push(H + ys[0]);
    for (let k = 0; k + 1 < ys.length; k++) {
      const x0 = col * 32 + 1, y0 = ys[k] + 1, h = ys[k + 1] - ys[k] - 2;
      ctx.fillStyle = shadeSrgb(stones[Math.floor(rnd() * stones.length)], 0.92 + rnd() * 0.14);
      for (const dy of [-H, 0, H]) ctx.fillRect(x0, y0 + dy, 30, h);
      for (const dy of [-H, 0, H]) stoneGrain(ctx, rnd, x0, y0 + dy, 30, h, 30, 0.25);
    }
  }
  const g = ctx.createLinearGradient(0, 0, W, 0);
  g.addColorStop(0, 'rgba(0,0,0,0)');
  g.addColorStop(0.5, 'rgba(10,8,8,0.18)');
  g.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, W, H);
  return toTexture(c);
}

// 歩道の石の板（Rue du Taur の改修後）: 約 60×30 cm のばら色がかったベージュの石（写真 #bcafa1）を、長い辺を
// 通りに沿わせて 1 列ごとに半分ずらして敷く。目地は細い。u = 横方向、v = 通りの向き（2.4 m で 1 周）
export function makeSlabTexture() {
  const S = 512, ppm = S / 2.4;
  const [c, ctx] = canvas(S, S);
  const rnd = mulberry32(23);
  ctx.fillStyle = '#9c8d80';
  ctx.fillRect(0, 0, S, S);
  // 磨いた石の板は 1 枚ごとの色の差が小さい（写真では遠目にほぼ一様なばら色のベージュ）
  const stones = ['#bcafa1', '#c0b2a4', '#b8ab9d', '#c4b6a9', '#baac9f', '#bfb2a6', '#b5a89b'];
  const cw = 0.3 * ppm, rh = 0.6 * ppm;
  for (let col = 0; col < S / cw; col++) {
    for (let r = -1; r < S / rh + 1; r++) {
      const x = col * cw, y = r * rh + (col % 2) * rh / 2;
      ctx.fillStyle = shadeSrgb(stones[Math.floor(rnd() * stones.length)], 0.97 + rnd() * 0.05);
      ctx.fillRect(x + 1, y + 1, cw - 2, rh - 2);
      stoneGrain(ctx, rnd, x + 1, y + 1, cw - 2, rh - 2, 60, 0.07, false);
      if (rnd() < 0.2) {
        ctx.fillStyle = 'rgba(70,58,50,0.07)';
        ctx.beginPath();
        ctx.ellipse(x + rnd() * cw, y + rnd() * rh, 5 + rnd() * 12, 4 + rnd() * 8, 0, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }
  return toTexture(c);
}

// キャピトル広場の舗装（利用者の写真 NCM_0097・NCM_0098・Street View）: 灰色〜ふじ色がかった花崗岩の小舗石（約 11 cm、
// 日なた #938c8b〜#95939a）をまっすぐな列に敷き、淡いばら色がかった石の帯（幅約 0.5 m、#b8aca6〜#c6b5b0）が斜めの
// 格子に走る。1 枚 8 m 四方（両方の対角線に帯。並べると約 5.7 m 間隔の斜めの格子になる）
export function makeCapitoleSquareTexture() {
  const S = 1024, ppm = S / 8;
  const [c, ctx] = canvas(S, S);
  const rnd = mulberry32(31);
  ctx.fillStyle = '#5e5859';
  ctx.fillRect(0, 0, S, S);
  const stones = ['#9a9392', '#a29b99', '#948d8d', '#a8a19f', '#9d9697', '#8f8889', '#a59d9b', '#999295'];
  const rowH = S / Math.round(8 / 0.11);
  for (let y = 0; y < S - 1; y += rowH) {
    let x = -rnd() * 0.1 * ppm;
    while (x < S) {
      const w = (0.09 + rnd() * 0.05) * ppm;
      ctx.fillStyle = shadeSrgb(stones[Math.floor(rnd() * stones.length)], 0.92 + rnd() * 0.14);
      for (const dx of [-S, 0, S]) ctx.fillRect(x + dx + 1, y + 1, w - 2, rowH - 2);
      x += w;
    }
  }
  // 斜めの淡い石の帯（約 0.6 m ごとに目地）
  const band = 0.5 * ppm, slab = 0.6 * ppm;
  const pale = ['#c4b8b1', '#c9bcb4', '#bfb3ad', '#ccc0b8', '#c2b5ae'];
  for (const dir of [1, -1]) {
    ctx.save();
    ctx.translate(S / 2, S / 2);
    ctx.rotate(dir * Math.PI / 4);
    const L = S * Math.SQRT2;
    for (const off of [0, -L / 2, L / 2]) {
      for (let t = -L / 2 - slab; t < L / 2 + slab; t += slab) {
        ctx.fillStyle = shadeSrgb(pale[Math.floor(rnd() * pale.length)], 0.96 + rnd() * 0.06);
        ctx.fillRect(t + 1, off - band / 2, slab - 2, band);
      }
    }
    ctx.restore();
  }
  // 雨の跡のムラ
  for (let i = 0; i < 18; i++) {
    const r = 40 + rnd() * 140, x = rnd() * S, y = rnd() * S;
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, rnd() < 0.5 ? 'rgba(40,36,38,0.10)' : 'rgba(200,192,190,0.08)');
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g;
    for (const dx of [-S, 0, S]) for (const dy of [-S, 0, S]) ctx.fillRect(x + dx - r, y + dy - r, r * 2, r * 2);
  }
  return toTexture(c);
}

// Rue d'Alsace-Lorraine の舗装（利用者の Street View）: 暗い灰色の花崗岩の細長い板（約 1.0 × 0.25 m、日陰 #6e6a6a・
// 日なた #807a78）を通りを横切る向きに並べ、ばら色の花崗岩（#9b877f〜#a07a6a、幅 0.25 m・長さ 3〜5 m）の横縞が
// 約 3 m ごとに互い違いに入る。u = 横方向、v = 通りの向き（6 m で 1 周）
export function makeAlsaceTexture() {
  const S = 1024, ppm = S / 6;
  const [c, ctx] = canvas(S, S);
  const rnd = mulberry32(37);
  ctx.fillStyle = '#4c4849';
  ctx.fillRect(0, 0, S, S);
  const greys = ['#8a8584', '#858080', '#8f8a88', '#807b7b', '#928c89', '#878282'];
  const pinks = ['#b09a90', '#ab9286', '#b4a095', '#a88c7f'];
  const rowH = 0.25 * ppm, rows = Math.round(S / rowH);
  // 横縞の段（6 m に 2 本、約 3 m おき）と、その段の中のばら色の区間（u の範囲、互い違い）
  const stripes = { 3: [0.05, 0.62], [rows / 2 + 1 | 0]: [0.4, 0.98] };
  for (let r = 0; r < rows; r++) {
    const y = r * rowH;
    let x = -rnd() * 0.5 * ppm;
    const st = stripes[r];
    while (x < S) {
      const w = (0.8 + rnd() * 0.4) * ppm;
      const mid = (x + w / 2) / S;
      const pink = st && mid > st[0] && mid < st[1];
      const col = shadeSrgb((pink ? pinks : greys)[Math.floor(rnd() * (pink ? pinks : greys).length)], 0.95 + rnd() * 0.08);
      for (const dx of [-S, 0, S]) {
        ctx.fillStyle = col; // stoneGrain が色を変えるので毎回
        ctx.fillRect(x + dx + 1.5, y + 1.5, w - 3, rowH - 3);
        stoneGrain(ctx, rnd, x + dx + 1.5, y + 1.5, w - 3, rowH - 3, 40, 0.1, false);
      }
      x += w;
    }
  }
  for (let i = 0; i < 16; i++) {
    const r = 50 + rnd() * 150, x = rnd() * S, y = rnd() * S;
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, rnd() < 0.5 ? 'rgba(30,28,30,0.10)' : 'rgba(190,184,182,0.07)');
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g;
    for (const dx of [-S, 0, S]) for (const dy of [-S, 0, S]) ctx.fillRect(x + dx - r, y + dy - r, r * 2, r * 2);
  }
  return toTexture(c);
}

// ポン・ヌフの歩道の淡い花崗岩の板（写真 10・11）: 1.2 × 0.6 m の板（u = 橋の向き、1 枚 2.4 m 四方）、細い目地
export function makeGraniteSlabTexture() {
  const S = 512, ppm = S / 2.4;
  const [c, ctx] = canvas(S, S);
  const rnd = mulberry32(29);
  ctx.fillStyle = '#a8a39a';
  ctx.fillRect(0, 0, S, S);
  const stones = ['#d8d2c6', '#d3cdc1', '#dcd6cb', '#cfc9bd', '#d6d0c3'];
  const sw = 1.2 * ppm, sh = 0.6 * ppm;
  for (let r = 0; r < S / sh; r++) {
    for (let k = -1; k < S / sw + 1; k++) {
      const x = k * sw + (r % 2) * sw / 2, y = r * sh;
      ctx.fillStyle = shadeSrgb(stones[Math.floor(rnd() * stones.length)], 0.97 + rnd() * 0.05);
      ctx.fillRect(x + 1.5, y + 1.5, sw - 3, sh - 3);
      stoneGrain(ctx, rnd, x + 1.5, y + 1.5, sw - 3, sh - 3, 220, 0.12, false);
    }
  }
  return toTexture(c);
}

// 切石積みの壁（橋台・石の岸壁）: 高さ 0.4〜0.5 m の段に長さ 0.6〜1.3 m の石を並べ、細い暗い目地（約 1.5 cm）と、石ごとの
// 小さな色の差・雨だれと地衣類の染み。色は頂点カラーで付けるので、ほぼ白で描く（横 6 m × 縦 4 m で 1 周）。
// レンガの模様を引き延ばすと、白い太い目地の丸太小屋のように見えていた
export const ASHLAR = { u: 6, v: 4 };
export function makeAshlarTexture() {
  const W = 1024, H = 640, px = W / ASHLAR.u, py = H / ASHLAR.v;
  const [c, ctx] = canvas(W, H);
  const rnd = mulberry32(41);
  ctx.fillStyle = '#a09a90';
  ctx.fillRect(0, 0, W, H);
  const stones = ['#ece8e0', '#e4dfd6', '#f1ede6', '#dcd6cb', '#e8e2d7', '#d6d0c6'];
  const rows = [0.45, 0.4, 0.5, 0.42, 0.45, 0.48, 0.4, 0.5, 0.4]; // 計 4 m
  let y = 0;
  for (const rh of rows) {
    const h = rh * py, xs = [];
    // 段ごとに縦目地をずらす。左右の端はつながるように、またぐ石は両側に描く
    let x = rnd() * 0.7;
    const x0 = x;
    while (x < x0 + ASHLAR.u - 0.55) {
      xs.push(x);
      x += 0.6 + rnd() * 0.7;
    }
    xs.push(x0 + ASHLAR.u);
    for (let k = 0; k + 1 < xs.length; k++) {
      const col = shadeSrgb(stones[Math.floor(rnd() * stones.length)], 0.96 + rnd() * 0.07);
      const w = (xs[k + 1] - xs[k]) * px, stain = rnd() < 0.3, dx = rnd(), dy = rnd(), seed = Math.floor(rnd() * 1e9);
      for (const off of [0, -W]) {
        const X = xs[k] * px + off;
        if (X >= W || X + w <= 0) continue;
        ctx.fillStyle = col;
        ctx.fillRect(X + 1.3, y + 1.2, w - 2.6, h - 2.4);
        stoneGrain(ctx, mulberry32(seed), X + 1.3, y + 1.2, w - 2.6, h - 2.4, 160, 0.12, true);
        if (stain) {
          ctx.fillStyle = 'rgba(92,86,74,0.10)';
          ctx.beginPath();
          ctx.ellipse(X + dx * w, y + dy * h, 14 + dx * 26, 6 + dy * 12, 0, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }
    y += h;
  }
  // 雨だれの縦の筋
  for (let k = 0; k < 26; k++) {
    const x = rnd() * W, w = 3 + rnd() * 10, h = (0.4 + rnd() * 1.6) * py, y0 = rnd() * H;
    ctx.fillStyle = 'rgba(80,76,68,0.06)';
    ctx.fillRect(x, y0, w, h);
    ctx.fillRect(x, y0 - H, w, h);
  }
  return toTexture(c);
}

// ガロンヌ川の堤の斜面のコンクリートの板（横 20 m × 縦 16 m で 1 周、v = 0 が足元。dykes.js の DYKE_TEX）。写真帖 N09-051・068・070・
// M09-042: 高さ 約 1.65 m の段に並ぶ長さ 約 5 m の板。足元の 2 段は白っぽい灰色、上は暖かいベージュ。2 段おきの横の目地に茶色い草の株
// （枯れ草と苔）が点々と並び、ほかの目地は細い線だけ。縦の目地は 2 段ごとに半分ずれる
export function makeDykeTexture() {
  const W = 1280, H = 1024, k = W / 20, ROW = 1.65;
  const [c, ctx] = canvas(W, H), rnd = mulberry32(83);
  ctx.fillStyle = '#d8cebd';
  ctx.fillRect(0, 0, W, H);
  const Y = (m) => H - m * k; // 足元からの高さ m → 画素
  for (let r = 0; r * ROW < 16; r++) {
    const y1 = Y(r * ROW), y0 = Y((r + 1) * ROW), off = (r >> 1) % 2 ? 2.5 : 0;
    for (let x = off - 5; x < 20; x += 5) {
      const t = rnd(), base = r < 2 ? ['#d5d4cb', '#cfcfc7', '#dad8ce'] : ['#dacfbe', '#d6cab8', '#ddd0c0', '#d3c9b9'];
      const col = shadeSrgb(base[Math.floor(t * base.length)], 0.97 + rnd() * 0.06), seed = Math.floor(rnd() * 1e9);
      for (const o of [0, 20]) { // 左右の端をまたぐ板は両側に
        ctx.save();
        ctx.beginPath();
        ctx.rect((x + o) * k, y0, 5 * k, y1 - y0);
        ctx.clip();
        ctx.fillStyle = col;
        ctx.fillRect((x + o) * k, y0, 5 * k, y1 - y0);
        const q = mulberry32(seed);
        for (let i = 0; i < 7; i++) { // 雨のしみ
          const w = (0.15 + q() * 0.7) * k, h = (0.3 + q() * 1.3) * k, X = (x + o + q() * 5) * k, g = ctx.createLinearGradient(0, y0, 0, y0 + h);
          g.addColorStop(0, `rgba(96,84,70,${0.05 + q() * 0.1})`);
          g.addColorStop(1, 'rgba(96,84,70,0)');
          ctx.fillStyle = g;
          ctx.fillRect(X, y0, w, h);
        }
        for (let i = 0; i < 1300; i++) {
          ctx.fillStyle = q() < 0.55 ? 'rgba(88,78,66,0.13)' : 'rgba(255,252,244,0.2)';
          ctx.fillRect((x + o + q() * 5) * k, y0 + q() * (y1 - y0), 1 + q() * 1.6, 1 + q());
        }
        ctx.restore();
      }
    }
    // 縦の目地
    ctx.fillStyle = 'rgba(92,80,66,0.5)';
    for (let x = off; x < 20; x += 5) ctx.fillRect(x * k - 1, y0, 2, y1 - y0);
  }
  // 横の目地と草の株
  for (let r = 1; r * ROW < 16; r++) {
    const y = Y(r * ROW), weedy = r % 2 === 0;
    ctx.fillStyle = weedy ? 'rgba(84,68,50,0.72)' : 'rgba(92,80,66,0.42)';
    ctx.fillRect(0, y - 1.5, W, weedy ? 3.5 : 2);
    for (let i = 0; i < (weedy ? 74 : 12); i++) {
      const x = rnd() * W, w = (0.06 + rnd() * rnd() * 0.42) * k, h = (0.05 + rnd() * 0.13) * k, green = rnd() < 0.3;
      for (const o of [0, -W, W]) {
        const q = mulberry32(i * 97 + r * 13);
        for (let j = 0; j < 9; j++) {
          ctx.fillStyle = green ? ['#66683d', '#575a34', '#74734a'][j % 3] : ['#5e4935', '#6f583f', '#4d3d2d'][j % 3];
          ctx.beginPath();
          ctx.ellipse(x + o + (q() - 0.5) * w * 2, y + (q() - 0.35) * h * 1.5, w * (0.18 + q() * 0.3), h * (0.25 + q() * 0.35), 0, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }
  }
  return toTexture(c);
}

// 縁石の花崗岩: 明るい灰色（写真 #8d817d〜#9c9a94）の長さ 0.8〜1.2 m の石を継ぎ目でつないだもの。
// u = 通りの向き（4 m で 1 周）、v = 縁石の天端と立ち上がり（0.5 m）
export function makeCurbTexture() {
  const W = 512, H = 64, ppm = W / 4;
  const [c, ctx] = canvas(W, H);
  const rnd = mulberry32(24);
  ctx.fillStyle = '#6a6562';
  ctx.fillRect(0, 0, W, H);
  const stones = ['#a39f99', '#9c958f', '#aaa59e', '#958c87', '#a19b94'];
  const xs = [0];
  while (xs[xs.length - 1] < W - 1.3 * ppm) xs.push(xs[xs.length - 1] + (0.8 + rnd() * 0.4) * ppm);
  xs.push(W);
  for (let k = 0; k + 1 < xs.length; k++) {
    ctx.fillStyle = shadeSrgb(stones[Math.floor(rnd() * stones.length)], 0.95 + rnd() * 0.1);
    ctx.fillRect(xs[k] + 1.5, 0, xs[k + 1] - xs[k] - 3, H);
    stoneGrain(ctx, rnd, xs[k] + 1.5, 0, xs[k + 1] - xs[k] - 3, H, 500, 0.22);
  }
  return toTexture(c);
}

// 道路・建物以外の地面（広場の端・中庭・空き地）: 明るい灰色の舗装と砂利が混ざった、細かい粒の面（6 m で 1 周）
export function makeGroundTexture() {
  const S = 512;
  const [c, ctx] = canvas(S, S);
  const rnd = mulberry32(15);
  ctx.fillStyle = '#9a948a';
  ctx.fillRect(0, 0, S, S);
  for (let i = 0; i < 40; i++) {
    const r = 30 + rnd() * 120, x = rnd() * S, y = rnd() * S;
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, rnd() < 0.5 ? 'rgba(90,82,70,0.16)' : 'rgba(200,192,176,0.16)');
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g;
    for (const dx of [-S, 0, S]) for (const dy of [-S, 0, S]) ctx.fillRect(x + dx - r, y + dy - r, r * 2, r * 2);
  }
  for (let i = 0; i < S * S * 0.3; i++) {
    const v = rnd();
    ctx.fillStyle = v < 0.5 ? 'rgba(80,74,64,0.35)' : 'rgba(190,184,172,0.4)';
    ctx.fillRect(rnd() * S, rnd() * S, 1 + (rnd() < 0.1 ? 1 : 0), 1);
  }
  wrapEdges(ctx, S);
  return toTexture(c);
}

// 繰り返しの継ぎ目を目立たなくする: 端の数ピクセルを反対側と混ぜる
function wrapEdges(ctx, S) {
  const n = 6;
  const img = ctx.getImageData(0, 0, S, S);
  const d = img.data;
  const mix = (i, j, t) => {
    for (let k = 0; k < 3; k++) {
      const a = d[i + k], b = d[j + k];
      d[i + k] = a * (1 - t) + b * t;
    }
  };
  for (let y = 0; y < S; y++) for (let k = 0; k < n; k++) {
    const t = 0.5 * (1 - k / n);
    mix((y * S + k) * 4, (y * S + S - 1 - k) * 4, t);
    mix((y * S + S - 1 - k) * 4, (y * S + k) * 4, t);
  }
  for (let x = 0; x < S; x++) for (let k = 0; k < n; k++) {
    const t = 0.5 * (1 - k / n);
    mix((k * S + x) * 4, ((S - 1 - k) * S + x) * 4, t);
    mix(((S - 1 - k) * S + x) * 4, (k * S + x) * 4, t);
  }
  ctx.putImageData(img, 0, 0);
}

// 水面の法線マップ（スクロールさせて波に見せる。1 枚 = 約 6 m）。さざ波の高さを、向きのそろった（風下へ ±70°）
// 多数の正弦波の和で作る。波長が短いほど小さく（波のスペクトル）、波数は整数で継ぎ目なく繰り返す
export function makeWaterNormalTexture() {
  const S = 256;
  const [c, ctx] = canvas(S, S);
  const img = ctx.createImageData(S, S);
  const rnd = mulberry32(9);
  const waves = [];
  for (let i = 0; i < 40; i++) {
    const k = 2 + Math.pow(rnd(), 1.4) * 14; // 1 枚あたりの波の数
    const ang = 0.35 + (rnd() - 0.5) * 2.4;
    const kx = Math.round(Math.cos(ang) * k), kz = Math.round(Math.sin(ang) * k);
    if (!kx && !kz) continue;
    waves.push({ kx, kz, ph: rnd() * Math.PI * 2, a: (0.6 + rnd() * 0.8) / Math.pow(Math.hypot(kx, kz), 1.25) });
  }
  const gx = new Float32Array(S * S), gz = new Float32Array(S * S);
  let max = 0;
  for (let y = 0; y < S; y++) {
    for (let x = 0; x < S; x++) {
      let dx = 0, dz = 0;
      for (const w of waves) {
        const d = -Math.sin(((w.kx * x + w.kz * y) / S) * Math.PI * 2 + w.ph) * w.a;
        dx += d * w.kx;
        dz += d * w.kz;
      }
      gx[y * S + x] = dx;
      gz[y * S + x] = dz;
      max = Math.max(max, Math.abs(dx), Math.abs(dz));
    }
  }
  const k = 0.9 / max;
  for (let i = 0; i < S * S; i++) {
    const nx = -gx[i] * k, nz = -gz[i] * k;
    const l = Math.hypot(nx, nz, 1);
    img.data[i * 4] = 128 + (nx / l) * 127;
    img.data[i * 4 + 1] = 128 + (nz / l) * 127;
    img.data[i * 4 + 2] = 128 + (1 / l) * 127;
    img.data[i * 4 + 3] = 255;
  }
  ctx.putImageData(img, 0, 0);
  return toTexture(c, { srgb: false });
}

// プラタナスのまだらな樹皮（運河沿いの写真: クリーム色 #d6cdb0・オリーブ色 #8a866e・茶色がはがれたうろこ状に混ざる）。
// 木の幹の 1 周 × 約 1 m で 1 枚。プラタナス以外の木は、暗い灰褐色を掛けて使う
export function makeBarkTexture() {
  const S = 256;
  const [c, ctx] = canvas(S, S);
  const rnd = mulberry32(31);
  ctx.fillStyle = '#8c876c';
  ctx.fillRect(0, 0, S, S);
  const colors = ['#d4cbad', '#c9c29f', '#a6a283', '#7d7a58', '#958262', '#b8b394', '#6f6c50'];
  for (let i = 0; i < 70; i++) {
    const cx = rnd() * S, cy = rnd() * S;
    const rx = 10 + rnd() * 34, ry = 8 + rnd() * 26;
    const col = colors[Math.floor(rnd() * colors.length)];
    const pts = [];
    for (let k = 0; k < 9; k++) {
      const a = (k / 9) * Math.PI * 2, f = 0.6 + rnd() * 0.5;
      pts.push([Math.cos(a) * rx * f, Math.sin(a) * ry * f]);
    }
    for (const dx of [-S, 0, S]) {
      for (const dy of [-S, 0, S]) {
        ctx.beginPath();
        pts.forEach(([px, py], k) => (k ? ctx.lineTo(cx + dx + px, cy + dy + py) : ctx.moveTo(cx + dx + px, cy + dy + py)));
        ctx.closePath();
        ctx.fillStyle = col;
        ctx.fill();
        ctx.strokeStyle = 'rgba(60,55,40,0.35)';
        ctx.lineWidth = 1;
        ctx.stroke();
      }
    }
  }
  for (let i = 0; i < S * S * 0.25; i++) {
    ctx.fillStyle = rnd() < 0.5 ? 'rgba(40,36,25,0.18)' : 'rgba(255,250,230,0.14)';
    ctx.fillRect(rnd() * S, rnd() * S, 1, 1 + (rnd() < 0.3 ? 1 : 0));
  }
  return toTexture(c);
}

// 壁際の地面の陰の濃さ（alphaMap。v = 0 が壁際で濃く、v = 1 で消える）
export function makeContactTexture() {
  const H = 64;
  const [c, ctx] = canvas(4, H);
  for (let y = 0; y < H; y++) {
    const v = 1 - (y + 0.5) / H; // 画像は上下が反転して貼られる（v = 0 が画像の下端）
    const a = 0.42 * Math.pow(1 - v, 1.8);
    const g = Math.round(a * 255);
    ctx.fillStyle = `rgb(${g},${g},${g})`;
    ctx.fillRect(0, y, 4, 1);
  }
  const t = toTexture(c, { repeat: false, srgb: false, anisotropy: 1 });
  t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping;
  return t;
}

// 軒の génoise（roofdetail.js）: 横 1 m に丸瓦の端が 6 枚、縦 1 枚が 1 段分。白〜クリームの漆喰に山形（∩）に伏せた
// 丸瓦の端が並び（素焼きの縁と、奥の陰）、下の帯は段の下面の漆喰（縦に繰り返すと段が交互に見える）
export function makeGenoiseTexture() {
  const W = 256, H = 64;
  const [c, ctx] = canvas(W, H);
  const rnd = mulberry32(23);
  ctx.fillStyle = '#efe8da';
  ctx.fillRect(0, 0, W, H);
  // 漆喰の汚れ・ざらつき
  for (let i = 0; i < 500; i++) {
    ctx.fillStyle = rnd() < 0.5 ? 'rgba(120,105,85,0.10)' : 'rgba(255,255,250,0.25)';
    ctx.fillRect(rnd() * W, rnd() * H, 1 + rnd() * 3, 1 + rnd() * 2);
  }
  const n = 6, tw = W / n, base = 50; // 瓦の端の下端（キャンバスの y）。その下は目地
  for (let i = 0; i < n; i++) {
    const cx = (i + 0.5) * tw;
    const r = 150 + rnd() * 40, g = 80 + rnd() * 30, b = 55 + rnd() * 20;
    const rx = tw * 0.42, ry = 40;
    // 素焼きの瓦の縁（外側の半楕円）
    ctx.fillStyle = `rgb(${r | 0},${g | 0},${b | 0})`;
    ctx.beginPath();
    ctx.ellipse(cx, base, rx, ry, 0, Math.PI, 0);
    ctx.fill();
    // 奥の空洞（陰。漆喰で半ば埋まっている）
    ctx.fillStyle = 'rgb(104,74,58)';
    ctx.beginPath();
    ctx.ellipse(cx, base, rx * 0.6, ry * 0.62, 0, Math.PI, 0);
    ctx.fill();
    // 上の縁の光
    ctx.strokeStyle = 'rgba(255,215,180,0.35)';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.ellipse(cx, base, rx - 1, ry - 1, 0, Math.PI * 1.15, Math.PI * 1.85);
    ctx.stroke();
  }
  // 瓦の下の目地と、段の下面の漆喰（少し陰になる）
  ctx.fillStyle = '#e6decd';
  ctx.fillRect(0, base, W, 4);
  ctx.fillStyle = '#ddd4c2';
  ctx.fillRect(0, base + 4, W, H - base - 4);
  return toTexture(c);
}

// 路面の標示のアトラス（白、透明の地）: 横に 8 つの升（各 128×256 px、下 = 手前、上 = 進む向き）。
// 0 自転車（人の乗った自転車を横から）、1 直進の矢印、2「BUS」、3「30」、4「20」、5 白（線）。markings.js の CELL と同じ順
export function makeMarkingTexture() {
  const CW = 128, H = 256;
  const [c, ctx] = canvas(CW * 8, H);
  ctx.fillStyle = '#ffffff';
  ctx.strokeStyle = '#ffffff';
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  // 0: 自転車（前輪が上。車輪 2 つ・三角の車体・ハンドル・サドル・乗る人）
  {
    const x0 = 0, cx = x0 + CW / 2;
    ctx.lineWidth = 9;
    for (const y of [52, 204]) {
      ctx.beginPath();
      ctx.ellipse(cx, y, 34, 40, 0, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.lineWidth = 8;
    ctx.beginPath();
    ctx.moveTo(cx, 204); // 後輪の軸
    ctx.lineTo(cx - 6, 132); // ペダル
    ctx.lineTo(cx + 4, 92); // ハンドルの下
    ctx.lineTo(cx, 52); // 前輪の軸
    ctx.moveTo(cx - 6, 132);
    ctx.lineTo(cx + 10, 168); // サドルの下
    ctx.lineTo(cx, 204);
    ctx.moveTo(cx + 10, 168);
    ctx.lineTo(cx + 4, 92);
    ctx.stroke();
    // 乗る人（頭・胴・腕）
    ctx.beginPath();
    ctx.arc(cx + 30, 104, 13, 0, Math.PI * 2);
    ctx.fill();
    ctx.lineWidth = 11;
    ctx.beginPath();
    ctx.moveTo(cx + 14, 168);
    ctx.lineTo(cx + 26, 122);
    ctx.lineTo(cx + 8, 92);
    ctx.moveTo(cx + 14, 168);
    ctx.lineTo(cx - 4, 136);
    ctx.stroke();
  }
  // 1: 直進の矢印
  {
    const cx = CW + CW / 2;
    ctx.beginPath();
    ctx.moveTo(cx, 6);
    ctx.lineTo(cx + 50, 92);
    ctx.lineTo(cx + 16, 92);
    ctx.lineTo(cx + 16, 250);
    ctx.lineTo(cx - 16, 250);
    ctx.lineTo(cx - 16, 92);
    ctx.lineTo(cx - 50, 92);
    ctx.closePath();
    ctx.fill();
  }
  // 2〜4: 文字（道の向きに引き伸ばした太い字）
  const text = (k, str, size, sy) => {
    ctx.save();
    ctx.translate(k * CW + CW / 2, H / 2);
    ctx.scale(1, sy);
    ctx.font = `bold ${size}px sans-serif`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(str, 0, 2);
    ctx.restore();
  };
  text(2, 'BUS', 44, 4);
  text(3, '30', 66, 2.8);
  text(4, '20', 66, 2.8);
  // 5: 白（線）
  ctx.fillRect(5 * CW, 0, CW, H);
  const t = toTexture(c, { repeat: false, anisotropy: 4 });
  t.generateMipmaps = true;
  return t;
}

// Pont Saint-Pierre の車道の絵（航空写真・写真帖 K09-107〜123。2026 年 5 月は色あせて、淡い青緑の地に黄土・赤茶・紫が薄く残る）:
// 横 41 m（1 くり返し）× 縦 6.1 m。左が南西、上が下流の側。黄土の大波、紫と赤茶の縦の波、紫の渦、白い細い波線としずく
export function makeMuralTexture() {
  const W = 1024, H = 160, kx = W / 1025, ky = H / 152;
  const [c, ctx] = canvas(W, H);
  const OCHRE = '#ab9680', RUST = '#a38a80', PURPLE = '#87828f', LINE = '#acb1ab';
  ctx.fillStyle = '#8b9896';
  ctx.fillRect(0, 0, W, H);
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  // 絵は 25 px/m の座標（1025 × 152）で描く。左右の端をまたぐ形は 2 度描く
  const both = (fn) => {
    for (const dx of [-1025, 0, 1025]) {
      ctx.save();
      ctx.scale(kx, ky);
      ctx.translate(dx, 0);
      fn();
      ctx.restore();
    }
  };
  const wave = (x, amp, phase, w, color, edge = 5) => both(() => {
    ctx.beginPath();
    for (let y = -8; y <= 160; y += 6) {
      const px = x + amp * Math.sin((y / 152) * Math.PI * 2 + phase);
      if (y < 0) ctx.moveTo(px, y);
      else ctx.lineTo(px, y);
    }
    if (edge) {
      ctx.strokeStyle = LINE;
      ctx.lineWidth = w + edge * 2;
      ctx.stroke();
    }
    ctx.strokeStyle = color;
    ctx.lineWidth = w;
    ctx.stroke();
  });
  // 白い細い波線
  for (const [x, p] of [[238, 0.4], [276, 1.2], [500, 2.4], [772, 0.2], [822, 1], [968, 2.2]]) wave(x, 9, p, 5, LINE, 0);
  // 黄土の大波（左の端はまっすぐ）
  both(() => {
    ctx.beginPath();
    ctx.moveTo(0, -6);
    ctx.lineTo(72, -6);
    ctx.bezierCurveTo(52, 40, 55, 98, 95, 108);
    ctx.bezierCurveTo(132, 114, 142, 80, 116, 74);
    ctx.bezierCurveTo(100, 66, 112, 46, 140, 42);
    ctx.bezierCurveTo(188, 38, 218, 86, 182, 158);
    ctx.lineTo(0, 158);
    ctx.closePath();
    ctx.fillStyle = OCHRE;
    ctx.fill();
    ctx.strokeStyle = LINE;
    ctx.lineWidth = 5;
    ctx.stroke();
  });
  wave(330, 18, 2.6, 34, PURPLE);
  wave(446, 14, 3.4, 26, RUST);
  // 紫の渦
  both(() => {
    ctx.beginPath();
    ctx.moveTo(540, 160);
    ctx.bezierCurveTo(578, 110, 522, 78, 560, 38);
    ctx.bezierCurveTo(592, 2, 656, 14, 662, 58);
    ctx.bezierCurveTo(664, 94, 626, 104, 616, 82);
    ctx.strokeStyle = LINE;
    ctx.lineWidth = 46;
    ctx.stroke();
    ctx.strokeStyle = PURPLE;
    ctx.lineWidth = 36;
    ctx.stroke();
  });
  wave(712, 15, 4.9, 40, OCHRE);
  wave(908, 13, 0.6, 44, RUST);
  // 白いしずく
  both(() => {
    ctx.fillStyle = LINE;
    for (const [x, y] of [[385, 112], [806, 36]]) {
      ctx.beginPath();
      ctx.ellipse(x, y, 13, 21, 0, 0, Math.PI * 2);
      ctx.fill();
    }
  });
  // 擦り切れて下のアスファルトが見える所
  const rnd = mulberry32(77);
  for (let i = 0; i < 2600; i++) {
    const x = rnd() * W, y = rnd() * H, r = 0.6 + rnd() * rnd() * 7;
    ctx.fillStyle = `rgba(104,101,103,${(0.05 + rnd() * 0.22).toFixed(3)})`;
    ctx.beginPath();
    ctx.ellipse(x, y, r * 1.6, r, rnd() * 3, 0, Math.PI * 2);
    ctx.fill();
  }
  const t = toTexture(c, { repeat: true, anisotropy: 8 });
  t.wrapT = THREE.ClampToEdgeWrapping;
  return t;
}

export function makeTextures() {
  const facades = makeFacadeAtlases();
  return {
    upper: facades.upper,
    shopfront: facades.ground,
    capitole: makeCapitoleTexture(),
    tower: makeTowerTexture(),
    monument: makeMonumentTexture(), // 名所の専用モデル（monuments.js）
    church: makeChurchTexture(),
    plain: makePlainWallTexture(),
    enclosureBrick: makeEnclosureTexture('brick'),
    enclosureRender: makeEnclosureTexture('render'),
    enclosureConcrete: makeEnclosureTexture('concrete'),
    hedge: makeHedgeTexture(),
    grille: makeGrilleTexture(),
    roof: makeRoofTileTexture(),
    genoise: makeGenoiseTexture(),
    flatRoof: makeNoiseTexture({ base: '#ffffff', spots: ['#777', '#999', '#555'], seed: 4, count: 3000, alpha: 0.3 }),
    asphalt: makeAsphaltTexture(),
    sidewalk: makeSidewalkTexture(),
    paving: makePavingTexture(),
    setts: makeSettsTexture(),
    galets: makeGaletTexture(),
    gutter: makeGutterTexture(),
    slabs: makeSlabTexture(),
    curb: makeCurbTexture(),
    grass: makeNoiseTexture({ base: '#6f8f45', spots: ['#5a7a35', '#86a356', '#4f6e2e', '#93a85e'], seed: 14, count: 9000, spotSize: 4, alpha: 0.6 }),
    ground: makeGroundTexture(),
    gravel: makeNoiseTexture({ base: '#c9b999', spots: ['#b5a585', '#ddd0b2', '#a39373'], seed: 16, count: 9000, spotSize: 2, alpha: 0.6 }),
    waterNormal: makeWaterNormalTexture(),
    contact: makeContactTexture(),
    marks: makeMarkingTexture(),
    mural: makeMuralTexture(),
    granite: makeGraniteSlabTexture(),
    ashlar: makeAshlarTexture(),
    dyke: makeDykeTexture(),
    capitoleSquare: makeCapitoleSquareTexture(),
    alsace: makeAlsaceTexture(),
  };
}
