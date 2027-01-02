"""Read an existing run as data. Never import the generator or execute archive code."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent


def require(condition, label):
    if not condition:
        raise ValueError(label)


def close(actual, expected, label):
    require(np.allclose(actual, expected, rtol=1e-8, atol=1e-9), label)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def table(path):
    return np.loadtxt(path, skiprows=1, delimiter=",")


def inventory(out):
    meta = read(out / "manifest.json")
    require(meta["script"] == digest(HERE / "run.py"), "generator revision")
    require(meta["inputs"]["concrete.csv"] == digest(HERE / "concrete.csv"), "dataset revision")
    entries = list(out.rglob("*"))
    require(not any(f.is_symlink() for f in entries), "inventory link")
    files = {f.relative_to(out).as_posix(): digest(f) for f in entries
             if f.is_file() and f != out / "manifest.json"}
    require(files == meta["files"], "inventory mismatch")


def sensor(folder):
    result = read(folder / "result.json")
    t, probe, mode, volts = table(folder / "sensor.csv").T
    require(np.array_equal(t, np.arange(1000)), "A/timeline")
    require(np.array_equal(mode, t >= 750), "A/regime")
    require(np.array_equal(np.isfinite(probe), t % 5 == 0), "A/probe cadence")
    require(np.count_nonzero(volts == 3.5) == result["clipped"], "A/clipped")
    held = [probe[i - i % 5] for i in range(len(probe))]
    for label, lag in (("current", 0), ("aligned", 7)):
        # Scalar centered covariance, independent of the generator's matrix fit.
        x = np.array(held)[np.arange(7, 1000) - lag]
        fit = x[:-250]
        y = volts[7:750]
        beta = np.dot(fit - fit.mean(), y - y.mean()) / np.sum((fit - fit.mean())**2)
        fitted = np.minimum(3.5, y.mean() + beta * (x[-250:] - fit.mean()))
        rmse = math.sqrt(np.mean((fitted - volts[750:])**2))
        close(result["rmse_V"]["chronological_" + label], rmse, "A/" + label)


def concrete(folder):
    result = read(folder / "result.json")
    raw = table(HERE / "concrete.csv")
    first = {}
    for i, row in enumerate(raw, start=2):
        first.setdefault(tuple(row), i)
    mixtures = sorted({r[:7] for r in first})
    group = {mix: i for i, mix in enumerate(mixtures)}
    cutoff = np.percentile([mix[1] for mix in mixtures], 80)
    rows = sorted(first)
    split = np.array([(first[r], group[r[:7]], int(r[1] >= cutoff)) for r in rows])
    require(np.array_equal(split, table(folder / "split.csv")), "B/split")
    test = split[:, 2] == 1
    train = ~test
    require(not set(split[train, 1]) & set(split[test, 1]), "B/shared")
    require(result["shared_groups"] == 0 and result["test_groups"] == len(set(split[test, 1])), "B/groups")
    require(result["test_rows"] == sum(test) and result["removed_duplicates"] == len(raw)-len(rows), "B/rows")
    close(result["slag_threshold"], cutoff, "B/threshold")
    x = np.array([[1., *r[:7], math.log(r[7])] for r in rows])
    y = np.array([r[-1] for r in rows])
    q, r = np.linalg.qr(x[train], mode="reduced")
    fitted = x[test] @ np.linalg.solve(r, q.T @ y[train])
    expected = np.column_stack((split[test, :2], y[test], fitted))
    predictions = table(folder / "predictions.csv")
    require(predictions.shape == expected.shape, "B/prediction count")
    close(predictions, expected, "B/predictions")
    close(result["mae_MPa"], np.mean(abs(fitted - y[test])), "B/mae_MPa")
    close(result["median_baseline_MPa"], np.mean(abs(np.median(y[train]) - y[test])), "B/baseline")
    # Give each mixture one vote, even if its strength was observed at several ages.
    errors = abs(fitted - y[test])
    ids = split[test, 1]
    return np.mean([errors[ids == i].mean() for i in sorted(set(ids))])


def cooling(folder):
    result = read(folder / "result.json")
    require(result["truth_s"] == 4, "C/truth_s")
    for label in ("0.2", "2"):
        t, observed = table(folder / ("cooling-" + label + ".csv")).T
        errors = {k / 100: math.fsum((v - 20 - 60 * math.exp(-s / (k / 100)))**2
                                     for s, v in zip(t, observed)) for k in range(100, 1001)}
        best = min(errors, key=errors.get)
        accepted = [tau for tau, sse in errors.items() if sse-errors[best] <= 3.84146 * float(label)**2]
        data = result["noise"][label]
        close(data["tau_s"], best, "C/tau")
        close(data["mse"], errors[best]/len(t), "C/mse")
        close(data["profile95_s"], [min(accepted), max(accepted)], "C/profile")


def claim(folder):
    with (folder / "counts.csv").open(encoding="utf-8", newline="") as stream:
        rows = [r for r in csv.DictReader(stream) if r["group"] == "test"]
    n = sum(int(r["attempts"]) for r in rows)
    hits = sum(int(r["hits"]) for r in rows)
    require(n == 100 and hits == read(folder / "result.json")["test_hits"], "D/test_hits")
    percent = hits * 100 / n
    expected = f"The test batch detected {hits}%<!-- claim:C1 --> of its trials."
    lines = (folder / "paper.md").read_text(encoding="utf-8").splitlines()
    require([line for line in lines if "<!-- claim:C1 -->" in line] == [expected], "D/paper")
    close(float(read(folder / "guard.json")["claims"][0]["quantity"]["value"]), percent, "D/claim")
    require(read(folder / "trace.json")["claims"][0]["counts"] == [hits, n], "D/counts")


def main(out):
    inventory(out)
    sensor(out / "A")
    mixture_mae = concrete(out / "B")
    cooling(out / "C")
    claim(out / "D")
    print(f"PASS A B C D | mixture-weighted MAE {mixture_mae:.6f} MPa")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        main(args.output)
    except (ValueError, OSError, KeyError, TypeError, IndexError, ArithmeticError, np.linalg.LinAlgError) as error:
        print("BLOCKED", error)
        raise SystemExit(2)