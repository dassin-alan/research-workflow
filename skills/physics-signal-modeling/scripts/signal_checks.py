"""Deterministic verification checks for physics, signal, and causal modeling.

Functions can be imported into project test suites or executed via `--self-test`.
Requires NumPy 2.x.
"""
from __future__ import annotations

import argparse
import sys
from typing import Callable

import numpy as np


def check_flow_conservation(
    t: np.ndarray,
    V_obs: np.ndarray,
    q_hat: np.ndarray,
    tol: float = 1e-5,
) -> tuple[bool, dict]:
    """Verify non-negativity of flow rate q_hat and integral conservation against V_obs."""
    t_arr = np.asarray(t, dtype=float)
    V_arr = np.asarray(V_obs, dtype=float)
    q_arr = np.asarray(q_hat, dtype=float)
    if not (t_arr.shape == V_arr.shape == q_arr.shape and t_arr.ndim == 1 and len(t_arr) >= 2):
        raise ValueError("t, V_obs, and q_hat must be 1D arrays of equal length >= 2")

    if not np.isfinite([t_arr, V_arr, q_arr]).all() or np.any(np.diff(t_arr) <= 0):
        raise ValueError("Use finite observations with strictly increasing timestamps")
    min_q = float(np.min(q_arr))
    expected_dv = float(V_arr[-1] - V_arr[0])
    integral_dv = float(np.trapezoid(q_arr, t_arr))
    abs_err = abs(integral_dv - expected_dv)
    rel_err = abs_err / max(abs(expected_dv), 1.0)
    passed = (min_q >= -1e-9) and (rel_err <= tol)
    return passed, {
        "min_flow": min_q,
        "expected_dV": expected_dv,
        "integrated_dV": integral_dv,
        "abs_error": abs_err,
        "rel_error": rel_err,
    }


def check_censoring_lower_bound(
    raw: np.ndarray,
    recon: np.ndarray,
    sat_value: float = 65535.0,
    tol: float = 1e-6,
) -> tuple[bool, dict]:
    """Verify 100% of right-censored cells satisfy recon >= sat_value - tol."""
    raw_arr = np.asarray(raw, dtype=float)
    rec_arr = np.asarray(recon, dtype=float)
    if raw_arr.shape != rec_arr.shape:
        raise ValueError("raw and recon must have identical shapes")

    if not (np.isfinite(raw_arr).all() and np.isfinite(rec_arr).all() and np.isfinite(sat_value)):
        raise ValueError("Handle missing or nonfinite values before checking saturation")
    mask = raw_arr == sat_value
    count = int(np.sum(mask))
    if count == 0:
        return True, {"saturated_count": 0, "violations": 0, "min_recon_at_sat": None}
    sat_recon = rec_arr[mask]
    violations = int(np.sum(sat_recon < sat_value - tol))
    return violations == 0, {
        "saturated_count": count,
        "violations": violations,
        "min_recon_at_sat": float(np.min(sat_recon)),
    }


def check_causal_invariance(
    predict_fn: Callable[[np.ndarray], np.ndarray],
    X_series: np.ndarray,
    split_idx: int,
    perturb_value: float = 1e6,
    tol: float = 1e-10,
) -> tuple[bool, dict]:
    """Perturb all inputs strictly after split_idx and verify predictions <= split_idx are unchanged."""
    X_orig = np.asarray(X_series, dtype=float)
    if not (0 <= split_idx < len(X_orig) - 1):
        raise ValueError("split_idx must satisfy 0 <= split_idx < len(X_series) - 1")

    pred_orig = np.array(predict_fn(X_orig.copy()), dtype=float, copy=True)
    X_pert = X_orig.copy()
    X_pert[split_idx + 1:] = perturb_value
    pred_pert = np.asarray(predict_fn(X_pert), dtype=float)

    if pred_orig.shape != pred_pert.shape or not pred_orig.ndim or len(pred_orig) != len(X_orig):
        raise ValueError("Predictors must return aligned outputs, one per time step")
    prefix_diff = np.abs(pred_orig[: split_idx + 1] - pred_pert[: split_idx + 1])
    max_diff = float(np.max(prefix_diff))
    return max_diff <= tol, {"split_idx": split_idx, "max_prefix_diff": max_diff}


def detect_staircase_gaps(
    V: np.ndarray,
    normal_step_max: float = 6.5,
    gap_threshold: float = 12.0,
) -> dict:
    """Summarize register update cadence, beat-aliasing double steps, and acquisition gaps."""
    V_arr = np.asarray(V, dtype=float)
    if V_arr.ndim != 1 or not np.isfinite(V_arr).all() or not 0 < normal_step_max < gap_threshold:
        raise ValueError("Expected a finite 1D series and increasing positive thresholds")
    dV = np.diff(V_arr)
    neg = np.where(dV < -1e-9)[0]
    zero_steps = int(np.sum(np.abs(dV) <= 1e-9))
    normal_steps = int(np.sum((dV > 1e-9) & (dV <= normal_step_max)))
    beat_steps = int(np.sum((dV > normal_step_max) & (dV <= gap_threshold)))
    gap_indices = np.where(dV > gap_threshold)[0].tolist()
    return {
        "total_intervals": int(len(dV)),
        "negative_reversals": neg.tolist(),
        "zero_hold_intervals": zero_steps,
        "normal_update_intervals": normal_steps,
        "beat_double_intervals": beat_steps,
        "gap_indices": gap_indices,
        "max_jump": float(np.max(dV)) if len(dV) else 0.0,
    }


def run_self_test() -> int:
    """Run deterministic self-tests for all four signal verification helpers."""
    t = np.linspace(0.0, 10.0, 21)
    q = np.full_like(t, 4.5)
    V = 2.0 + 4.5 * t
    ok1, info1 = check_flow_conservation(t, V, q)
    assert ok1, f"flow conservation failed: {info1}"

    raw = np.array([[100.0, 65535.0], [65535.0, 500.0]])
    rec_good = np.array([[102.0, 68000.0], [65535.0, 498.0]])
    rec_bad = np.array([[102.0, 64000.0], [65535.0, 498.0]])
    ok2, _ = check_censoring_lower_bound(raw, rec_good)
    bad2, _ = check_censoring_lower_bound(raw, rec_bad)
    assert ok2 and not bad2, "censoring check failed"

    def causal_ma(x: np.ndarray) -> np.ndarray:
        return np.array([x[max(0, i - 2): i + 1].mean() for i in range(len(x))])

    def leaky_ma(x: np.ndarray) -> np.ndarray:
        return np.convolve(np.pad(x, 1, mode="edge"), np.ones(3) / 3.0, mode="valid")

    x = np.arange(10, dtype=float)
    ok3, _ = check_causal_invariance(causal_ma, x, split_idx=4)
    bad3, _ = check_causal_invariance(leaky_ma, x, split_idx=4)
    assert ok3 and not bad3, "causal invariance check failed"

    stair = np.array([0.0, 0.0, 4.7, 4.7, 14.2, 30.0])
    gaps = detect_staircase_gaps(stair)
    assert gaps["beat_double_intervals"] == 1 and gaps["gap_indices"] == [4], f"gap check failed: {gaps}"

    print("PASS: physics-signal-modeling signal_checks --self-test passed all 4 assertions.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Physics and signal modeling verification helpers.")
    ap.add_argument("--self-test", action="store_true", help="Run built-in deterministic self-tests.")
    args = ap.parse_args()
    if args.self_test:
        if not __debug__:
            ap.error("Self-tests require assertions. Remove -O or PYTHONOPTIMIZE.")
        return run_self_test()
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
