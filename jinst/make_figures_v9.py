"""Figures for the JINST report, drawn from artifacts_v9/v9_summary.json. python make_figures_v9.py"""
import json, sys; from pathlib import Path
ROOT = Path(__file__).resolve().parent; sys.path.insert(0, str(ROOT))
import numpy as np, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
import run_v9 as v
from sparse_pileup.constants import DEFAULT_SEED
S = json.loads((v.ART / "v9_summary.json").read_text()); NK = S["picked"]["net norm"]
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "font.family": "DejaVu Sans"})
B, O, G, K = "#0072B2", "#D55E00", "#009E73", "#555555"
def save(f, n): f.savefig(v.ART / n, dpi=300, bbox_inches="tight"); plt.close(f)
v.segsplit.install(); L = v.Lib(v.library_for_split("test", DEFAULT_SEED, ROOT)); rng = np.random.default_rng(4)
T = v.Lib(v.library_for_split("train", DEFAULT_SEED, ROOT)); v.SHAPE = v.Shape(T); T.fit(); L.fit()
f, a = plt.subplots(figsize=(5, 2.7)); t = (v.SHAPE.x[None] - T.ph[:, None]) / 10; u = T.exc / T.A[:, None]; r_ = np.random.default_rng(0).permutation(T.n)[:300]
a.plot(t[r_].ravel(), u[r_].ravel(), ".", ms=1.5, color="#9DB7CC", label="Measured pulses (300 shown)"); a.plot(v.T_FINE / 10, v.SHAPE.p, color=O, lw=1.4, label="Fitted mean shape")
a.set_xlim(-1.5, 4); a.set_xlabel("Time from peak (µs)"); a.set_ylabel("Height / fitted height"); a.legend(frameon=False, fontsize=8); save(f, "fig1_shape.png")
f, ax = plt.subplots(1, 3, figsize=(7, 2.3), sharey=True)
for a, (h1, h2, g, t) in zip(ax, [(1200, 0, 0, "Single, 1200 ch"), (2400, 0, 0, "Single, 2400 ch"), (1200, 1200, 7, "Pair, 1200 + 1200 ch, 0.7 µs")]):
    w = v.event(L, rng, h1, h2, g); T, tr = v.taps(w[None]); x = (np.arange(160) - tr[0]) / 10
    a.plot(x, w, color=K, lw=1); a.plot(np.arange(4) * .4, T[0], "o", color=O, ms=5); a.set_xlim(-1, 4); a.set_title(t, fontsize=8.5); a.set_xlabel("Time after trigger (µs)")
ax[0].set_ylabel("ADC channel"); save(f, "fig2_taps.png")
r = S["B_false_flag"]; q = S["C_false_flag_by_height"]
f, a = plt.subplots(figsize=(5, 2.8)); a.plot([x["height_ch"] for x in r], [100 * x["v7_false_flag"] for x in r], "o-", color=O, label="Trained at Fe-55 heights only")
a.plot([x["height_ch"] for x in q], [100 * x[NK] for x in q], "s-", color=B, label="Trained on varied heights")
a.axvline(1200, color=K, ls=":", lw=1); a.text(1220, 40, "Mn Kα", color=K, fontsize=8); a.set_xlabel("Height of a single pulse (channels)"); a.set_ylabel("Wrongly flagged (%)"); a.legend(frameon=True, framealpha=1, edgecolor="white", loc="upper left", bbox_to_anchor=(0, .97), fontsize=8); save(f, "fig3_height.png")
r = S["C_gap"]; f, a = plt.subplots(figsize=(5.4, 3)); x = [z["gap_us"] for z in r]
for k, c, m, l in ((NK, B, "o-", "Four-tap network"), ("template misfit", O, "d--", "Template misfit (four taps)"), ("tail ratio", G, "^--", "Tail ratio (four taps)"), ("width at half height (stream)", "#CC79A7", "v:", "Width at half height (stream)"), ("retrigger (stream)", K, "s:", "Retrigger (stream)")):
    a.plot(x, [z[k] for z in r], m, color=c, label=l, ms=4, lw=1.3)
a.set_xlabel("Peak-to-peak separation Δt (µs)"); a.set_ylabel("Fraction of pairs detected"); a.set_ylim(-.03, 1.05); a.legend(frameon=False, fontsize=7.5, loc="upper left", bbox_to_anchor=(1, 1)); save(f, "fig4_gap.png")
g = S["C_grid"]; gs = sorted({z["gap_us"] for z in g}); rs = sorted({z["ratio"] for z in g})
f, ax = plt.subplots(1, 3, figsize=(7.2, 2.5), sharey=True, layout="constrained")
for a, k, t in zip(ax, ("net", "retrigger", "net_or"), ("Four-tap network", "Retrigger", "Either one")):
    Z = np.array([[next(z[k] for z in g if z["gap_us"] == u and z["ratio"] == w) for u in gs] for w in rs]); im = a.imshow(Z, origin="lower", vmin=0, vmax=1, cmap="cividis", aspect="auto")
    a.set_xticks(range(5), gs); a.set_yticks(range(5), rs); a.set_title(t, fontsize=9); a.set_xlabel("Δt (µs)"); a.spines[:].set_visible(False)
    for i in range(5):
        for j in range(5): a.text(j, i, f"{Z[i,j]:.2f}", ha="center", va="center", fontsize=7, color="white" if Z[i, j] < .55 else "black")
ax[0].set_ylabel("A2/A1"); f.colorbar(im, ax=ax, label="Fraction detected", shrink=.9); save(f, "fig5_grid.png")

N = np.load(v.ART / "v9_natural_events.npz"); D = {o["pulse_id"]: o for o in S["E_natural"]}; ids = sorted(S["F_natural_ids"], key=lambda i: D[i]["gap_us"])
f, ax = plt.subplots(2, 4, figsize=(7.2, 3.6), sharex=True, sharey=True)
for a, i in zip(ax.ravel(), ids):
    w = N["adc"][list(N["pulse_id"]).index(i)].astype(float); T_, tr = v.taps(w[None]); x = (np.arange(160) - tr[0]) / 10
    a.plot(x, w, color=K, lw=1); a.plot(np.arange(4) * .4, T_[0], "o", color=O, ms=4); a.set_xlim(-.6, 4.2)
    n, r = D[i][NK], D[i]["retrigger (stream)"]; a.set_title(f"Δt = {D[i]['gap_us']:.2f} µs", fontsize=8.5)
    a.text(.97, .93, " + ".join([t for t, q in (("network", n), ("retrigger", r)) if q]), transform=a.transAxes, ha="right", va="top", fontsize=7, color=B)
for a in ax[1]: a.set_xlabel("Time after trigger (µs)")
for a in ax[:, 0]: a.set_ylabel("ADC channel")
f.tight_layout(); save(f, "fig6_natural.png")
