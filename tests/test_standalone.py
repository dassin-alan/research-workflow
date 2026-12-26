import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class PortableInstall(unittest.TestCase):
    def test_standalone_without_companions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "portable skills/research-workflow"
            shutil.copytree(Path(__file__).resolve().parents[1] / "skills/research-workflow", package)
            cli = package / "scripts/research_workflow.py"
            env = dict(os.environ, HOME=tmp, USERPROFILE=tmp, CODEX_HOME=str(root / "codex"))
            def call(*args):
                return json.loads(subprocess.check_output([sys.executable, "-X", "utf8", cli, *args],
                                                          env=env, cwd=root, encoding="utf-8"))
            info = call("doctor")
            self.assertEqual(info["required_missing"], [])
            self.assertEqual([s["name"] for s in info["skills"] if s["installed"]], ["research-workflow"])
            call("init", "--title", "Synthetic study", "--root", "trial")
            for name in ("AGENTS.md", "README.md"):
                text = (root / "trial" / name).read_text(encoding="utf-8")
                self.assertNotIn(str(package), text)
                self.assertIn("RESEARCH_WORKFLOW_CLI", text)
