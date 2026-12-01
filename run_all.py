#!/usr/bin/env python3
"""One-command reproduction of the paper's figures and tables.

Run from the repository root, after installing requirements.txt:

    python run_all.py

Uses the included Fe-55 traces (real_data/sdd_fe55/). Pile-up is constructed
by adding two isolated measured pulses. Writes artifacts/ and copies the key
products to output/. See output/README.md for the figure/table mapping.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ARTIFACTS = ROOT / "artifacts"
OUTPUT = ROOT / "output"

STEPS: list[tuple[str, list[str]]] = [
    ("Sanity tests", [sys.executable, str(ROOT / "tests" / "test_sanity.py")]),
    (
        "Build isolated Fe-55 snippet library from the 61 traces",
        [sys.executable, "-m", "sparse_pileup.real_pulse_lib"],
    ),
    (
        "Synthesize train/val/test (measured singles + constructed pile-up)",
        [sys.executable, str(ROOT / "synthesize_data.py")],
    ),
    (
        "Train the pile-up head and write Table 1 / RESULTS.md / Fig. 2",
        [sys.executable, str(ROOT / "run_poc.py")],
    ),
    (
        "Operating-region maps (Figs 3-4, Tables 2-5)",
        [sys.executable, "-m", "sparse_pileup.operating_region"],
    ),
    (
        "OR fusion of the four-tap network and the retrigger inspector (Fig. 4)",
        [sys.executable, "-m", "sparse_pileup.operating_region", "--fusion"],
    ),
]

# Destination name in output/ -> (source path relative to ROOT, manuscript item)
COPIES: list[tuple[str, str, str]] = [
    ("artifacts/sdd_shape_fit.png", "sdd_shape_fit.png", "Fig. 1"),
    ("artifacts/sparse_samples.png", "sparse_samples.png", "Fig. 2"),
    ("artifacts/v5_pd_vs_dt.png", "v5_pd_vs_dt.png", "Fig. 3"),
    ("artifacts/v5_operating_region.png", "v5_operating_region.png", "Fig. 4"),
    ("RESULTS.md", "RESULTS.md", "Table 1"),
    ("artifacts/test_report.txt", "test_report.txt", "Table 1"),
    ("artifacts/pileup_confusion.csv", "pileup_confusion.csv", "Table 1"),
    ("artifacts/pileup_metrics.csv", "pileup_metrics.csv", "Table 1"),
    ("artifacts/v5_n_sweep.csv", "v5_n_sweep.csv", "Table 2"),
    ("artifacts/v5_f1_vs_n.png", "v5_f1_vs_n.png", "Table 2 / N-sweep figure"),
    ("artifacts/v5_baselines.csv", "v5_baselines.csv", "Table 3"),
    ("artifacts/v5_baselines.png", "v5_baselines.png", "Table 3"),
    ("artifacts/v5_snr.csv", "v5_snr.csv", "Table 4"),
    ("artifacts/v5_snr.png", "v5_snr.png", "Table 4"),
    ("artifacts/v5_poisson.csv", "v5_poisson.csv", "Table 5"),
    ("artifacts/v5_summary.json", "v5_summary.json", "Table 6 (template MAE only)"),
    ("artifacts/v5_dt_sweep.csv", "v5_dt_sweep.csv", "Fig. 3 data"),
    ("artifacts/v5_heatmap.csv", "v5_heatmap.csv", "Fig. 4 data"),
    ("artifacts/v5_fusion.json", "v5_fusion.json", "Fig. 4 OR numbers"),
    ("artifacts/peak_metrics.csv", "peak_metrics.csv", "isolated height errors"),
    ("artifacts/peak_n8_metrics.csv", "peak_n8_metrics.csv", "N=8 height errors"),
]


V5_MARK = "## V5 operating region"


def snapshot_results_tail() -> str | None:
    """Keep the V5 narrative that run_poc.py's write_tables would otherwise drop."""
    path = ROOT / "RESULTS.md"
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    i = text.find(V5_MARK)
    return text[i:] if i >= 0 else None


def restore_results_tail(tail: str | None) -> None:
    if not tail:
        return
    path = ROOT / "RESULTS.md"
    text = path.read_text(encoding="utf-8")
    if V5_MARK in text:
        return
    path.write_text(text.rstrip() + "\n\n" + tail.lstrip(), encoding="utf-8")


def plot_shape_fit() -> Path:
    """Redraw Fig. 1 from the frozen fit stored in sdd_shape_fit_raw.json."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from sparse_pileup.pulse_sim import cr_rc_n_kernel

    raw_path = ARTIFACTS / "sdd_shape_fit_raw.json"
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    mean = np.asarray(raw["mean_pulse"], dtype=np.float64)
    std = np.asarray(raw["std_pulse"], dtype=np.float64)
    pre = int(raw["pre"])
    n = int(raw["cr_rc_n"])
    tau = float(raw["tau_samples"])
    t_us = (np.arange(mean.size) - pre) * 0.1  # 10 MSPS
    tmpl = cr_rc_n_kernel(mean.size, peak_at=float(pre), n=n, tau=tau)

    fig, ax = plt.subplots(figsize=(6.2, 3.4), dpi=160)
    ax.fill_between(t_us, mean - std, mean + std, color="0.82", label="±1σ")
    ax.plot(t_us, mean, color="0.1", lw=1.5, label="Mean isolated Fe-55")
    ax.plot(t_us, tmpl, color="#1F4E79", lw=1.5, ls="--", label="CR–RC⁸ template")
    ax.set_xlabel("Time relative to peak (µs)")
    ax.set_ylabel("Unit height")
    ax.set_title(f"Mean isolated Fe-55 (n = {int(raw['n_isolated'])}) and CR–RC⁸")
    ax.legend(frameon=False, fontsize=8, loc="upper right")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    ARTIFACTS.mkdir(exist_ok=True)
    out = ARTIFACTS / "sdd_shape_fit.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    return out


def run_step(title: str, cmd: list[str]) -> None:
    print()
    print("=" * 72)
    print(title)
    print(" ", " ".join(cmd))
    print("=" * 72, flush=True)
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env.setdefault("MPLBACKEND", "Agg")
    proc = subprocess.run(cmd, cwd=ROOT, env=env)
    if proc.returncode != 0:
        raise SystemExit(f"step failed ({proc.returncode}): {title}")


def copy_outputs() -> list[str]:
    OUTPUT.mkdir(exist_ok=True)
    missing: list[str] = []
    copied: list[str] = []
    for src_rel, dest_name, label in COPIES:
        src = ROOT / src_rel
        if not src.exists():
            missing.append(f"{src_rel}  ({label})")
            continue
        shutil.copy2(src, OUTPUT / dest_name)
        copied.append(f"{dest_name}  ({label})")
    manifest = ["# run_all.py output manifest", ""]
    manifest.append("Copied:")
    manifest.extend(f"  - {c}" for c in copied)
    if missing:
        manifest.append("")
        manifest.append("Missing (step may have skipped a plot):")
        manifest.extend(f"  - {m}" for m in missing)
    manifest.append("")
    manifest.append("Not produced by this launcher: Fig. 5, Tables 7 and 8.")
    (OUTPUT / "MANIFEST.txt").write_text("\n".join(manifest) + "\n", encoding="utf-8")
    return missing


def main() -> None:
    t0 = time.perf_counter()
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    ARTIFACTS.mkdir(exist_ok=True)
    OUTPUT.mkdir(exist_ok=True)

    print("Four-sample pile-up: reproduce paper figures and tables")
    print(f"  repo root: {ROOT}")
    print(f"  python:    {sys.executable}  ({sys.version.split()[0]})")
    print(f"  outputs:   {ARTIFACTS}  and  {OUTPUT}")

    results_tail = snapshot_results_tail()
    for title, cmd in STEPS:
        run_step(title, cmd)
        if "run_poc.py" in " ".join(cmd):
            restore_results_tail(results_tail)

    print()
    print("=" * 72)
    print("Redraw Fig. 1 from artifacts/sdd_shape_fit_raw.json")
    print("=" * 72, flush=True)
    plot_shape_fit()

    missing = copy_outputs()
    elapsed = time.perf_counter() - t0
    minutes, seconds = divmod(int(round(elapsed)), 60)
    print()
    print(f"Finished in {minutes} min {seconds} s")
    print(f"Key files are in {OUTPUT}")
    if missing:
        print("Missing outputs:")
        for m in missing:
            print("  ", m)
        raise SystemExit(1)


if __name__ == "__main__":
    main()