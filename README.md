# Research Workflow

Two independently installable skills for research records and sensor diagnostics. The workflow tracks evidence from a question to an archive. The sensor checks work on arrays without a workflow project.

| Skill | Use it for | Requirements |
| --- | --- | --- |
| [research-workflow](skills/research-workflow/SKILL.md) | Protocols, provenance, review decisions, reproducible runs, manuscript claims | Python 3.10+ standard library |
| [physics-signal-modeling](skills/physics-signal-modeling/SKILL.md) | Flow balance, saturation, staircase jumps, future-data leakage | Python 3.10+ and NumPy 2.x |

**中文** · [科研工作流命令](skills/research-workflow/references/usage.md)涵盖初始化、证据检查、退回阶段、归档与恢复。[信号检查](skills/physics-signal-modeling/scripts/signal_checks.py)可独立运行。流程会标明缺失证据，关键阶段需要真实人工审阅。

## Start an offline study

From the repository root, choose an empty directory outside the checkout. The example creates a synthetic study without observations or review approvals.

```sh
python -X utf8 skills/research-workflow/scripts/research_workflow.py doctor
python -X utf8 skills/research-workflow/scripts/research_workflow.py init --root ../sample-study --title "Synthetic flow meter" --study-type computational
python -X utf8 skills/research-workflow/scripts/research_workflow.py status --root ../sample-study
python -X utf8 skills/research-workflow/scripts/research_workflow.py check --root ../sample-study
```

Expect the last command to exit **2** until the question and review requirements are met. Start with `.research/question.md`. Run `status` to resume. `doctor` discovers local files only. The optional project analysis environment has its own Python 3.12+ manifest and lockfile. No packages are installed by the controller.

## Check a synthetic meter

Use a virtual environment for this example and the complete test suite.

```sh
python -m pip install "numpy>=2,<3"
python skills/physics-signal-modeling/scripts/signal_checks.py --self-test
python -m unittest discover -s tests
```

A meter rising from 4 to 8 over two seconds should match a constant flow of 2 units per second. See [failing and passing cases](tests/test_signal.py). Conservation over a segment cannot determine the entire waveform.

## Install

Copy either complete folder under `skills/` to your agent’s skills directory, preserving existing customizations. In Codex you can also ask `$skill-installer` to install `skills/research-workflow` or `skills/physics-signal-modeling` from `dassin-alan/research-workflow`. Start a new session.

- “Use `$research-workflow` to resume this study and identify the first unsupported claim.”
- “Use `$physics-signal-modeling` to test whether a future meter reading changes an earlier forecast.”

## Can the archive verify itself?

Try the [archive regression](docs/engineering.md) with a disposable study. Select the same file twice under different spellings, then try to include the archive manifest itself. The first operation records a single file. The second must leave the manifest byte-for-byte intact.

## Evidence and scope

The [registry](skills/research-workflow/references/skills-registry.json) records optional integrations, including [K-Dense](https://github.com/K-Dense-AI/scientific-agent-skills) and [nature-skills](https://github.com/Yuan1z0825/nature-skills). Their source packages are not bundled. No external skills are needed for the core checks.

Use only trusted scripts with `run`. The optional `search` and `verify-doi` commands send queries to Crossref. Check permission before sharing data. Keep study inputs, logs and identifying details outside public repositories. File and hash checks cannot establish scientific validity, author consent or ethics approval.
