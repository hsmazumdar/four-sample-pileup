# Height-matched analysis (release v2.0-JINST)

Code and results for the technical report "Pile-up detection from four samples of a silicon
drift detector pulse: a height-matched test with measured Fe-55 pulses". The manuscript itself
is not in this repository.

## Run

```bash
cd jinst
python -m pip install -r requirements.txt
python run_v9.py            # all experiments, about 1 minute; writes artifacts_v9/
python make_figures_v9.py   # figures 1-6
```

Windows: double-click `run_v9.bat`. The raw recordings are read from `../real_data/sdd_fe55/`.
Tested with Python 3.13, NumPy 2.5 (Linux). Seed and all parameters: dictionary `P` in `run_v9.py`.

## Where the numbers are

| Report item | File in `artifacts_v9/` |
|---|---|
| Fig. 3, section 4.1 | `v9_false_flag_v7net.csv`, `v9_false_flag_by_height.csv` |
| Table 1 | `v9_methods.csv`; last column: section [F] of `v9_report.txt` |
| Fig. 4 | `v9_gap.csv` |
| Fig. 5 | `v9_grid.csv` |
| Section 4.3 | `v9_fixed_point.csv`, `v9_noise.csv`, `v9_height.csv` |
| Fig. 6, Table 2 | `v9_natural.csv`, `v9_natural_events.npz` |
| Section 4.5 | `v9_window.csv` |
| Everything, with network weights and thresholds | `v9_summary.json` |

`weights_v7/` holds the earlier network trained only at Fe-55 heights (section 4.1).

## Limits and history

- Pairs are constructed from measured pulses, except eight natural overlaps found in the recordings.
- Pulses 1849 and 3189 of the snippet library each contain a second real pulse; `run_v9.py` excludes them.
- `pilots_v9.zip` holds the first two pilot runs (simpler noise model; at first one threshold for all heights).
  All runs used the same test segments.
