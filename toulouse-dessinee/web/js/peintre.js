// 裏方: 模様を描く（画面を止めない）
import { paint } from './motifs.js';
onmessage = () => { const [a, b] = paint(); postMessage([a, b], [a.buffer, b.buffer]); };
