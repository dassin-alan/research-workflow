---
name: physics-signal-modeling
description: >-
  Domain modeling specialist for physical, industrial, and engineering signal problems:
  spectroscopy, sensor saturation/right-censoring, multi-rate staircase differentiation,
  time-delay and system identification under weak excitation or regime confounding,
  ODE/PDE inverse problems, and strict causal online soft-sensing across small unit clusters.
  Use whenever a modeling task involves continuous signal reconstruction from noisy/censored
  measurements, numerical differentiation of cumulative logs, lag estimation, or real-time
  physical-sensor fusion.
---

# Physics, Signal Processing & System Identification

This skill works independently. If the project uses `mathematical-modeling-workflow`, carry the measurement assumptions into its validation plan. Use only authorized observations or clearly identified synthetic examples. The numerical thresholds below are starting points for the examples. Calibrate them to the instrument, units, sampling clock and held-out data.

## Module 1: Multi-Rate Sampling & Conserved Regularized Differentiation

1. **Diagnose clock aliasing vs. frame drops first**:
   - Inspect non-zero step histograms of cumulative logs $V(t)$ (e.g., PLC integration ticks at ~1 s polled asynchronously at ~0.5 s produce periodic `2x` beat steps).
   - Separate normal beat aliasing from true acquisition gaps (`ΔV` exceeding 2–3x typical step or synchronized signal drops). Never compute derivatives across true acquisition gaps without splitting segments.
2. **Avoid differentiating update-node PCHIP directly**:
   - PCHIP guarantees monotonicity of $\widehat{V}(t)$, **not** smooth derivatives; asynchronous beat steps create severe periodic oscillation spikes in $d\widehat{V}/dt$.
3. **Recommended Main Method — Constrained Integral-Conserving Spline Inversion**:
   - Fit only on actual register-update timestamps $\mathcal{U}$ (dropping zero-change hold rows).
   - Parameterize non-negative rate $q(t) = \sum_m \theta_m B_m(t)$ ($\theta_m \ge 0$) and reconstruct $\widehat{V}(t) = V(t_a) + \int_{t_a}^t q(u)\,du$.
   - Minimize $\sum_{t_k \in \mathcal{U}} (V(t_k) - \widehat{V}(t_k))^2 + \lambda \int (q'(t))^2 dt$ subject to $\theta_m \ge 0$ and $\widehat{V}(t_b) = V(t_b)$ (select $\lambda$ via GCV; compare TV penalty if sharp step ramps dominate).

## Module 2: Right-Censored / Saturated Sensor Reconstruction & Peak Preservation

1. **Classify anomalies by physical mechanism**:
   - `REDUNDANT`: instrument edge channels that repeat identically.
   - `CENSORED`: ADC full-scale saturation (e.g., $2^{16}-1 = 65535$). Treat as right-censored inequality $I_{\text{true}} \ge I_{\max}$, **never** as ordinary missing values (linear interpolation underestimates peak heights).
   - `SPIKE` vs **Real Narrow Peaks**: separate isolated 1-pixel glitches from persistent physical emission lines (narrow in $\lambda$ but recurring stably across $\ge 5$ consecutive frames at the same wavelength).
2. **Peak-Preserving Right-Censored Low-Rank Spline**:
   - Decompose $\widehat{I}(t,\lambda) = \mu(\lambda) + \sum_{r=1}^R a_r(t) b_r(\lambda)$ with smooth B-splines in $t$ and peak-preserving PCHIP/empirical bases in $\lambda$ (avoid broad smoothing across $\lambda$).
   - Penalize saturated cells via one-sided Tobit/hinge loss $\lambda_{\text{sat}} \sum_{(i,j)\in\Omega_{\text{sat}}} [\max(0, I_{\max} - \widehat{I}(t_i,\lambda_j))]^2$.
   - Flag frames with heavy band saturation (e.g., $>40\%$) as high-uncertainty extrapolation zones.
3. **Mandatory Validation**:
   - Beyond random, temporal-block, and wavelength-block masks, run a **Simulated Clipping Mask** on an unsaturated unit (artificially clip above a threshold like 70% of max and evaluate peak height recovery).

## Module 3: Time-Delay & System Identification Under Weak Excitation

1. **Define identifiability honestly**:
   - Without pipe geometry, gas velocity, and calibration pulses, data identify **effective end-to-end response delay** $\tau_{\text{eff}}$ (reaction + transport + analyzer response), not pure pipe transit time.
   - Estimate delays per target species separately when secondary reactions or onset phase shifts exist.
2. **Combine dual excitation cues**:
   - Pair transient step/ramp events in process inputs ($q(t)$) with corresponding downstream slope inflection points; log unidentifiable events (window clipping, overlap, flat steady-state) explicitly.
   - Where steady-state inputs lack excitation, supplement with **AR(1)-prewhitened causal FIR deconvolution** or windowed cross-correlation using fast auxiliary cues (e.g., real-time mouth spectra transients) with a strict peak-margin criterion (e.g., primary/secondary peak ratio $\ge 1.15$).
3. **Flow-Dependent Delay Validation**:
   - Compare constant lag $\tau_0$, non-parametric monotone decreasing **Isotonic Regression**, and plug-flow physics model $\tau(q) = a + b/q$ ($a, b \ge 0$, Huber loss).
   - Test regime confounding (e.g., low flow appearing only at ignition/end-blow) within homogeneous stages; compute uncertainty via **cluster bootstrap over independent units** (never row-level bootstrap).

## Module 4: Causal Real-Time Fusion & Small-Cluster Generalization

1. **Strict Offline vs. Online Causal Separation**:
   - Never feed bidirectional Q1/Q2 smoothing into Q3 real-time prediction. Causal features at $t$ may only access $\le t$ data and same-frame local spectral neighborhoods.
2. **Domain-Invariant Preprocessing**:
   - Subtract dark baseline (non-emitting UV band) and apply L1 area normalization on the physical wavelength intersection to eliminate soot/dust attenuation and instrument gain shifts across units/equipment groups.
   - Convert ADC saturation into an explicit physical feature (saturated band fraction).
3. **Two-Stage Backbone + Residual Fusion & Hierarchical Shrinkage**:
   - Fit a low-variance physical/stoichiometric backbone first (e.g., cumulative oxygen spline), then predict residuals with low-rank spectral dynamics (`PLSRegression` with 2–4 components or strong `Ridge`, gated by inner-CV shrinkage $\eta \in [0,1]$). Avoid high-variance tree ensembles when independent clusters $N \le 20$.
   - When units split into known equipment/sensor groups (e.g., unit group A vs unit group B), blend global and within-group experts via inner-CV hierarchical shrinkage rather than pure small-group pooling.
   - For sparse feedback under variable delay, maintain a **Causal Prediction Ledger** $(t_{\text{issue}}, t_{\text{target}}, \widehat{y}^0)$ and apply exponential age decay.

## 5. Automated Physics & Causality Checks

Use Python 3.10+ with NumPy 2.x. From this skill directory, run the bundled synthetic checks or import them in tests.

```powershell
python .\scripts\signal_checks.py --self-test
```

See [./scripts/signal_checks.py](./scripts/signal_checks.py) for `check_flow_conservation`, `check_censoring_lower_bound`, `check_causal_invariance`, and `detect_staircase_gaps`.

For a synthetic meter sampled at times `[0, 1, 2]` with readings `[4, 6, 8]`, the constant flow `[2, 2, 2]` conserves total volume. Changing it to `[2, 3, 2]` should fail. This checks the integral over one segment. Split at resets or missing intervals before integration. A perturbation check can reveal leakage at a chosen split but cannot prove causality. Test multiple cutoffs and fit preprocessing only on the past.
