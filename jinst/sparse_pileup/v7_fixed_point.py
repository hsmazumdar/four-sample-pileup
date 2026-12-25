"""V7: fixed-point emulation of the online path (no FPGA, Python only).

Answers the referee question "does it still work in integer arithmetic?".

Pile-up 4-5-1:
  * inputs are already 12-bit ADC codes (exact);
  * weights rounded to `bits`-bit signed fixed point, one binary point per
    layer chosen from the largest |weight| of that layer;
  * accumulators are wide (no rounding inside the MAC), as in a DSP slice;
  * sigmoid is a look-up table of 2**min(bits, 10) entries over [-10, +10],
    output rounded to `bits` fractional bits.

OT-LS height:
  * Phi table rounded to `bits` fractional bits;
  * 1/(Phi.Phi) per phase stored as a `bits`-bit mantissa (precomputed);
  * A = (Phi.y) * inv_den ; residual = y.y - A*(Phi.y).

Also returns the exact operation count of the online path.
"""

from __future__ import annotations

import math

import numpy as np

from sparse_pileup.constants import CLIP_PRE, N_HIDDEN, N_SAMPLES
from sparse_pileup.ls_peak import LsPeakEstimator
from sparse_pileup.mlp import SmallMLP


def _frac_bits(maxabs: float, bits: int) -> int:
    int_bits = 0 if maxabs < 1.0 else int(math.ceil(math.log2(maxabs + 1e-12)))
    return bits - 1 - int_bits


def q_signed(x: np.ndarray, bits: int, frac: int) -> np.ndarray:
    scale = float(2 ** frac)
    lim = 2 ** (bits - 1) - 1
    return np.clip(np.round(np.asarray(x, dtype=np.float64) * scale), -lim - 1, lim) / scale


def q_unsigned_frac(x: np.ndarray, bits: int) -> np.ndarray:
    scale = float(2 ** bits)
    return np.clip(np.round(np.asarray(x, dtype=np.float64) * scale), 0, 2 ** bits - 1) / scale


def q_mantissa(x: np.ndarray, bits: int) -> np.ndarray:
    """Relative precision: keep `bits` significant bits (floating mantissa)."""
    x = np.asarray(x, dtype=np.float64)
    out = np.zeros_like(x)
    nz = x != 0
    e = np.floor(np.log2(np.abs(x[nz])))
    scale = 2.0 ** (bits - 1 - e)
    out[nz] = np.round(x[nz] * scale) / scale
    return out


class FixedPointMLP:
    def __init__(self, net: SmallMLP, bits: int) -> None:
        self.bits = int(bits)
        f1 = _frac_bits(float(np.max(np.abs(net.wij))), bits)
        f2 = _frac_bits(float(np.max(np.abs(net.wjk))), bits)
        self.wij = q_signed(net.wij, bits, f1)
        self.wjk = q_signed(net.wjk, bits, f2)
        self.frac = (f1, f2)
        n_lut = 2 ** min(bits, 10)
        self.lut_x = np.linspace(-CLIP_PRE, CLIP_PRE, n_lut)
        self.lut_y = q_unsigned_frac(1.0 / (1.0 + np.exp(-self.lut_x)), bits)
        self._step = (2.0 * CLIP_PRE) / (n_lut - 1)

    def _sig(self, x: np.ndarray) -> np.ndarray:
        z = np.clip(x, -CLIP_PRE, CLIP_PRE)
        idx = np.round((z + CLIP_PRE) / self._step).astype(int)
        return self.lut_y[idx]

    def forward(self, samples: np.ndarray) -> float:
        yi = np.append(np.asarray(samples, dtype=np.float64).reshape(N_SAMPLES), 1.0)
        yj = np.append(self._sig(yi @ self.wij), 1.0)
        return float(self._sig(np.array([yj @ self.wjk[:, 0]]))[0])


class FixedPointLS:
    def __init__(self, est: LsPeakEstimator, bits: int) -> None:
        self.bits = int(bits)
        self.pedestal = est.pedestal
        self.phi = q_unsigned_frac(est._phi, bits)
        den = np.sum(self.phi * self.phi, axis=1)
        self.inv_den = np.where(den > 1e-12, q_mantissa(1.0 / np.maximum(den, 1e-12), bits), 0.0)

    def estimate(self, samples: np.ndarray) -> float:
        y = np.asarray(samples, dtype=np.float64) - self.pedestal
        num = self.phi @ y
        a = num * self.inv_den
        j = float(y @ y) - a * num
        k = int(np.argmin(j))
        return float(a[k])


def operation_count(est: LsPeakEstimator) -> dict:
    n_delta = int(est.deltas.size)
    pile_mac = (N_SAMPLES + 1) * N_HIDDEN + (N_HIDDEN + 1)
    # per phase: 4 MAC for Phi.y, 1 multiply for A, 1 multiply for A*(Phi.y)
    ls_mult = 4 + n_delta * (N_SAMPLES + 2)
    out = {
        "pileup_mac": pile_mac,
        "pileup_sigmoid_lut": N_HIDDEN + 1,
        "ls_phases": n_delta,
        "ls_multiplies": ls_mult,
        "ls_compares": n_delta - 1,
        "table_words_phi": n_delta * N_SAMPLES,
        "table_words_inv_den": n_delta,
    }
    for lanes in (1, 4, 16):
        cyc = math.ceil(pile_mac / lanes) + math.ceil(ls_mult / lanes)
        out[f"cycles_{lanes}_mac"] = cyc
        out[f"us_at_100MHz_{lanes}_mac"] = cyc / 100.0
    return out
