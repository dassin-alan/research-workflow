# Four small studies, four ways to mislead a reader

Use Python 3.10+ with NumPy 2.2.6 from the repository root. Choose a fresh directory on every run. No network, user data or external solver is required.

~~~sh
python examples/studies/run.py run01
python examples/studies/recompute.py run01
python skills/evidence-guard/scripts/check.py --root run01/D
python skills/evidence-guard/scripts/check.py --root run01/D --challenge
python ../modeling-workflow-skills/skills/paper-claim-audit/scripts/check.py --root run01/D
~~~

The last command is an optional independent recomputation using [Paper Trace](https://github.com/dassin-alan/modeling-workflow-skills). Expect the recomputation to pass. The two Evidence Guard calls and Paper Trace should yield PASS, BLOCKED (exit 2) and PASS respectively. Preserve the original manifest before auditing modified copies. Generating a new digest for edited data would accept that edit as a new baseline.

| Study | Protocol and result | Counterexample |
| --- | --- | --- |
| A · Sensor | Hold the last available reading at five-tick intervals. Compare current and seven-tick delayed probes with the final 250 readings held out. The output clips at 3.5 V on 131 ticks. Missing probe rows mark unsampled times. | The target becomes available after prediction. Feeding that column back makes error nearly zero. Alignment helps the random split but fails to improve chronological RMSE after a mode change. |
| B · Concrete | Drop 25 exact duplicate rows. Group by the seven ingredient masses. Hold out all formulations in the upper slag quintile. Fit ordinary least squares with those ingredients and log age. The 177 held-out rows span 86 mixtures. MAE is 7.46 MPa against a training-median baseline of 14.07. | A random row split shares 101 mixtures and gives 5.43 MPa. Both distribution and overlap change. The gap cannot isolate leakage. The 1,000 cluster resamples give a conditional 95% percentile interval of 6.29–8.59 MPa for the fixed fit, without uncertainty from refitting. |
| C · Cooling | Fit the time constant on a 0.01 s grid with fixed 80 °C start and 20 °C ambient. Truth is 4 s. At sensor noise 0.2 and 2 °C the estimates are 4.00 and 3.91 s. Use a one-parameter likelihood profile with known noise. | A straight line leaves curvature in the residuals. The initial reading alone is insensitive to the decay time. A single simulated interval cannot establish coverage. |
| D · Claim | Count the test rows of counts.csv. Compare E1 with C1 and recompute the ratio and its chart from 73 successes in 100 trials. Keep calibration rows separate. | The challenge changes 73% to 0.73%. The generated evidence baseline demonstrates the protocol. It has no independent human approval. |

The output includes input identifiers, split rows or raw signals, results, reports, a figure for D and a versioned file inventory. A, C and D are synthetic. These examples have automated checks only. No causal, clinical or production inference follows.

## Independent checks

[Recompute](recompute.py) reads an existing run and the tracked input data. It checks the inventory and the generator revision, then checks selected quantities using separate calculations.

* A uses centered covariance for the chronological regressions.
* B reconstructs the split from the original source rows, solves the fit by QR and checks each held-out prediction. Averaging the errors within each of 86 formulations before averaging across formulations gives 7.21 MPa. Equal weight for each of the 177 observations gives 7.46 MPa. Repeated ages account for the difference in weighting.
* C uses scalar exponentials and a separate sum of squared errors at each time constant.
* D checks the test denominator, count, percentage and the marker in the generated paper.

Run the [negative controls](../../tests/test_study_audit.py) with `python -m unittest discover -s tests -p test_study_audit.py`. They remove a predictions file and change four reported results, updating the inventory in each numerical case. All five modifications must be blocked. The checker does not authenticate the archive or independently reproduce the random split and bootstrap interval. Retain an external reference to the original manifest for provenance.

## Data credit

Yeh, I. (1998). [Concrete Compressive Strength](https://doi.org/10.24432/C5PK67) [Dataset]. UCI Machine Learning Repository. Distributed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). This attribution applies to concrete.csv. The [source archive](https://archive.ics.uci.edu/static/public/165/concrete+compressive+strength.zip) has SHA-256 `dad85d14de8aee4e07479daa774e6b569a313715b71a3b92c95a07cf91c2c9a7`. The first worksheet of Concrete_Data.xls was converted to UTF-8 CSV with short column names and LF line endings, preserving all 1,030 data rows in source order. The first seven columns are kg/m³, age is in days and strength is MPa. The converted file digest is pinned in run.py.
