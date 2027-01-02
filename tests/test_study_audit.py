import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


STUDIES = Path(__file__).resolve().parents[1] / "examples/studies"


class Recompute(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        holder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(holder.cleanup)
        cls.folder = Path(holder.name)
        cls.original = cls.folder / "original"
        subprocess.run([sys.executable, STUDIES / "run.py", cls.original], check=True)

    def check(self, directory, code, message):
        result = subprocess.run([sys.executable, STUDIES / "recompute.py", directory],
                                text=True, capture_output=True)
        self.assertEqual(code, result.returncode, result.stderr)
        self.assertIn(message, result.stdout)

    def test_valid_archive(self):
        self.check(self.original, 0, "PASS A B C D")

    def test_missing_file(self):
        out = shutil.copytree(self.original, self.folder / "missing")
        (out / "B/predictions.csv").unlink()
        self.check(out, 2, "inventory")

    def test_modified_reports_even_with_a_new_inventory(self):
        for study, field in [("A", "clipped"), ("B", "mae_MPa"), ("C", "truth_s"), ("D", "test_hits")]:
            with self.subTest(study=study):
                out = shutil.copytree(self.original, self.folder / study)
                target = out / study / "result.json"
                data = json.loads(target.read_text(encoding="utf8"))
                data[field] += 1
                target.write_text(json.dumps(data), encoding="utf8")
                manifest = out / "manifest.json"
                record = json.loads(manifest.read_text(encoding="utf8"))
                record["files"][study + "/result.json"] = hashlib.sha256(target.read_bytes()).hexdigest()
                manifest.write_text(json.dumps(record), encoding="utf8")
                self.check(out, 2, study + "/"+field)