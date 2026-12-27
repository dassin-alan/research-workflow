"""Behavior checks with disposable fixtures, never scientific observations."""
import argparse
import contextlib
import csv
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

CLI = Path(__file__).resolve().parents[1] / "skills/research-workflow/scripts/research_workflow.py"
spec = importlib.util.spec_from_file_location("workflow", CLI)
workflow = importlib.util.module_from_spec(spec)
spec.loader.exec_module(workflow)


class WorkflowBehavior(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="research-workflow-fixture-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "study"
        self.invoke("init", "--title", "SYNTHETIC SOFTWARE FIXTURE", "--study-type", "computational")

    def invoke(self, *arguments, expected=0):
        result = subprocess.run([sys.executable, "-X", "utf8", str(CLI), *arguments,
                                 "--root", str(self.root)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def fill_question(self):
        (self.root / ".research/question.md").write_text(
            "# SYNTHETIC SOFTWARE FIXTURE\nQuestion is to exercise workflow state; this is not a research result.\n", encoding="utf-8")

    def approve_question(self):
        self.fill_question()
        return self.invoke("review", "--kind", "agent", "--reviewer", "fixture-agent",
                           "--decision", "approved", "--note", "Software fixture review of the actual supplied file.")

    def write_rows(self, relative, fieldnames, rows):
        path = self.root / relative
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    def test_initialization_preserves_nonempty_directories(self):
        sentinel = self.root / "preserve.txt"
        sentinel.write_text("existing work", encoding="utf-8")
        self.invoke("init", "--title", "replacement", expected=1)
        self.assertEqual(sentinel.read_text(), "existing work")

    def test_empty_templates_block_advancement(self):
        result = self.invoke("advance", expected=2)
        self.assertFalse(result["passed"])
        self.assertEqual(workflow.load_project(self.root)["current_stage"], "question")

    def test_artifacts_alone_do_not_imply_approval(self):
        self.fill_question()
        self.invoke("check", "--artifacts-only")
        self.invoke("advance", expected=2)

    def test_actual_review_advances_one_stage(self):
        self.approve_question()
        result = self.invoke("advance")
        self.assertEqual(result["next_stage"], "literature")
        self.assertEqual(result["scientific_acceptance"], "NOT_IMPLIED")

    def test_changed_reviewed_file_invalidates_approval(self):
        self.approve_question()
        with (self.root / ".research/question.md").open("a", encoding="utf-8") as stream:
            stream.write("The scientific question changed after review.\n")
        result = self.invoke("advance", expected=2)
        self.assertTrue(any("stale" in item for item in result["blockers"]))

    def test_reopen_preserves_history_and_invalidates_review(self):
        self.approve_question()
        self.invoke("advance")
        self.invoke("reopen", "--stage", "question", "--reason", "Question changed in software fixture")
        self.invoke("advance", expected=2)
        self.assertEqual(len(workflow.load_project(self.root)["history"]), 2)

    def test_metadata_only_cannot_satisfy_literature_evidence(self):
        self.write_rows(".research/literature/evidence.csv", ["evidence_id","title","source_url","locator","verification_status"],
                        [{"evidence_id":"L1", "title":"Fixture", "source_url":"https://example.invalid", "locator":"", "verification_status":"metadata_verified"}])
        with self.assertRaisesRegex(ValueError, "Metadata alone"):
            workflow.check_artifact(self.root, ".research/literature/evidence.csv", workflow.load_project(self.root))

    def test_paths_cannot_leave_project_or_include_credentials(self):
        for relative in ("../outside.csv", ".env", "data/.env.local", "secrets/token.txt"):
            with self.assertRaises(ValueError):
                workflow.local_path(self.root, relative)

    def test_raw_manifest_accepts_an_equivalent_project_root(self):
        (self.root / "data/raw/input.csv").write_text("value\n1\n", encoding="utf-8")
        self.invoke("snapshot", "--kind", "raw")
        # Model an alias on every OS, including hosts without short names or symlinks.
        alias = self.root / "data" / ".."
        self.assertTrue(alias.samefile(self.root))
        workflow.check_artifact(alias, ".research/data/raw_manifest.json", workflow.load_project(alias))

    def test_raw_snapshot_detects_modifications_and_new_files(self):
        raw = self.root / "data/raw/fixture.csv"
        raw.write_text("synthetic_value\n1\n", encoding="utf-8")
        self.invoke("snapshot", "--kind", "raw")
        state = workflow.load_project(self.root)
        workflow.check_artifact(self.root, ".research/data/raw_manifest.json", state)
        raw.write_text("synthetic_value\n2\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "changed artifact"):
            workflow.check_artifact(self.root, ".research/data/raw_manifest.json", state)
        self.invoke("snapshot", "--kind", "raw")
        (raw.parent / "another.csv").write_text("SYNTHETIC\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "inventory changed"):
            workflow.check_artifact(self.root, ".research/data/raw_manifest.json", state)

    def test_runner_records_real_outputs_and_hashes(self):
        (self.root / "data/raw/fixture.txt").write_text("SYNTHETIC INPUT\n", encoding="utf-8")
        (self.root / "analysis/fixture.py").write_text(
            "from pathlib import Path\np=Path('data/raw/fixture.txt')\nPath('results/tables/output.txt').write_text(p.read_text()+'PROCESSED\\n')\n", encoding="utf-8")
        result = self.invoke("run", "--script", "analysis/fixture.py", "--input", "data/raw/fixture.txt", "--output", "results/tables/output.txt")
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["outputs"][0]["sha256"], workflow.digest(self.root / "results/tables/output.txt"))
        workflow.check_artifact(self.root, ".research/analysis/runs.jsonl", workflow.load_project(self.root))
        (self.root / "results/tables/output.txt").write_text("changed output", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "changed artifact"):
            workflow.check_artifact(self.root, ".research/analysis/runs.jsonl", workflow.load_project(self.root))

    def test_zero_exit_without_new_output_is_not_success(self):
        (self.root / "data/raw/fixture.txt").write_text("SYNTHETIC\n", encoding="utf-8")
        (self.root / "analysis/fixture.py").write_text("print('no output produced')\n", encoding="utf-8")
        result = self.invoke("run", "--script", "analysis/fixture.py", "--input", "data/raw/fixture.txt", "--output", "results/tables/missing.txt", expected=2)
        self.assertEqual(result["status"], "failed")

    def test_runner_detects_raw_mutation(self):
        (self.root / "data/raw/fixture.txt").write_text("SYNTHETIC\n", encoding="utf-8")
        (self.root / "analysis/fixture.py").write_text("from pathlib import Path\nPath('data/raw/fixture.txt').write_text('changed')\nPath('results/tables/output.txt').write_text('changed')\n", encoding="utf-8")
        result = self.invoke("run", "--script", "analysis/fixture.py", "--input", "data/raw/fixture.txt", "--output", "results/tables/output.txt", expected=2)
        self.assertIn("Raw inputs changed", result["error"])

    def test_human_identity_cannot_be_recorded_without_attestation(self):
        self.fill_question()
        result = self.invoke("review", "--kind", "human", "--reviewer", "fixture-human",
                             "--decision", "approved", "--note", "This is only a software fixture record.", expected=1)
        self.assertIn("human-confirmation", result["error"])

    def test_agent_cannot_approve_a_human_decision_stage(self):
        args = argparse.Namespace(root=str(self.root),stage="protocol",kind="agent",reviewer="fixture-agent",
                                  decision="approved",human_confirmation=False,note="Synthetic software decision fixture only.")
        with mock.patch.object(workflow, "check_stage", return_value={"passed":True}):
            with self.assertRaisesRegex(ValueError, "cannot impersonate"):
                workflow.review(args)

    def test_archive_resolves_names_before_checking_live_files(self):
        manifest = self.root / ".research/archive/manifest.json"
        initial = manifest.read_bytes()
        for alias in ("./.research/state.json", ".research//state.json"):
            with self.subTest(alias=alias):
                self.invoke("snapshot", "--kind", "archive", "--path", alias, expected=1)
        self.assertEqual(manifest.read_bytes(), initial)

    def test_archive_coalesces_paths_and_cannot_include_itself(self):
        (self.root / "sample.txt").write_text("example", encoding="utf-8")
        created = self.invoke("snapshot", "--kind", "archive", "--path", "./sample.txt", "--path", "sample.txt")
        manifest = self.root / created["manifest"]
        original = manifest.read_bytes()
        self.invoke("snapshot", "--kind", "archive", "--path", "./" + created["manifest"], expected=1)
        self.assertEqual(manifest.read_bytes(), original)
        self.assertEqual(created["file_count"], 1)

    def test_digest_uses_streaming_primitives_available_on_python_310(self):
        import hashlib
        content = bytes(range(256)) * 8193
        sample = self.root / "sample.bin"
        sample.write_bytes(content)
        with mock.patch.object(workflow, "hashlib", spec=["sha256"], sha256=hashlib.sha256):
            self.assertEqual(workflow.digest(sample), hashlib.sha256(content).hexdigest())

    def test_archive_snapshot_refuses_live_self_changing_records(self):
        result = self.invoke("snapshot", "--kind", "archive", "--path", ".research/state.json", expected=1)
        self.assertIn("Live state", result["error"])

    def test_runner_refuses_to_reuse_preexisting_output(self):
        (self.root / "data/raw/fixture.txt").write_text("SYNTHETIC\n", encoding="utf-8")
        (self.root / "analysis/fixture.py").write_text("print('does nothing')\n", encoding="utf-8")
        output = self.root / "results/tables/existing.txt"
        output.write_text("SYNTHETIC OLD OUTPUT\n", encoding="utf-8")
        self.invoke("run", "--script", "analysis/fixture.py", "--input", "data/raw/fixture.txt", "--output", "results/tables/existing.txt", expected=1)
        self.assertEqual(output.read_text(), "SYNTHETIC OLD OUTPUT\n")

    def test_doi_metadata_match_does_not_assess_claim_support(self):
        args = argparse.Namespace(root=str(self.root),doi="10.1000/fixture",expected_title="Synthetic fixture title",expected_year=2026)
        fake = {"message":{"DOI":"10.1000/fixture","title":["Synthetic fixture title"],"published":{"date-parts":[[2026]]}}}
        with mock.patch.object(workflow, "fetch_crossref", return_value=fake), contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(workflow.verify_doi(args), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "MATCH")
        self.assertEqual(result["support_for_claim"], "NOT_ASSESSED")
        args.expected_title = "Different article"
        with mock.patch.object(workflow, "fetch_crossref", return_value=fake), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(workflow.verify_doi(args), 2)


if __name__ == "__main__":
    unittest.main()
