---
name: evidence-guard
description: Audit whether structured research claims match a frozen evidence catalog. Use for sample identity, values and uncertainty after unit conversion, missing experiment conditions, conflicting records, association versus causation, and evidence drift. Supports offline pre-review of AI research summaries and scientific handoffs.
---

# Evidence Guard

Use Python 3.10+ with the standard library. Keep this entire directory together.

1. Identify a trusted local bundle with `guard.json` and `evidence.json`. Read [the input guide](references/format.md). Separate assertions from hypotheses, limitations and ambiguous language. Ask for unresolved sample IDs or the original snapshot when necessary. Never assign a missing condition, reinterpret a null identity or refresh a digest just to pass.
2. From this directory, run `python scripts/check.py --root <bundle> --format json`. Record the exit code and report. The check is read-only. It neither retrieves papers nor runs provider code.
3. Check the study, claim IDs, cited locators, competing records and uncertainty. When reviewing a workflow matrix, preserve its claim IDs and compare each citation with the exact evidence row. Leave stage decisions and manuscript edits to a separate review.
4. Return each affected claim with its evidence IDs, reason and next action. Resolve `BLOCKED` contradictions before endorsement. Preserve `UNKNOWN` for gaps and `REVIEW` for qualified statements. Report `PASS` only for the explicit comparisons performed.
5. Read the original wording and check whether the structured representation and study design justify it. A declared causal record, a matching hash and agreement between sources cannot establish scientific validity.

Do not send research data or identifiers to external services. Reports can disclose identifiers, locations and digests. Review them before sharing.
