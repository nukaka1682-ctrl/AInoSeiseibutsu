// 記録の保存。使えない場所（localStorage がない）では、開いている間だけ覚える
const K = 'toulouse-reelle-1'; let mem = null;
export const D = (() => { let d = {}; try { d = JSON.parse(localStorage.getItem(K) || '{}'); } catch { d = {}; } return { set: {}, seen: {}, vio: {}, best: {}, dist: 0, time: 0, top: 0, climb: 0, ph: 0, ...d }; })();
let t = 0; export function save(now) { clearTimeout(t); const f = () => { try { localStorage.setItem(K, JSON.stringify(D)); } catch { mem = D; } }; now ? f() : t = setTimeout(f, 400); }
