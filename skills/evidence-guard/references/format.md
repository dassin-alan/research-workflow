# Evidence Guard v1

A handoff consists of two UTF-8 JSON files in a local directory. Each file is limited to 4 MiB. Use a trusted directory with regular files. Keep the reviewed report separate from mutable inputs.

## Reproduce one measurement

Save this as `evidence.json` in a directory called `trial` under the copied skill folder.

~~~json
{
  "study": "sensor",
  "records": [{
    "id": "E1", "source": "lab-A", "locator": "row-1",
    "entity": "meter-X", "sample": "trial-1", "metric": "output",
    "conditions": {"load": "100 ohm"}, "kind": "measurement",
    "quantity": {"value": "0.25", "unit": "V", "error": "0.001"}
  }]
}
~~~

At initial review, confirm the source and locator, then calculate the file digest from the skill folder.

~~~sh
python -c "from pathlib import Path; import hashlib; print(hashlib.sha256(Path('trial/evidence.json').read_bytes()).hexdigest())"
~~~

Save the following as `trial/guard.json`. Replace the placeholder once with the verified lowercase digest. Line endings matter. For subsequent verification retrieve the original approved digest, even if the current bytes differ.

~~~json
{
  "version": 1,
  "study": "sensor",
  "sha256": "REPLACE_AT_REVIEW",
  "claims": [{
    "id": "C1", "refs": ["E1"], "stance": "assertion",
    "entity": "meter-X", "sample": "trial-1", "metric": "output",
    "conditions": {"load": "100 ohm"}, "kind": "measurement",
    "quantity": {"value": "250", "unit": "mV", "error": "1"}
  }]
}
~~~

~~~sh
python scripts/check.py --root trial --format json
~~~

Expect PASS. Change only the report's value to `251` to get a value mismatch. The error field describes absolute uncertainty. It never grants the checker a tolerance for altering an observation. An optional `--challenge` reads `challenge.json` in place of the report.

## Fields and comparison rules

- Use one study ID and 1–2,000 records and claims per file. IDs, source and locator labels are case-sensitive. Start with an ASCII letter or digit. Continue with letters, digits, dots, underscores or hyphens up to 80 characters total. Unknown fields and duplicate keys or IDs fail validation. Locators are opaque labels, never paths to follow.
- Bind the same stable entity, specimen or cohort (`sample`), and measured property or outcome (`metric`). Resolve source-specific aliases manually. Use JSON null for an unresolved identity field. It leaves a cited comparison UNKNOWN. Two specimens of the same material need different sample IDs.
- Every claim has a list `refs` with up to 100 distinct evidence IDs. Every citation is checked individually. No citations or an unresolved reference leave evidence incomplete. Do not combine an identity from one record with a value from another.
- `conditions` maps identifier keys to nonempty strings of at most 120 characters. Use identical, canonical labels on both sides. A new or changed condition blocks the claim. Omitting a recorded condition leaves scope UNKNOWN. An empty object on both sides declares no conditions for comparison. This check does not discover unrecorded experimental factors.
- `measurement` requires `quantity`. Use decimal strings without exponents, at most 80 characters. The optional `error` is nonnegative and must appear on both sides if recorded. The checker compares rational values and errors exactly after scaling. Supported pairs are `V/mV`, `m/mm`, `s/ms` and `1/%`. A different dimension blocks a comparison. Unrecognized unit labels such as `kV` remain UNKNOWN.
- For `association` or `causal`, use `polarity` instead of `quantity`. `positive` affirms the specified relationship and `negative` explicitly denies it. These labels describe logical polarity, not the sign of a coefficient. Use the entity as the exposure and the metric as the outcome. Match the declared direction, context, relation and polarity.
- Set `stance` to `assertion` for an asserted result. An association cannot establish a causal claim of either polarity. A causal label alone does not establish the design's validity. The reverse type change requires independent review and yields UNKNOWN.
- Use `hypothesis` for “X might cause Y” and `limitation` for “this study cannot establish whether X causes Y.” Both require REVIEW. “X does not cause Y” is a negative causal assertion and needs direct support. Use `ambiguous` for unresolved wording, which yields UNKNOWN. Qualifications do not excuse wrong samples, conditions or measurements.
- For each cited context the checker also inspects uncited records with the same resolved identity, metric, conditions and kind. Different normalized values, errors or polarities trigger `evidence_conflict`. Use distinct sample IDs for separate runs. A conflict signals a need for adjudication. The checker does not pool estimates, count independent studies or decide which source is correct.

## Reading a report

Text is the default. JSON includes the verified catalog digest after successful input validation, per-claim status, cited source labels and locators, summary counts and individual findings. Snapshot or schema failure stops semantic checks. Empty coverage after such a failure has no evidentiary meaning.

| Priority | Status | Exit | Meaning |
| --- | --- | --- | --- |
| 1 | BLOCKED | 2 | Explicit mismatch, invalid input or altered snapshot |
| 2 | UNKNOWN | 3 | Unresolved identity, evidence gap or unsupported comparison |
| 3 | REVIEW | 1 | Hypothesis or limitation needs human interpretation |
| 4 | PASS | 0 | All specified comparisons agree |

Highest priority wins across the handoff. Keep findings even when another issue determines the exit code. Agreement with a snapshot cannot prove its authenticity. Protect the report and its expected digest independently.

## Using existing research records

Map each `claim_id` from the workflow matrix to a claim `id` and resolve its evidence references individually. For file references, assign a stable evidence ID and record the source and row locator in the catalog. Check the wording, units, qualifiers and completeness yourself. The guard consumes this explicit export. It does not parse natural language, rewrite the matrix, approve workflow stages or install other skills.
