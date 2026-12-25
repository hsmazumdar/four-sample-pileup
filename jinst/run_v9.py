"""V9 experiments (JINST technical report): energy-matched test of four-tap pile-up detection.

    python run_v9.py

Uses only the measured Fe-55 snippet library (real_data/) and the V7 segment-held-out split.
Writes only to artifacts_v9/. Nothing from V7 is modified.

 A. Reproduce the V7 held-out network result (TP 52, FP 0 of 95/905) as a code check.
 B. Height shortcut: false-flag rate of the frozen V7 network on ISOLATED pulses of other heights,
    and a one-comparison height threshold on the V7 test mix.
 C. Energy-matched protocol (pilot with one global threshold: artifacts_v9_pilot/): isolated height ~ U[600,3600] ch; pair SUM A1+A2 ~ U[600,3600] ch,
    A2 share ~ U[0.2,0.8] (A2/A1 = 0.25..4), gap 0.3..2.0 us. For every method the threshold
    is set on validation segments at a 0.5% false-flag rate on isolated pulses within each of six bins of
    the largest tap (a six-entry table), then frozen and applied to test segments.
 E. Natural pile-up found in the 61 recordings (one-pulse versus two-pulse fit), never used for training.
 D. Added noise, observation window, word length and four-tap height versus pulse height.
"""
from pathlib import Path
import csv, json, platform, sys, time
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import numpy as np
from sparse_pileup import v7_segment_split as segsplit, operating_region as orx
from sparse_pileup.constants import (DEFAULT_LINES_CSV, DEFAULT_SEED, PEDESTAL_CH, REAL_SNIPPET_PRE,
                                     START_OFFSET, START_SPAN, WAVEFORM_LEN)
from sparse_pileup.dataset import generate_events
from sparse_pileup.dual_head import DualHeadDetector
from sparse_pileup.metrics import wilson_interval
from sparse_pileup.real_superpose import library_for_split

P = dict(seed=20261225, h_lo=600.0, h_hi=3600.0, share_lo=0.2, share_hi=0.8, gap_lo=3, gap_hi=20,
         fpr=0.005, n_train_each=6000, n_val_iso=40000, n_test_each=4000, n_gap=500,
         n_cell=400, n_height=2000, bins=[750, 950, 1300, 1900, 2700], hidden=5, epochs=150, batch=64, lr=0.01, net_seeds=[1, 2, 3, 4, 5],
         retrig_rise_ch=80, trigger_ch=100)
ART = ROOT / "artifacts_v9"; ART.mkdir(exist_ok=True)
LOG = []
def log(s=""):
    print(s, flush=True); LOG.append(s)
def write_csv(name, rows):
    with (ART / name).open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

# ---------- pulses of arbitrary height, each event carrying exactly one measured noise trace ----------
T_FINE = np.arange(-REAL_SNIPPET_PRE - 2, WAVEFORM_LEN - REAL_SNIPPET_PRE + 2, 0.05)   # samples from the peak
class Shape:
    """Mean unit pulse on a 0.05-sample grid, built from TRAINING pulses aligned at sub-sample phase."""
    def __init__(self, L, n_iter=6):
        x = np.arange(WAVEFORM_LEN) - REAL_SNIPPET_PRE; self.x = x; U = L.exc / L.amp[:, None]
        self.p = np.interp(T_FINE, x, U.mean(0))
        for _ in range(n_iter):
            A, ph = self.fit(L.exc); t = (x[None] - ph[:, None]).ravel(); v = (L.exc / A[:, None]).ravel()
            k = np.clip(np.round((t - T_FINE[0]) / 0.05).astype(int), 0, len(T_FINE) - 1)
            n = np.bincount(k, minlength=len(T_FINE)); m = np.bincount(k, v, len(T_FINE)); w = np.hanning(9); w /= w.sum()
            self.p = np.convolve(m, w, "same") / np.maximum(np.convolve(n, w, "same"), 1e-9); self.p /= self.p.max()
    def at(self, t): return np.interp(t, T_FINE, self.p, left=0, right=0)
    def fit(self, E):
        g = np.arange(-1.2, 1.21, 0.05); sel = slice(REAL_SNIPPET_PRE - 9, REAL_SNIPPET_PRE + 14)
        F = np.stack([self.at(self.x[sel] - d) for d in g]); n2 = (F ** 2).sum(1); C = E[:, sel] @ F.T
        j = (C ** 2 / n2).argmax(1); return C[np.arange(len(E)), j] / n2[j], g[j]
SHAPE = None
EXCLUDE = {1849, 3189}   # stored as "isolated" in V5-V8 but each contains a second measured pulse (see [E])
class Lib:
    def __init__(self, lib):
        lib.snippets = [q for q in lib.snippets if q.pulse_id not in EXCLUDE]
        self.adc = np.stack([s.adc for s in lib.snippets]).astype(float)
        self.base = np.array([s.baseline_ch for s in lib.snippets])
        self.amp = np.array([s.amplitude_ch for s in lib.snippets])
        self.exc = self.adc - self.base[:, None]; self.n = len(self.amp)
    def fit(self): self.A, self.ph = SHAPE.fit(self.exc)

def event(L, rng, h1, h2=0.0, gap=0):
    """Measured pulse j with its height changed to h1 by adding (h1 - A_j) p(t - phase_j); its own noise and
    baseline stay unscaled. A second pulse is the noise-free fitted shape of another measured pulse k."""
    t1 = START_OFFSET + int(rng.integers(0, START_SPAN)); j = int(rng.integers(0, L.n))
    x = np.arange(WAVEFORM_LEN) - t1
    c = np.zeros(WAVEFORM_LEN); lo = t1 - REAL_SNIPPET_PRE      # shift snippet so its peak sits at t1
    c[:WAVEFORM_LEN + lo] = L.adc[j][-lo:] if lo < 0 else 0
    c += (h1 - L.A[j]) * SHAPE.at(x - L.ph[j])
    if h2 > 0:
        k = int(rng.integers(0, L.n)); c += h2 * SHAPE.at(x - gap - L.ph[k])
    return np.floor(np.clip(c, 0, 4095))

def iso_set(L, rng, n, height=None):
    return np.stack([event(L, rng, rng.uniform(P["h_lo"], P["h_hi"]) if height is None else height) for _ in range(n)])
def hbin(W): return np.digitize(taps(W)[0].max(1), P["bins"])
def calibrate(score, W):
    b = hbin(W); v = score(W)
    return [float(np.nextafter(np.quantile(v[b == i], 1 - P["fpr"], method="higher"), np.inf)) for i in range(len(P["bins"]) + 1)]
def decide(score, thr): return lambda W: score(W) >= np.asarray(thr)[hbin(W)]
def pair_set(L, rng, n, gap=None, share=None):
    W, G, S = [], [], []
    for _ in range(n):
        tot = rng.uniform(P["h_lo"], P["h_hi"])
        s = rng.uniform(P["share_lo"], P["share_hi"]) if share is None else share
        g = int(rng.integers(P["gap_lo"], P["gap_hi"] + 1)) if gap is None else gap
        W.append(event(L, rng, tot * (1 - s), tot * s, g)); G.append(g); S.append(s)
    return np.stack(W), np.array(G), np.array(S)

# ---------- features ----------
def taps(W):
    trig = np.argmax(W >= P["trigger_ch"], axis=1)
    return np.stack([W[np.arange(len(W)), trig + 4 * k] for k in range(4)], 1), trig
def norm(T):
    Y = T - PEDESTAL_CH
    return Y / Y.max(1, keepdims=True)
PHI = None
def set_template(L):
    global PHI
    d = np.arange(-10, 2.05, 0.1)
    F = np.stack([SHAPE.at(d + o) for o in (0, 4, 8, 12)], 1)
    PHI = F / np.linalg.norm(F, axis=1, keepdims=True)
def s_residual(W):      # relative misfit to the measured mean pulse, independent of height
    Y = taps(W)[0] - PEDESTAL_CH
    return 1 - ((Y @ PHI.T) ** 2).max(1) / (Y ** 2).sum(1)
def s_height(W): return taps(W)[0].max(1)
def s_tail(W): return norm(taps(W)[0])[:, 3]
def s_width(W):         # full stream: time above half of the peak within 5.6 us of the trigger
    trig = taps(W)[1]; out = np.empty(len(W))
    for i, (w, t) in enumerate(zip(W, trig)):
        seg = w[t:t + 56] - PEDESTAL_CH
        idx = np.nonzero(seg >= 0.5 * seg.max())[0]; out[i] = idx[-1] - idx[0] + 1
    return out
def s_retrig_hyst(W):   # same test, but re-arms only below 50 ch and fires at 150 ch
    out = np.zeros(len(W))
    for i, w in enumerate(W):
        t = int(np.argmax(w >= 100)); pk = t + int(np.argmax(w[t:t + 16])); x = w[pk + 4:pk + 41]; d = np.diff(x)
        low = np.nonzero(x < 50)[0]
        out[i] = bool(((d > 80) & (x[1:] > 100)).any() or (low.size and (x[low[0]:] >= 150).any()))
    return out
def s_retrig(W): return np.array([orx.score_retrigger(w / 4096.0) for w in W])

# ---------- 31-weight network and logistic regression, same optimiser ----------
def sig(z): return 1 / (1 + np.exp(-np.clip(z, -30, 30)))
def train(X, y, seed, hidden):
    r = np.random.default_rng(seed); mu, sd = X.mean(0), X.std(0) + 1e-9; Z = (X - mu) / sd; d = X.shape[1]
    th = ([r.normal(0, .5, (d + 1, hidden)), r.normal(0, .5, hidden + 1)] if hidden else [np.zeros(d + 1)])
    m = [np.zeros_like(t) for t in th]; v = [np.zeros_like(t) for t in th]; k = 0
    B = np.column_stack([Z, np.ones(len(Z))])
    for ep in range(P["epochs"]):
        lr = P["lr"] * (0.1 if ep > 0.7 * P["epochs"] else 1)
        o = r.permutation(len(y))
        for j in range(0, len(y), P["batch"]):
            b = o[j:j + P["batch"]]; x, t = B[b], y[b]; k += 1
            if hidden:
                h = sig(x @ th[0]); hb = np.column_stack([h, np.ones(len(b))]); e = (sig(hb @ th[1]) - t) / len(b)
                g = [x.T @ (e[:, None] * th[1][:-1] * h * (1 - h)), hb.T @ e]
            else:
                g = [x.T @ ((sig(x @ th[0]) - t) / len(b))]
            for i in range(len(th)):
                m[i] = .9 * m[i] + .1 * g[i]; v[i] = .999 * v[i] + .001 * g[i] ** 2
                th[i] = th[i] - lr * (m[i] / (1 - .9 ** k)) / (np.sqrt(v[i] / (1 - .999 ** k)) + 1e-8)
    def f(X):
        B = np.column_stack([(X - mu) / sd, np.ones(len(X))])
        if hidden: return np.column_stack([sig(B @ th[0]), np.ones(len(X))]) @ th[1]
        return B @ th[0]
    f.params = [mu.tolist(), sd.tolist()] + [t.tolist() for t in th]
    return f

def natural_pairs(dec, keep):
    """All recorded pulses that could be overlaps: peak 1400-3000 ch, or signal above 40 ch for > 2.4 us, or a
    second pulse within 2.4 us. Pulses cut off by the ~3650-ch transient are not selected."""
    from scipy.optimize import least_squares
    from sparse_pileup import real_sdd as rs
    raw = ROOT if (ROOT / "real_data" / "sdd_fe55").exists() else ROOT.parent   # raw segments may sit in the project folder
    x, seg = rs.load_all_samples(raw); PP = rs.find_pulses(x, seg); out = []; W = []
    for i, p in enumerate(PP):
        nx = PP[i + 1].global_peak - p.global_peak if i + 1 < len(PP) else 10 ** 9
        if p.kind == "high" or not (1400 < p.amplitude < 3000 or p.width > 24 or nx <= 24): continue
        if nx <= 24 and PP[i + 1].kind == "high": continue
        t0 = p.global_peak; w = x[t0 - 48:t0 + 112].astype(float); tt = np.arange(160) - 48.0; b = w[:30].mean()
        sel = (tt > -14) & (tt < 40); y = w[sel]
        def model(q, n):
            m = b + q[0] * SHAPE.at(tt[sel] - q[1])
            if n == 2: m = m + q[2] * SHAPE.at(tt[sel] - q[1] - q[3])
            return np.maximum(m, 0)
        f1 = least_squares(lambda q: model(q, 1) - y, [p.amplitude, 0.0])
        best = min((least_squares(lambda q: model(q, 2) - y, [p.amplitude * a, o, p.amplitude * (1 - a) if g < 8 else 1100, g],
                    bounds=([100, -16, 100, 0], [3500, 16, 3500, 26])) for g in (2, 4, 7, 11, 15, 21, 24) for a in (.3, .5, .9) for o in (0., -g * .5, -float(min(g, 15)))), key=lambda r: r.cost)
        r1, r2 = [np.sqrt(2 * f.cost / sel.sum()) for f in (f1, best)]; q = best.x
        out.append(dict(pulse_id=p.pulse_id, segment=p.segment_index, peak_ch=p.amplitude, width_samples=p.width, rms_one=r1, rms_two=r2, A1=q[0], A2=q[2], gap_us=q[3] / 10)); W.append(w)
    W = np.stack(W)
    for k in keep:
        for o, f in zip(out, dec[k](W)): o[k] = int(f)
    np.savez_compressed(ART / "v9_natural_events.npz", adc=W.astype(np.int16), pulse_id=[o["pulse_id"] for o in out])
    return out

def main():
    t0 = time.time(); S = {"params": P}
    log(f"V9 energy-matched experiments; python {platform.python_version()} numpy {np.__version__}")
    segsplit.install()
    libs = {k: library_for_split(k, DEFAULT_SEED, ROOT) for k in ("train", "val", "test")}
    L = {k: Lib(v) for k, v in libs.items()}
    global SHAPE; SHAPE = Shape(L["train"]); set_template(L["train"])
    for k in L:
        L[k].fit(); r = L[k].exc - L[k].A[:, None] * np.stack([SHAPE.at(SHAPE.x - d) for d in L[k].ph])
        S[f"shape_residual_{k}"] = float(r[:, 41:60].std()); S[f"phase_sd_{k}"] = float(L[k].ph.std())
        log(f"  {k}: rms residual on the pulse {S[f'shape_residual_{k}']:.1f} ch, phase s.d. {L[k].ph.std():.2f} samples; fitted height / (peak - baseline) = {np.mean(L[k].A / L[k].amp):.4f}")
    for k in L: log(f"  {k}: {L[k].n} pulses, segments {libs[k].segments}")
    v7 = DualHeadDetector.load_json(ROOT / "weights_v7" / "dual_head_v7.json")
    s_v7 = lambda W: np.array([v7.infer(x / 4096.0).pileup_prob for x in taps(W)[0]])

    log("\n[A] V7 check")
    ev = generate_events(1000, ROOT / DEFAULT_LINES_CSV, DEFAULT_SEED + 2, engine="real", split_name="test")
    y = np.array([e.is_pileup for e in ev]); W = np.stack([np.floor(e.waveform * 4096 + 1e-6) for e in ev])
    net = s_v7(W) >= .5; ret = s_retrig(W) >= .5
    log(f"  network TP {int((net&y).sum())} FP {int((net&~y).sum())}; retrigger TP {int((ret&y).sum())} FP {int((ret&~y).sum())}")
    assert (net & y).sum() == 52 and (net & ~y).sum() == 0

    log("\n[B] Height shortcut in the V7 network")
    ve = generate_events(1000, ROOT / DEFAULT_LINES_CSV, DEFAULT_SEED + 1, engine="real", split_name="val")
    vy = np.array([e.is_pileup for e in ve]); vW = np.stack([np.floor(e.waveform * 4096 + 1e-6) for e in ve])
    thr_h = s_height(vW)[~vy].max() + 1; one = s_height(W) >= thr_h
    S["B_height_threshold"] = dict(thr=float(thr_h), tp=int((one & y).sum()), fp=int((one & ~y).sum()),
        or_tp=int(((one | ret) & y).sum()), or_fp=int(((one | ret) & ~y).sum()),
        net_tp=int((net & y).sum()), retrig_tp=int((ret & y).sum()))
    log(f"  one-comparison height threshold {S['B_height_threshold']}")
    rng = np.random.default_rng(P["seed"]); rows = []
    for h in (600, 900, 1200, 1500, 1800, 2100, 2400, 2700, 3000, 3300, 3600):
        w = iso_set(L["test"], rng, P["n_height"], h)
        a = float((s_v7(w) >= .5).mean()); b = float((s_retrig(w) >= .5).mean())
        rows.append(dict(height_ch=h, n=len(w), v7_false_flag=a, retrigger_false_flag=b)); log(f"  isolated {h} ch: V7 network flags {a:.3f}, retrigger {b:.3f}")
    S["B_false_flag"] = rows

    log("\n[C] Energy-matched protocol")
    tr_i = iso_set(L["train"], rng, P["n_train_each"]); tr_p, _, _ = pair_set(L["train"], rng, P["n_train_each"])
    va_i = iso_set(L["val"], rng, P["n_val_iso"])
    te_i = iso_set(L["test"], rng, P["n_test_each"]); te_p, tg, ts = pair_set(L["test"], rng, P["n_test_each"])
    X = np.vstack([taps(tr_i)[0], taps(tr_p)[0]]); yy = np.r_[np.zeros(len(tr_i)), np.ones(len(tr_p))]
    lr_ = train(norm(X), yy, 0, 0)
    nets = [train(norm(X), yy, s, P["hidden"]) for s in P["net_seeds"]]
    raw = [train(X / 4096, yy, s, P["hidden"]) for s in P["net_seeds"]]
    on = lambda f, g: (lambda W: f(g(taps(W)[0])))
    M = {"height threshold": s_height, "tail ratio": s_tail, "logistic (normalised)": on(lr_, norm), "template misfit": s_residual}
    for i, (a, b) in enumerate(zip(nets, raw)):
        M[f"net norm s{i+1}"] = on(a, norm); M[f"net raw s{i+1}"] = on(b, lambda T: T / 4096)
    M["width at half height (stream)"] = s_width
    del M["height threshold"]   # meaningless once thresholds are set per height bin
    thr = {k: calibrate(f, va_i) for k, f in M.items()}
    dec = {k: decide(f, thr[k]) for k, f in M.items()}
    dec["V7 network (frozen)"] = lambda W: s_v7(W) >= .5
    dec["retrigger, original (stream)"] = lambda W: s_retrig(W) >= .5
    dec["retrigger (stream)"] = lambda W: s_retrig_hyst(W) >= .5
    # choose network seed on VALIDATION pairs only
    va_p, _, _ = pair_set(L["val"], rng, 3000)
    vr = {k: float(dec[k](va_p).mean()) for k in dec if k.startswith("net ")}
    pick = {fam: max((k for k in vr if k.startswith(fam)), key=vr.get) for fam in ("net norm", "net raw")}
    S["val_recall_seeds"] = vr; S["picked"] = pick; S["thresholds"] = thr
    keep = [k for k in dec if not k.startswith("net ")] + list(pick.values())
    ri, rp = dec["retrigger (stream)"](te_i), dec["retrigger (stream)"](te_p); close = tg <= 10
    rows = []
    for k in dec:
        a, b = dec[k](te_i), dec[k](te_p)
        rows.append(dict(method=k, selected=k in keep, false_flag=a.mean(), fp=int(a.sum()), n_iso=len(a), recall=b.mean(), tp=int(b.sum()), n_pair=len(b),
            ci_lo=wilson_interval(int(b.sum()), len(b))[0], ci_hi=wilson_interval(int(b.sum()), len(b))[1],
            recall_close=b[close].mean(), n_close=int(close.sum()), or_false_flag=(a | ri).mean(), or_recall=(b | rp).mean(), or_recall_close=(b | rp)[close].mean()))
        r = rows[-1]; log(f"  {k:32s} FF={r['false_flag']:.4f} R={r['recall']:.3f} R(<=1.0us)={r['recall_close']:.3f} | OR retrig FF={r['or_false_flag']:.4f} R={r['or_recall']:.3f} close={r['or_recall_close']:.3f}")
    S["C_table"] = rows
    gaps = []
    for g in (3, 4, 5, 6, 8, 10, 12, 14, 16, 20):
        w, _, _ = pair_set(L["test"], rng, P["n_gap"], gap=g); r = {"gap_us": g / 10, "n": P["n_gap"]}
        r.update({k: float(dec[k](w).mean()) for k in keep}); gaps.append(r)
    S["C_gap"] = gaps
    grid = []
    nk = pick["net norm"]
    for g in (4, 8, 12, 16, 20):
        for ra in (.25, .5, 1, 2, 4):
            w, _, _ = pair_set(L["test"], rng, P["n_cell"], gap=g, share=ra / (1 + ra)); a, b, c, d = (dec[k](w) for k in (nk, "retrigger (stream)", "template misfit", "width at half height (stream)"))
            grid.append(dict(gap_us=g / 10, ratio=ra, n=P["n_cell"], net=a.mean(), retrigger=b.mean(), net_or=(a | b).mean(), misfit=c.mean(), misfit_or=(c | b).mean(), width=d.mean(), width_or=(d | b).mean()))
    S["C_grid"] = grid
    hr = []
    for h in (600, 700, 900, 1200, 1800, 2400, 3000, 3600):
        w = iso_set(L["test"], rng, P["n_height"], h); r = dict(height_ch=h, n=len(w)); r.update({k: float(dec[k](w).mean()) for k in keep}); hr.append(r)
    S["C_false_flag_by_height"] = hr
    # measured check: raw held-out Fe-55 singles, untouched
    c = np.floor(np.stack([e.waveform for e in ev if not e.is_pileup]) * 4096 + 1e-6)
    S["C_raw_singles"] = {k: int(dec[k](c).sum()) for k in keep}; S["C_raw_pairs"] = {k: int(dec[k](W[y]).sum()) for k in keep}
    S["C_raw_pairs_or"] = {k: int((dec[k](W[y]) | ret[y]).sum()) for k in keep}
    log(f"  raw V7 test mix: false flags of 905 {S['C_raw_singles']}\n  pairs of 95 {S['C_raw_pairs']}\n  OR retrigger {S['C_raw_pairs_or']}")
    # paired comparison on the same test pairs (McNemar counts)
    a = dec[nk](te_p); S["paired"] = {k: [int((a & ~dec[k](te_p)).sum()), int((~a & dec[k](te_p)).sum())] for k in keep}
    log(f"  pairs found by {nk} only / by the other only: {S['paired']}")
    log("\n[D] Noise, window, word length, height")
    nz = []; f_net = M[nk]
    for sg in (0, 10, 20, 40):
        ker = np.gradient(SHAPE.at(np.arange(-10.0, 14.0))); ker /= np.sqrt((ker ** 2).sum())
        def add(W):
            if not sg: return W
            z = rng.normal(0, sg, (len(W), WAVEFORM_LEN + 32)); f = np.fft.irfft(np.fft.rfft(z, 256) * np.fft.rfft(ker, 256), 256)
            return np.floor(np.clip(W + f[:, 28:28 + WAVEFORM_LEN], 0, 4095))
        v, i_, p_ = add(va_i), add(te_i), add(te_p); r = dict(added_sigma=sg)
        for nm, f in (("net", f_net), ("misfit", s_residual)):
            d = decide(f, calibrate(f, v)); q = d(p_); r.update({nm + "_ff": d(i_).mean(), nm + "_recall_close": q[close].mean(), nm + "_recall": q.mean()})
        r["retrigger_ff"] = (s_retrig_hyst(i_) >= .5).mean(); nz.append(r); log(f"  {r}")
    S["D_noise"] = nz; ns = []
    def ntaps(W, n, st):
        t = taps(W)[1]; Y = np.stack([W[np.arange(len(W)), t + st * k] for k in range(n)], 1) - PEDESTAL_CH; return Y / Y.max(1, keepdims=True)
    for n, st in ((4, 4), (8, 2), (12, 1), (8, 4), (16, 2)):
        g_ = lambda W, n=n, st=st: ntaps(W, n, st); tr = np.vstack([tr_i, tr_p]); q = train(g_(tr), yy, 1, P["hidden"]); f = lambda W: q(g_(W))
        d = decide(f, calibrate(f, va_i)); e = d(te_p)
        ns.append(dict(n=n, stride_ns=st * 100, span_us=(n - 1) * st / 10, weights=(n + 1) * 5 + 6, false_flag=d(te_i).mean(), recall=e.mean(), recall_close=e[close].mean())); log(f"  {ns[-1]}")
    S["D_window"] = ns; fx = []
    mu, sd, w1, w2 = [np.array(t) for t in nets[int(nk[-1]) - 1].params]
    A = np.vstack([w1[:4] / sd[:, None], w1[4] - (mu / sd) @ w1[:4]])   # standardisation folded into the 25 hidden weights
    def qz(x, b): sc = 2.0 ** (b - 1 - np.ceil(np.log2(np.abs(x).max()))); return np.round(x * sc) / sc
    fl, fli = dec[nk](te_p), dec[nk](te_i)
    for b in (8, 10, 12, 14, 16):
        qa, qb = qz(A, b), qz(w2, b)
        def f(W):
            y_ = np.round(norm(taps(W)[0]) * 2 ** (b - 1)) / 2 ** (b - 1); h = np.round(sig(np.column_stack([y_, np.ones(len(y_))]) @ qa) * 2 ** b) / 2 ** b
            return np.column_stack([h, np.ones(len(h))]) @ qb
        d = decide(f, thr[nk]); p_, i_ = d(te_p), d(te_i)
        fx.append(dict(bits=b, agree=float(np.mean(np.r_[p_ == fl, i_ == fli])), recall_close=p_[close].mean(), false_flag=i_.mean())); log(f"  {fx[-1]}")
    S["D_fixed"] = fx; ht = []
    F = np.stack([SHAPE.at(np.arange(-10, 2.05, .1) + o) for o in (0, 4, 8, 12)], 1); n2 = (F ** 2).sum(1)
    for h in (600, 900, 1200, 1800, 2400, 3000, 3600):
        Y = taps(iso_set(L["test"], rng, P["n_height"], h))[0] - PEDESTAL_CH; C = Y @ F.T; j = (C ** 2 / n2).argmax(1); e = C[np.arange(len(Y)), j] / n2[j] - h
        ht.append(dict(height_ch=h, n=len(e), bias_ch=e.mean(), sd_ch=e.std())); log(f"  {ht[-1]}")
    S["D_height"] = ht
    for n, r in (("v9_noise.csv", nz), ("v9_window.csv", ns), ("v9_fixed_point.csv", fx), ("v9_height.csv", ht)): write_csv(n, r)
    log("\n[E] Natural pile-up in the recordings"); nat = natural_pairs(dec, keep); S["E_natural"] = nat; write_csv("v9_natural.csv", nat)
    for o in nat: log("  " + "  ".join(f"{k}={v:.2f}" if isinstance(v, float) else f"{k}={v}" for k, v in o.items()))
    log("\n[F] Untouched measured singles, coarse template search, eight taps on natural pairs")
    raw_t = L["test"].adc; S["F_raw_test_singles"] = {k: int(dec[k](raw_t).sum()) for k in keep}; log(f"  false flags on the {len(raw_t)} unmodified test pulses: {S['F_raw_test_singles']}")
    cs = []; full = PHI
    for step in (1, 5, 10, 20):
        def sc(W, F=full[::step]): Y = taps(W)[0] - PEDESTAL_CH; return 1 - ((Y @ F.T) ** 2).max(1) / (Y ** 2).sum(1)
        d = decide(sc, calibrate(sc, va_i)); e = d(te_p); cs.append(dict(phase_step_samples=step / 10, phases=len(full[::step]), false_flag=d(te_i).mean(), recall=e.mean(), recall_close=e[close].mean())); log(f"  {cs[-1]}")
    S["F_coarse_template"] = cs
    NE = np.load(ART / "v9_natural_events.npz"); real = [i for i, o in enumerate(nat) if o["rms_two"] < 0.5 * o["rms_one"]]
    g8 = lambda W: ntaps(W, 8, 4); q8 = train(g8(np.vstack([tr_i, tr_p])), yy, 1, P["hidden"]); f8 = lambda W: q8(g8(W)); d8 = decide(f8, calibrate(f8, va_i))
    S["F_natural_ids"] = [int(NE["pulse_id"][i]) for i in real]; S["F_eight_taps_natural"] = d8(NE["adc"][real].astype(float)).astype(int).tolist(); S["F_eight_taps_raw_singles"] = int(d8(raw_t).sum())
    log(f"  accepted natural pairs {S['F_natural_ids']}; eight taps flag {S['F_eight_taps_natural']}; false flags on test singles {S['F_eight_taps_raw_singles']}")
    log(f"  chance expectation within 2.5 us: {3218 * (3218 / 3.198) * 2.5e-6:.1f} pairs")
    S["net_params"] = nets[int(nk[-1]) - 1].params
    for n, r in (("v9_false_flag_v7net.csv", S["B_false_flag"]), ("v9_methods.csv", rows), ("v9_gap.csv", gaps), ("v9_grid.csv", grid), ("v9_false_flag_by_height.csv", hr)): write_csv(n, r)
    (ART / "v9_summary.json").write_text(json.dumps(S, indent=1, default=float), encoding="utf-8")
    log(f"done {time.time()-t0:.0f} s"); (ART / "v9_report.txt").write_text("\n".join(LOG), encoding="utf-8")

if __name__ == "__main__":
    main()
