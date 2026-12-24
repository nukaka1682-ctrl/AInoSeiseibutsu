"""地面の絵の仕上げ。どの写真にも写りこみ（影のふち、木もれ日、車の下、いす、レンズの光）があり、1 枚だけを信じると路面がしみだらけになる。
そこで、撮った日や時刻のちがう写真（5 cm 航空写真・20 cm 航空写真・撮影車・ほかの 360° 写真）で一致する模様（白線・横断歩道・ふた・継ぎ目）だけをくっきり残し、
一致しない模様は、その舗装の色になじませる。
  evidence(...) : それぞれの写真の「まわりの路面との差」と、確かさ（25 cm の格子）
  quiet(im, ...) : 4096² の絵を仕上げる"""
import numpy as np, cv2
RL = .25

def gb(a, s):
    if s <= 6: return cv2.GaussianBlur(a, (0, 0), s)
    k = 2
    while s / k > 6: k *= 2
    h, w = a.shape[:2]; H, W = -(-h // k) * k, -(-w // k) * k; b = cv2.copyMakeBorder(a, 0, H - h, 0, W - w, cv2.BORDER_REPLICATE); b = cv2.GaussianBlur(cv2.resize(b, (W // k, H // k), interpolation=cv2.INTER_AREA), (0, 0), s / k); return cv2.resize(b, (W, H), interpolation=cv2.INTER_LINEAR)[:h, :w]
def nb(I, m, s): w = np.maximum(gb(m, s), 1e-9); return gb(I * (m[..., None] if I.ndim == 3 else m), s) / (w[..., None] if I.ndim == 3 else w)
st = lambda x, a, b: (lambda t: t * t * (3 - 2 * t))(np.clip((x - a) / (b - a), 0, 1))

def split(L):
    """対数の BGR → [明るさ, 赤 − 緑, 青 − 緑]"""
    return np.stack([L.mean(-1), L[..., 2] - L[..., 1], L[..., 0] - L[..., 1]], -1).astype(np.float32)
def join(Q):
    """split の逆"""
    y, r, b = Q[..., 0], Q[..., 1], Q[..., 2]; g = y - (r + b) / 3; return np.stack([g + b, g, g + r], -1)

def floor_(Q, w, K, s=1.2 / RL, it=4):
    """路面そのものの色: 白線や影のふちを除いた、まわり（同じ種類の舗装）の色。Q: split した絵、w: 確かさ、K: 種類の図"""
    o = np.zeros_like(Q); t = np.zeros(K.shape, np.float32)
    for k in np.unique(K):
        m = (K == k).astype(np.float32); a = w * m + 1e-4 * m
        if m.sum() < 8: continue
        b = nb(Q, a + 1e-9, s)
        for _ in range(it): d = Q - b; q = a / (1 + (np.maximum(d[..., 0], 0) / .06) ** 2 + (np.maximum(-d[..., 0], 0) / .13) ** 2 + (np.abs(d[..., 1:]).max(-1) / .08) ** 2) ** 1.5; b = nb(Q, q + 1e-9, s)
        o += b * m[..., None]
    return o

def evidence(S, K):
    """S: [(絵 (対数 BGR, N,N,3), 確かさ (N,N))…] → [(まわりとの差 (float16), 確かさ (float16), 路面そのものの色 (float16))…]"""
    R = []
    for L, w in S:
        Q = split(np.nan_to_num(L)); b = floor_(Q, w, K); R.append(((Q - b).astype(np.float16), w.astype(np.float16), b.astype(np.float16)))
    return R

def tidy(cl, ft):
    """種類の図の、細かい島を消す"""
    k = cv2.medianBlur(cl.astype(np.uint8), 5); k = np.where(k == 0, cl, k).astype(np.uint8)
    for c in (1, 2):
        n, lb, s, _ = cv2.connectedComponentsWithStats((k == c).astype(np.uint8), connectivity=4); sm = s[:, 4] * RL * RL < 2.5; sm[0] = False; k[sm[lb]] = 3 - c
    return k

def quiet(im, cl, ft, ev, sun, src, eu, ref=None, dbg=None):
    """im: 4096² の BGR、cl: 種類（1 車道 2 歩道 3 土）、ft: 建物、ev: evidence の結果（5 cm, 20 cm, 撮影車, ほかの 360° の順。im と同じ範囲に切ったもの）、
    sun: [5 cm, 20 cm] の航空写真に、まちがいなく日なたの路面が写っている度合い（0..1）、src: どの写真を貼ったか（ev の番号、4 は写し取った所）、eu: 貼った写真が影のふち・木もれ日にかかっている度合い、
    ref: 路面の色の見当（LiDAR の反射が近い所どうしで広げた、大きな濃淡。対数 BGR）"""
    NH = im.shape[0]; n = cl.shape[0]; K = tidy(cl, ft); K = np.where(ft, 9, K).astype(np.uint8); Qo = split(np.log(cv2.resize(im, (n, n), interpolation=cv2.INTER_AREA).astype(np.float32) + 6)); pv = (K >= 1) & (K <= 3)
    B = floor_(Qo, np.ones((n, n), np.float32), K); T = Qo - B; tol = np.float32([.05, .035, .035]); sg = np.float32([.10, .06, .06]); A = np.zeros((n, n), np.float32); W = np.full((n, n), 1e-3, np.float32); WI = np.zeros((n, n), np.float32); PE = np.zeros((n, n), np.float32); el = np.ones((3, 3), np.uint8); eu = eu.astype(np.float32)
    y_ = cv2.GaussianBlur(np.log(im.astype(np.float32) + 6).mean(-1), (0, 0), .9); tm = cv2.resize(cv2.dilate(y_, np.ones((5, 5), np.uint8)), (n, n), interpolation=cv2.INTER_NEAREST) - B[..., 0]; del y_                        # tm: 細い線の明るさ
    # ほかの写真の、同じ所（25 cm のずれまで許す）の模様の幅に T を収める。貼った写真そのものは証拠にしない（影や写りこみもいっしょに写っているから）
    # 白い標示らしいものは、同じか新しい写真に写っていないときだけ消す（5 cm 写真 < 20 cm 写真 < ほかの 360° < 撮影車 の順に新しい）
    age = np.uint8([0, 1, 3, 2, 0])[src]; white = st(T[..., 0], .10, .20) * (1 - st(np.maximum(T[..., 2], -T[..., 1]), .05, .10)); Tc = np.zeros_like(T); AG = [0, 1, 3, 2]; EX = [.5, 1., .3, .5]; dl_ = np.float32([.018, .009, .009])
    for i, (d, w, _) in enumerate(ev):
        d, w = d.astype(np.float32), w.astype(np.float32) * (src != i); w = w * np.where(age > AG[i], 1 - .9 * white, 1); hi, lo = cv2.dilate(d, el), cv2.erode(d, el); hi, lo = hi + dl_ + EX[i] * np.maximum(hi, 0), lo - dl_ + EX[i] * np.minimum(lo, 0); c = np.clip(T, lo, hi); e = np.abs(T - c) / sg; A += w * np.exp(-(e * e).sum(-1)); Tc += w[..., None] * c; WI += w; PE = np.maximum(PE, st(hi[..., 0], .05, .11) * np.clip(w / .3, 0, 1))
    W = np.maximum(WI, 1e-3); A /= W; Tc /= W[..., None]; c = np.clip(WI / .6, 0, 1); ch = np.abs(T[..., 1:]).max(-1); mk = st(T[..., 0], .16, .28) * (1 - st(np.maximum(T[..., 2], -T[..., 1]), .05, .10)) * (1 - eu) * (src != 4) * (1 - c * (1 - st(A, .3, .6)))
    mk = mk * (1 - cv2.dilate(cv2.morphologyEx((T[..., 0] > .12).astype(np.uint8), cv2.MORPH_OPEN, cv2.getStructuringElement(2, (5, 5))), el)); g = c * st(A, .45, .80); m_ = np.minimum(1, 1.25 * cv2.GaussianBlur(cv2.dilate(mk.astype(np.float32), el), (0, 0), .7)); g = np.maximum(cv2.GaussianBlur(g.astype(np.float32), (0, 0), .8), m_)      # g: この模様は本物か（ほかの証拠がない所は、はっきりした白・黄の細い標示だけ。1 m より太いものは日よけなど）
    mark = np.maximum(st(np.maximum(tm * .8, np.abs(Tc[..., 1:]).max(-1) * 1.3), .08, .17) * np.maximum(PE, st(np.abs(Tc[..., 1:]).max(-1), .06, .12)) * g, cv2.dilate(mk.astype(np.float32), el)); kf = cv2.GaussianBlur(cv2.dilate(mark.astype(np.float32), el), (0, 0), .8)                           # kf: 25 cm より細かい模様を、そのまま残す度合い
    rough = cv2.GaussianBlur(np.maximum(np.clip(eu * 1.5, 0, 1), .8 * (1 - g) * (np.abs(T[..., 0]) > .06)).astype(np.float32), (0, 0), 1.)
    # 大きな濃淡: 日なたで写っている航空写真があれば、その路面の色。なければ、同じ舗装のまわり（5 m くらい）の色に近づける
    sw = [np.clip(cv2.GaussianBlur(cv2.erode(a.astype(np.float32), el), (0, 0), 1.5) * 1.1, 0, 1) for a in sun]; bs = [e[2].astype(np.float32) for e in ev[:2]]; B0 = B.copy(); su = np.zeros((n, n), np.float32); Bs = B.copy(); far = lambda d, l, c: 1 / (1 + (np.abs(d[..., 0]) / l) ** 4 + (np.abs(d[..., 1:]).max(-1) / c) ** 4)
    if ref is not None:
        rf = nb(split(ref.astype(np.float32)), (K != 9).astype(np.float32) + 1e-5, .5 / RL)
        for k in (1, 2):                                                                     # 日よけなどの強い色が見当に混ざった所を、まわり 10 m の舗装の色から大きく離れないようにする
            m = (K == k).astype(np.float32)
            if m.sum() < 60: continue
            f = nb(rf, m + 1e-6, 10 / RL)
            for _ in range(3): f = nb(rf, m * far(rf - f, .12, .05) + 1e-6, 10 / RL)
            l = np.float32([.17, .045, .045]); rf = np.where((K == k)[..., None], f + l * np.tanh((rf - f) / l), rf)
    for k in (1, 2, 3):
        m = K == k; mf = m.astype(np.float32)
        if m.sum() < 30: continue
        w0, w1 = sw[0] * mf, sw[1] * mf * .8; o_ = .03 * mf; ws = w0 + w1 + o_; q = (bs[0] * w0[..., None] + bs[1] * w1[..., None] + B * o_[..., None]) / np.maximum(ws, 1e-6)[..., None]; f = nb(q, ws + 1e-9, 6 / RL)
        for _ in range(2): f = nb(q, ws * far(q - f, .16, .06) + 1e-9, 6 / RL)
        cl_ = (.30, .09) if k < 3 else (.45, .22); w0, w1 = w0 * far(bs[0] - f, *cl_), w1 * far(bs[1] - f, *cl_); ws = w0 + w1; q = (bs[0] * w0[..., None] + bs[1] * w1[..., None]) / np.maximum(ws, 1e-6)[..., None]; s_ = np.clip(ws * 1.3, 0, 1)[..., None]
        if ref is not None and k < 3: f = rf
        l = np.float32([.045, .014, .014] if k < 3 else [.12, .05, .05]); d = B - f; o_ = f + l * np.tanh(d / l); B0 = np.where(m[..., None], q * s_ + o_ * (1 - s_), B0); su = np.where(m, s_[..., 0], su)
    # 標示の濃さ: 日かげを直した絵では薄くなるので、日なたで写っている写真の濃さに合わせる。白い標示は、かたよった色も取る
    t0 = T[..., 0] * np.clip(st(tm, .05, .10) + st(T[..., 0], .02, .05), 0, 1); gain = np.ones((n, n), np.float32); cb = np.zeros((n, n), np.float32)
    for i in (0, 1):
        y = ev[i][0][..., 0].astype(np.float32); w = (sw[i] > .5) * (K < 3); xy, xx, yy = (gb((a * w).astype(np.float32), .8 / RL) for a in (t0 * y, t0 * t0, y * y)); r = xy / np.sqrt(xx * yy + 1e-7); a = st(r, .45, .7) * st(yy, .001, .004) * np.clip(gb(w.astype(np.float32), .8 / RL) * 2, 0, 1); gain = np.maximum(gain, 1 + (np.clip(xy / (xx + 2e-4), 1, 3.2) - 1) * a); cb = np.maximum(cb, a)
    kf = np.maximum(kf, cb * st(t0, .03, .07)); gain = cv2.GaussianBlur((1 + (gain - 1) * (T[..., 0] > 0)).astype(np.float32), (0, 0), .7)
    sq = lambda D, h, l, c: (lambda s: np.stack([s(D[..., 0], np.where(D[..., 0] > 0, h, l)), s(D[..., 1], c), s(D[..., 2], c)], -1))(lambda a, k: k * np.tanh(a / k))
    pw = cv2.GaussianBlur(pv.astype(np.float32), (0, 0), .8); g_ = (g + (1 - g) * (1 - pw))[..., None]; lt = (K == 3)[..., None]; c_ = np.clip(c * pw - m_, 0, 1)[..., None]; T1 = np.where(lt, sq(T, .09, .11, .035), sq(T, .018, .024, .006)); mm = np.maximum(m_, 1 - pw)[..., None]; T1 = T1 * (1 - c_ - np.minimum(mm, 1 - c_)) + Tc * c_ + T * np.minimum(mm, 1 - c_); T1[..., 0] *= gain; B0 = B + (B0 - B) * pw[..., None]; wh = (st(T1[..., 0], .10, .25) * np.clip(kf, 0, 1) * (1 - st(ch, .06, .12)) * pw * (K != 3))[..., None]; T1[..., 1:] = T1[..., 1:] * (1 - .6 * wh) - .5 * B0[..., 1:] * wh; low = B0 + T1; o = im.copy(); up = lambda a, e0, e1: cv2.warpAffine(a.astype(np.float32), np.float32([[NH / n, 0, .5 * NH / n - .5], [0, NH / n, .5 * NH / n - .5 - e0]]), (NH, e1 - e0), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    kf = kf + (1 - kf) * (1 - pw)
    for e0 in range(0, NH, 512):
        e1 = min(NH, e0 + 512); Q = split(np.log(im[e0:e1].astype(np.float32) + 6)); F = Q - up(Qo, e0, e1); w = up(kf, e0, e1)[..., None]; r_ = up(rough, e0, e1); Q = up(low, e0, e1) + F * w * up(gain, e0, e1)[..., None] + sq(F, .065 - .047 * r_, .08 - .058 * r_, .012 - .008 * r_) * (1 - w); o[e0:e1] = np.where(im[e0:e1].max(-1, keepdims=True) > 0, np.clip(np.exp(join(Q)) - 6, 0, 255), 0)
    if dbg is not None: dbg.update(K=K, g=g, su=su, B=B, B0=B0, T=T, A=A, W=W, kf=kf, mk=mk, rough=rough, mark=mark, WI=WI, PE=PE, gain=gain)
    return o
