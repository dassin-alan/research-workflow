import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class Studies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.out = Path(tmp.name) / "study"
        subprocess.run([sys.executable, ROOT / "examples/studies/run.py", cls.out], check=True)

    def result(self, case):
        return json.loads((self.out / case / "result.json").read_text(encoding="utf8"))

    def test_delayed_label_is_a_trap(self):
        data = self.result("A")
        self.assertEqual(data["clipped"], 131)
        rmse = data["rmse_V"]
        self.assertLess(rmse["chronological_invalid_delayed_label"], 1e-10)
        self.assertGreater(rmse["chronological_aligned"], rmse["random_aligned"])

    def test_recompute_out_of_group(self):
        data = self.result("B")
        with (self.out / "B/split.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        groups = [{row["mixture"] for row in rows if row["test"] == side} for side in ("0", "1")]
        self.assertFalse(groups[0] & groups[1])
        self.assertEqual(len(rows), 1005)
        self.assertEqual(len(groups[1]), 86)
        with (self.out / "B/predictions.csv").open() as stream:
            errors = [abs(float(row["MPa"]) - float(row["estimate"])) for row in csv.DictReader(stream)]
        self.assertEqual(len(errors), 177)
        self.assertAlmostEqual(sum(errors) / len(errors), data["mae_MPa"])
        self.assertAlmostEqual(data["mae_MPa"], 7.462, places=3)
        self.assertGreater(data["random_shared_groups"], 0)

    def test_noise_broadens_interval(self):
        widths = []
        for entry in self.result("C")["noise"].values():
            low, high = entry["profile95_s"]
            widths.append(high - low)
            self.assertLess(entry["mse"], entry["linear_mse"])
            self.assertLess(abs(entry["tau_s"] - 4), .1)
        self.assertLess(*widths)

    def test_audit(self):
        path = self.out / "D"
        args = [sys.executable, ROOT / "skills/evidence-guard/scripts/check.py", "--root", path]
        subprocess.run(args, check=True)
        self.assertEqual(subprocess.run(args + ["--challenge"]).returncode, 2)
        with (path / "counts.csv").open() as stream:
            rows = [r for r in csv.DictReader(stream) if r["group"] == "test"]
        self.assertEqual(sum(int(r["hits"]) for r in rows), 73)
        artifact = subprocess.check_output([sys.executable, path / "plot.py"], text=True)
        self.assertEqual(artifact, (path / "rate.svg").read_text())
