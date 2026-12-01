# Output of 
un_all.py

This folder is filled by python run_all.py (or 
un_all.bat / 
un_all.sh).
The mapping below is to manuscript draft V8b. The manuscript itself is not in this repository.

| File | Manuscript item |
|------|-----------------|
| sdd_shape_fit.png | Fig. 1 — mean isolated Fe-55 pulse and CR–RC⁸ template |
| sparse_samples.png | Fig. 2 — four post-trigger samples on an isolated pulse and a constructed pile-up |
| 5_pd_vs_dt.png | Fig. 3 — recall versus peak-to-peak separation |
| 5_operating_region.png | Fig. 4 — F1 versus separation and amplitude ratio (network, retrigger, OR) |
| RESULTS.md, pileup_confusion.csv, pileup_metrics.csv, 	est_report.txt | Table 1 — held-out test mix |
| 5_n_sweep.csv, 5_f1_vs_n.png | Table 2 — N–5–1 network family |
| 5_baselines.csv, 5_baselines.png | Table 3 — non-neural four-tap baselines |
| 5_snr.csv, 5_snr.png | Table 4 — added Gaussian noise |
| 5_poisson.csv | Table 5 — Poisson-arrival test |
| 5_summary.json (kernel_mae_ch, empirical_mae_ch) | isolated-height MAE for the analytic and empirical templates (Table 6) |

Supporting files copied here include 5_dt_sweep.csv, 5_heatmap.csv, 5_fusion.json, peak_metrics.csv and peak_n8_metrics.csv.

Not produced by the launcher (no public script in this tree): Fig. 5 (word length) and Tables 7–8 (fixed-point emulation; individual versus segment split).

A timed run on HsmPc1 (Windows, Python 3.13.1) finished in 42 seconds on 1 Dec 2026 (Asia/Calcutta).
