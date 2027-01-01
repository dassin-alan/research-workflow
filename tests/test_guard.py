"""End-to-end checks on disposable synthetic evidence. No network or provider."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / "skills/evidence-guard"
CASES = REPO / "examples/evidence-guard"
EXITS = {"PASS": 0, "REVIEW": 1, "BLOCKED": 2, "UNKNOWN": 3}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class GuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.skill = self.home / "stand alone"
        shutil.copytree(SKILL, self.skill)
        self.load("sensor")

    def load(self, name):
        self.root = self.home / ("研究 " + name)
        shutil.copytree(CASES / name, self.root)
        self.source = self.root / "evidence.json"
        self.path = self.root / "guard.json"
        self.doc = json.loads(self.path.read_bytes())
        self.catalog = json.loads(self.source.read_bytes())
        self.record = self.catalog["records"][0]
        self.claim = self.doc["claims"][0]

    def invoke(self, status, code=None, challenge=False):
        args = [sys.executable, "-B", "-S", self.skill / "scripts/check.py", "--root", self.root,
                "--format", "json"]
        if challenge:
            args.append("--challenge")
        proc = subprocess.run(args, cwd=self.home, capture_output=True, encoding="utf-8")
        self.assertEqual(proc.stderr, "")
        data = json.loads(proc.stdout)
        self.assertEqual((data["status"], proc.returncode), (status, EXITS[status]), data)
        self.assertNotIn(self.home.name, proc.stdout)
        if code:
            self.assertIn(code, [f["code"] for f in data["findings"]], data)
        return data

    def check(self, status, code=None):
        self.source.write_bytes(json.dumps(self.catalog).encode())
        self.doc["sha256"] = digest(self.source)
        self.path.write_bytes(json.dumps(self.doc).encode())
        return self.invoke(status, code)

    def test_copy_is_read_only_and_deterministic(self):
        def tree():
            return {p: digest(p) for p in self.home.rglob("*") if p.is_file()}
        before = tree()
        result = self.invoke("PASS")
        self.assertEqual(self.invoke("PASS"), result)
        self.assertEqual(result["claims"][0]["sources"][0]["locator"], "row-1")
        self.invoke("BLOCKED", "value_mismatch", True)
        self.assertEqual(tree(), before)

    def test_same_name_and_value_wrong_sample(self):
        self.load("materials")
        self.invoke("PASS")
        self.invoke("BLOCKED", "sample_mismatch", True)

    def test_all_citations_must_bind(self):
        self.load("materials")
        self.claim["refs"].append("E2")
        self.check("BLOCKED", "sample_mismatch")

    def test_wrong_entity_or_measure(self):
        for key in ("entity", "metric"):
            with self.subTest(key=key):
                self.claim[key] = "other"
                self.check("BLOCKED", key + "_mismatch")
                self.claim[key] = self.record[key]

    def test_unresolved_identity(self):
        self.claim["sample"] = None
        self.check("UNKNOWN", "identity_unresolved")

    def test_unit_dimensions_and_unknown_unit(self):
        self.claim["quantity"]["unit"] = "mm"
        self.check("BLOCKED", "dimension_mismatch")
        self.claim["quantity"]["unit"] = "furlong"
        self.check("UNKNOWN", "unsupported_unit")

    def test_uncertainty_is_scaled_and_may_not_disappear(self):
        q = self.claim["quantity"]
        q["error"] = "0.001"
        self.check("BLOCKED", "error_mismatch")
        del q["error"]
        self.check("BLOCKED", "error_mismatch")
        del self.record["quantity"]["error"]
        self.check("PASS")

    def test_invalid_numbers(self):
        for key, amount in (("value", "NaN"), ("value", True), ("error", "-1"), ("value", "1e9999")):
            self.claim["quantity"][key] = amount
            self.check("BLOCKED", "invalid_number")
            self.claim["quantity"][key] = "1"

    def test_exact_decimal_comparison(self):
        self.claim["quantity"]["value"] = "250.00000000000000001"
        self.check("BLOCKED", "value_mismatch")

    def test_claim_must_not_invent_conditions(self):
        self.claim["conditions"]["temperature"] = "19 C"
        self.check("BLOCKED", "unsupported_condition")
        self.record["conditions"] = {}
        self.check("BLOCKED", "unsupported_condition")

    def test_omissions_and_changes(self):
        self.claim["conditions"] = {}
        self.check("UNKNOWN", "omitted_condition")
        self.claim["conditions"] = {"load": "1 ohm"}
        self.check("BLOCKED", "condition_mismatch")

    def test_uncited_contradiction_is_visible(self):
        rival = deepcopy(self.record)
        rival.update(id="E2", source="lab-B")
        self.catalog["records"].append(rival)
        rival["quantity"] = {"value": "250", "unit": "mV", "error": "1"}
        self.check("PASS")
        rival["quantity"]["value"] = "251"
        report = self.check("BLOCKED", "evidence_conflict")
        self.assertIn("E2", report["findings"][0]["evidence"])
        rival["conditions"]["load"] = "1 ohm"
        self.check("PASS")

    def test_association_cannot_authorize_either_causal_polarity(self):
        self.load("study")
        self.invoke("PASS")
        self.invoke("BLOCKED", "strength_overreach", True)
        self.claim.update(kind="causal", polarity="negative")
        self.check("BLOCKED", "strength_overreach")

    def test_negation_requires_explicit_evidence(self):
        self.load("study")
        self.claim["polarity"] = "negative"
        self.check("BLOCKED", "polarity_mismatch")
        self.record["polarity"] = "negative"
        self.check("PASS")

    def test_hypotheses_and_limits_do_not_count_as_established(self):
        self.load("study")
        self.claim["kind"] = "causal"
        for stance in ("hypothesis", "limitation"):
            self.claim["stance"] = stance
            result = self.check("REVIEW", "non_assertion")
            self.assertEqual(result["summary"]["PASS"], 0)
        self.claim["stance"] = "ambiguous"
        self.check("UNKNOWN", "ambiguous_claim")

    def test_causal_record_and_conflicting_findings(self):
        self.load("study")
        self.claim["kind"] = self.record["kind"] = "causal"
        self.check("PASS")
        self.catalog["records"].append(dict(self.record, id="E2", source="other", polarity="negative"))
        self.check("BLOCKED", "evidence_conflict")

    def test_snapshot_precedes_binding(self):
        self.source.write_bytes(self.source.read_bytes().replace(b"row-1", b"row-8"))
        result = self.invoke("BLOCKED", "snapshot_changed")
        self.assertEqual(result["claims"], [])

    def test_study_binding(self):
        self.catalog["study"] = "elsewhere"
        self.check("BLOCKED", "study_mismatch")

    def test_missing_snapshot_and_unresolved_reference(self):
        self.source.unlink()
        self.invoke("UNKNOWN", "snapshot_missing")
        self.claim["refs"] = ["E42"]
        self.check("UNKNOWN", "unknown_reference")
        self.claim["refs"] = []
        self.check("UNKNOWN", "no_references")

    def test_duplicate_ids_and_keys(self):
        self.doc["claims"].append(self.claim)
        self.check("BLOCKED", "duplicate_claim")
        self.doc["claims"].pop()
        self.catalog["records"].append(self.record)
        self.check("BLOCKED", "duplicate_evidence")
        self.path.write_bytes(b'{"version":1,"version":1}')
        self.invoke("BLOCKED", "duplicate_key")

    def test_priority_and_per_claim_status(self):
        self.doc["claims"].extend([dict(self.claim, id="C2", refs=["E99"]),
                                   dict(self.claim, id="C3", sample="other")])
        data = self.check("BLOCKED", "sample_mismatch")
        self.assertEqual(data["summary"], {"PASS": 1, "REVIEW": 0, "UNKNOWN": 1, "BLOCKED": 1})

    def test_ambiguous_evidence_is_not_an_implicit_match(self):
        self.record["sample"] = None
        self.check("UNKNOWN", "identity_unresolved")

    def test_strict_input(self):
        self.claim["conditons"] = {}
        self.check("BLOCKED", "invalid_fields")
        self.path.write_bytes(b"\xff")
        self.invoke("BLOCKED", "invalid_json")

    def test_limitation_is_distinct_from_a_negative_causal_assertion(self):
        self.load("study")
        self.claim.update(kind="causal", polarity="negative", stance="limitation")
        self.check("REVIEW", "non_assertion")
        self.claim.update(stance="assertion")
        self.check("BLOCKED", "strength_overreach")

    def test_mixed_unknown_and_binding_failure(self):
        self.claim.update(refs=["E1", "E404"], sample="other")
        result = self.check("BLOCKED", "sample_mismatch")
        self.assertIn("unknown_reference", {f["code"] for f in result["findings"]})

    def test_unit_outside_catalog_cannot_be_exonerated_by_equal_strings(self):
        self.record["quantity"]["unit"] = "arbitrary"
        self.claim["quantity"] = self.record["quantity"]
        self.check("UNKNOWN", "unsupported_unit")

    def test_fraction_is_not_a_percent(self):
        self.record["quantity"] = dict(value="0.025", unit="1")
        self.claim["quantity"] = dict(value="2.5", unit="%")
        self.check("PASS")
        self.claim["quantity"]["unit"] = "1"
        self.check("BLOCKED", "value_mismatch")

    def test_empty_claims_are_not_success(self):
        self.doc["claims"] = []
        self.check("BLOCKED", "invalid_records")

    def test_invalid_file_and_digest(self):
        self.doc["sha256"] = "unreviewed"
        self.path.write_bytes(json.dumps(self.doc).encode())
        self.invoke("BLOCKED", "invalid_digest")
        self.path.unlink()
        self.path.mkdir()
        self.invoke("BLOCKED", "invalid_file")

    def test_duplicate_reference_does_not_count_as_independent_support(self):
        self.claim["refs"] = ["E1", "E1"]
        self.check("BLOCKED", "invalid_references")

    def test_hypothesis_still_requires_the_right_population(self):
        self.load("study")
        self.claim.update(stance="hypothesis", sample="unrelated")
        self.check("BLOCKED", "sample_mismatch")
