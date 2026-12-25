"""V7: segment-held-out library split.

V5 split the 2 878 isolated Fe-55 snippets by *pulse*: train, validation
and test never share a pulse, but they can share a recording segment
(same baseline level, drift and noise conditions). V7 splits by whole
*segment*: every pulse of a given segment goes to exactly one of
train / validation / test.

``install()`` replaces ``PulseLibrary.split`` so every caller
(dataset.generate_events, real_superpose.library_for_split, ...) uses the
segment split without editing the V5 modules.
"""

from __future__ import annotations

from collections import defaultdict

import numpy as np

from sparse_pileup.constants import REAL_LIBRARY_TRAIN_FRAC, REAL_LIBRARY_VAL_FRAC
from sparse_pileup.real_pulse_lib import PulseLibrary

_ORIGINAL_SPLIT = PulseLibrary.split


def segment_split(self: PulseLibrary, seed: int):
    """Assign whole segments to train / val / test (about 60 / 20 / 20 % of pulses)."""
    by_seg: dict[int, list] = defaultdict(list)
    for s in self.snippets:
        by_seg[int(s.segment_index)].append(s)
    segs = sorted(by_seg)
    rng = np.random.default_rng(seed)
    order = [segs[i] for i in rng.permutation(len(segs))]
    n = len(self.snippets)
    want_tr = REAL_LIBRARY_TRAIN_FRAC * n
    want_va = REAL_LIBRARY_VAL_FRAC * n
    tr, va, te = [], [], []
    tr_seg, va_seg, te_seg = [], [], []
    for seg in order:
        if len(tr) < want_tr:
            tr.extend(by_seg[seg]); tr_seg.append(seg)
        elif len(va) < want_va:
            va.extend(by_seg[seg]); va_seg.append(seg)
        else:
            te.extend(by_seg[seg]); te_seg.append(seg)
    if not tr or not va or not te:
        raise RuntimeError(f"segment split too small: {n} snippets, {len(segs)} segments")
    out = (PulseLibrary(tr), PulseLibrary(va), PulseLibrary(te))
    for lib, ss in zip(out, (tr_seg, va_seg, te_seg)):
        lib.segments = sorted(ss)  # type: ignore[attr-defined]
    return out


def install() -> None:
    PulseLibrary.split = segment_split  # type: ignore[assignment]


def uninstall() -> None:
    PulseLibrary.split = _ORIGINAL_SPLIT  # type: ignore[assignment]
