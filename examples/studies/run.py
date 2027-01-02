"""Four reproducible studies. The optional peer audits never execute generated code."""
import argparse
import hashlib
import json
import platform
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SOURCE = "edaab8dfc48848ea571ef6329153d58e4fb1679ed7e5e0aba4e4c754467d9308"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(data, str):
        data = json.dumps(data, indent=2, allow_nan=False) + "\n"
    path.write_text(data, encoding="utf-8", newline="\n")


def predict(x, y, train, test):
    design = np.column_stack((np.ones(len(x)), x))
    beta = np.linalg.lstsq(design[train], y[train], rcond=None)[0]
    return design[test] @ beta


def sensor(path):
    rng = np.random.default_rng(74)
    t = np.arange(1000)
    probe = np.sin(t[::5] / 25) + rng.normal(0, .24, 200)
    held = probe[t // 5]
    drive = held[np.maximum(t - 7, 0)]
    mode = (t >= 750).astype(int)
    volts = 2 + 1.3 * drive + mode * .75 + rng.normal(0, .08, len(t))
    recorded = np.minimum(3.5, volts)
    data = np.column_stack((t, np.where(t % 5 == 0, held, np.nan), mode, recorded))
    np.savetxt(path / "sensor.csv", data, header="tick,probe,mode,recorded_V", delimiter=",", comments="")
    rows = np.arange(7, len(t))
    random = rng.permutation(rows)
    scores = {}
    for name, fit, test in (("chronological", rows[:-250], rows[-250:]),
                            ("random", random[:-250], random[-250:])):
        for model, x in (("current", held), ("aligned", drive),
                         ("invalid_delayed_label", recorded)):
            # The label arrives a tick after prediction. Never use it in a deployable model.
            pred = np.minimum(3.5, predict(x, recorded, fit, test))
            scores[name + "_" + model] = float(np.sqrt(np.mean((pred - recorded[test]) ** 2)))
    return dict(clipped=int(sum(recorded == 3.5)), rmse_V=scores,
                scope="Synthetic. A held probe and a seven-tick lag predict clipped readings. "
                      "The random split mixes regimes. Delayed labels are unavailable at prediction.")


def concrete(path):
    src = HERE / "concrete.csv"
    if sha(src) != SOURCE:
        raise ValueError("unexpected dataset bytes")
    raw = np.loadtxt(src, skiprows=1, delimiter=",")
    if raw.shape != (1030, 9) or not np.isfinite(raw).all():
        raise ValueError("check missing values or row count")
    x, row = np.unique(raw, axis=0, return_index=True)
    mixtures, groups = np.unique(x[:, :7], axis=0, return_inverse=True)
    groups = groups.ravel()
    # Hold out the high-slag tail of the formulation distribution.
    limit = np.quantile(mixtures[:, 1], .8)
    test = x[:, 1] >= limit
    y = x[:, -1]
    features = np.column_stack((x[:, :7], np.log(x[:, 7])))
    pred = predict(features, y, ~test, test)
    errors = np.abs(pred - y[test])
    rng = np.random.default_rng(165)
    shuffled = rng.permutation(len(y))
    a, b = np.split(shuffled, [int((~test).sum())])
    overlap = np.intersect1d(groups[a], groups[b])
    blocks = [errors[groups[test] == i] for i in np.unique(groups[test])]
    # Cluster bootstrap of the row-weighted test error, conditional on the fitted model.
    index = rng.integers(len(blocks), size=(1000, len(blocks)))
    boot = np.array([g.sum() for g in blocks])[index].sum(1) / np.array([len(g) for g in blocks])[index].sum(1)
    np.savetxt(path / "predictions.csv", np.column_stack((row[test] + 2, groups[test], y[test], pred)),
               delimiter=",", header="source_line,mixture,MPa,estimate", comments="")
    np.savetxt(path / "split.csv", np.column_stack((row + 2, groups, test.astype(int))),
               delimiter=",", header="source_line,mixture,test", comments="", fmt="%d")
    return dict(source=SOURCE, removed_duplicates=len(raw) - len(y), groups=len(mixtures),
                slag_threshold=float(limit), test_rows=len(pred), test_groups=len(blocks),
                shared_groups=len(np.intersect1d(groups[~test], groups[test])),
                random_shared_groups=len(overlap), mae_MPa=float(errors.mean()),
                random_mae_MPa=float(abs(predict(features, y, a, b) - y[b]).mean()),
                median_baseline_MPa=float(abs(np.median(y[~test]) - y[test]).mean()),
                conditional_interval_MPa=np.quantile(boot, [.025, .975]).tolist(),
                scope="UCI. A high-slag holdout within one dataset. No external laboratory validation. "
                      "Exact duplicate removal is a sensitivity choice. Composition equality is a proxy for identity.")


def cooling(path):
    t = np.linspace(0, 16, 81)
    grid = np.linspace(1, 10, 901)
    response = 20 + 60 * np.exp(-t / 4)
    curves = 20 + 60 * np.exp(-t / grid[:, None])
    rng = np.random.default_rng(42)
    result = {}
    for sigma in (.2, 2):
        observed = response + rng.normal(0, sigma, len(t))
        np.savetxt(path / f"cooling-{sigma}.csv", np.column_stack((t, observed)),
                   delimiter=",", header="seconds,degC", comments="")
        sse = np.square(curves - observed).sum(1)
        # One fitted parameter, known independent Gaussian sensor noise.
        accepted = grid[sse <= sse.min() + 3.84146 * sigma**2]
        wrong = np.polyval(np.polyfit(t, observed, 1), t)
        result[str(sigma)] = dict(tau_s=float(grid[sse.argmin()]), profile95_s=[float(accepted.min()), float(accepted.max())],
                                  mse=float(sse.min() / len(t)), linear_mse=float(np.mean((wrong - observed)**2)))
    return dict(noise=result, truth_s=4,
                scope="Synthetic exponential relaxation. Fixed ambient and initial temperatures. "
                      "At t=0 every time constant predicts 80 C, so that sample alone cannot identify tau. "
                      "Profile intervals are approximate and conditional on known Gaussian noise.")


def audit(path):
    # A separate, synthetic test batch with an excluded calibration run.
    values = np.random.default_rng(71).permutation(100)
    hits = int(sum(values < 73))
    write(path / "counts.csv", "run_id,group,hits,attempts\n" +
          "".join(f"batch-7,test,{int(v < 73)},1\n" for v in values) + "batch-7,calibration,10,10\n")
    write(path / "paper.md", "# Detector check (synthetic)\n\n## Methods\n\n"
          "Count one binary outcome per test row. Exclude the calibration batch.\n\n## Results\n\n"
          f"The test batch detected {hits}%<!-- claim:C1 --> of its trials.\n\n"
          "![F1](rate.svg)\n\n## Limits\n\nThe designed prevalence cannot predict field performance.\n")
    write(path / "plot.py", '''import csv
from pathlib import Path

with Path(__file__).with_name("counts.csv").open(encoding="utf8") as stream:
    rows = [r for r in csv.DictReader(stream) if r["group"] == "test"]
rate = 100 * sum(int(r["hits"]) for r in rows) / sum(int(r["attempts"]) for r in rows)
print(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 60"><title>Test detections</title><rect width="{rate * 3}" height="32" fill="#096b72"/><text y="52">Test detection {rate:.0f}%</text></svg>')
''')
    write(path / "rate.svg", f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 60"><title>Test detections</title><rect width="{hits * 3.0}" height="32" fill="#096b72"/><text y="52">Test detection {hits}%</text></svg>\n')
    files = {k: dict(path=v, sha256=sha(path / v)) for k, v in
             dict(counts="counts.csv", plot="plot.py", chart="rate.svg").items()}
    claim = dict(id="C1", section="Results", source="counts", scope="Test batch only",
                 where={"group": "test"}, op="ratio", numerator="hits", denominator="attempts",
                 counts=[hits, 100], n=100, value=str(hits / 100), unit="%", display=f"{hits}%")
    figure = dict(id="F1", artifact="chart", script="plot", inputs=["counts"],
                  built_from={k: files[k]["sha256"] for k in ("counts", "plot")})
    write(path / "trace.json", dict(version=1, run_id="batch-7", dependencies={"python": platform.python_version()},
                                   files=files, claims=[claim], figures=[figure]))
    context = dict(entity="detector", sample="test", metric="detection", kind="measurement",
                   conditions={"batch": "7"})
    record = dict(id="E1", source="counts.csv", locator="test", quantity={"value": str(hits/100), "unit": "1"}, **context)
    write(path / "evidence.json", dict(study="batch-7", records=[record]))
    for filename, value in (("guard", str(hits)), ("challenge", str(hits/100))):
        reported = dict(id="C1", refs=["E1"], stance="assertion", quantity={"value": value, "unit": "%"}, **context)
        write(path / (filename + ".json"), dict(version=1, study="batch-7", sha256=sha(path / "evidence.json"),
                                              claims=[reported]))
    return dict(test_hits=hits, excluded_calibration=10, scope="The challenge confuses a fraction with a percent.")


def main(out):
    out.mkdir(parents=True, exist_ok=False)
    for key, study in [("A", sensor), ("B", concrete), ("C", cooling), ("D", audit)]:
        folder = out / key
        folder.mkdir()
        result = study(folder)
        write(folder / "result.json", result)
        if key != "D":
            write(folder / "report.md", f"# {study.__name__}\n\n{result['scope']}\n\n~~~json\n" +
                  json.dumps(result, indent=2) + "\n~~~\n")
    write(out / "manifest.json", dict(python=platform.python_version(), numpy=np.__version__, script=sha(Path(__file__)),
          inputs={"concrete.csv": SOURCE}, files={f.relative_to(out).as_posix(): sha(f) for f in sorted(out.rglob("*")) if f.is_file()}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path, help="new directory")
    main(parser.parse_args().output)
