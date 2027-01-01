"""地面の網を軽くする: 高さが e（m）より変わらない所の三角形をまとめる。タイルの境目の点は動かさない（となりとすき間を作らない）。meshoptimizer（MIT）を使う: pip install meshoptimizer"""
import ctypes as C, glob, os, numpy as np, importlib.util
_so = glob.glob(os.path.join(os.path.dirname(importlib.util.find_spec('meshoptimizer').origin), '_meshoptimizer*.so'))[0]; L = C.CDLL(_so); Z = C.c_size_t; PV = C.c_void_p
S_ = L.meshopt_simplifyWithAttributes; S_.restype = Z; S_.argtypes = [PV, PV, Z, PV, Z, Z, PV, Z, PV, Z, PV, Z, C.c_float, C.c_uint, PV]; O_ = L.meshopt_optimizeVertexCache; O_.restype = None; O_.argtypes = [PV, PV, Z, Z]; ABSOLU = 1 << 2

def simplifie(P, I, e, TS=12500):
    """P (n,3) cm の整数 [x, 高さ, -y], I 番号の列 → (P, I)。描く順に並べ直す（番号の列がよくちぢむ）"""
    U, inv = np.unique(np.asarray(P, np.int64), axis=0, return_inverse=True); T = inv.ravel()[np.asarray(I, np.int64).ravel()].reshape(-1, 3); T = T[(T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 0] != T[:, 2])]
    I = np.ascontiguousarray(T.ravel(), np.uint32); V = np.ascontiguousarray(U / 100., np.float32); b = lambda v, k: np.abs(v - k) < 2; lock = (b(U[:, 0], 0) | b(U[:, 0], TS) | b(U[:, 2], 0) | b(U[:, 2], -TS)).astype(np.uint8)
    d = np.zeros_like(I); at = np.zeros((len(V), 1), np.float32); w = np.zeros(1, np.float32)
    n = S_(d.ctypes.data, I.ctypes.data, len(I), V.ctypes.data, len(V), 12, at.ctypes.data, 4, w.ctypes.data, 1, lock.ctypes.data, 0, e, ABSOLU, None) if e else len(I); d = d[:n].copy() if e else I
    o = np.zeros_like(d); O_(o.ctypes.data, d.ctypes.data, len(d), len(V)); _, f = np.unique(o, return_index=True); q = o[np.sort(f)]; r = np.zeros(len(V), np.int64); r[q] = np.arange(len(q)); return U[q], r[o]
