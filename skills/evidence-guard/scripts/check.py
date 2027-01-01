"""Compare structured claims with a frozen evidence catalog, offline."""
import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True

from records import BIND, Invalid, load, quantity

EXIT = {"PASS": 0, "REVIEW": 1, "UNKNOWN": 3, "BLOCKED": 2}
PRIORITY = list(EXIT)
HELP = {
    "sample_mismatch": "Locate the record for this specimen, run or cohort.",
    "identity_unresolved": "Resolve the entity, sample and metric IDs before endorsement.",
    "unsupported_condition": "Remove the unrecorded condition or supply its evidence.",
    "omitted_condition": "Check whether the reported scope is wider than the source.",
    "value_mismatch": "Convert both values to the same base unit and compare.",
    "error_mismatch": "Convert the absolute error together with the value.",
    "evidence_conflict": "Adjudicate the conflicting records before relying on either.",
    "strength_overreach": "Limit the assertion to the recorded relation.",
    "non_assertion": "Preserve the qualification and review the wording.",
    "snapshot_changed": "Restore the reviewed evidence bytes or review a new snapshot.",
    "snapshot_missing": "Obtain the frozen evidence catalog.",
}


def worst(statuses):
    return max(statuses, key=PRIORITY.index, default="PASS")


def scope(row):
    return (*(row[key] for key in BIND), row["kind"], tuple(sorted(row["conditions"].items())))


def conflicts(records):
    """Index all rows by context, including sources omitted from the citations."""
    groups = {}
    for ref, row in records.items():
        if any(row[k] is None for k in BIND):
            continue
        result = quantity(row) if row["kind"] == "measurement" else row["polarity"]
        groups.setdefault(scope(row), {}).setdefault(result, ref)
    issues = {}
    for context, variants in groups.items():
        unknown = variants.pop(None, None)
        if len(variants) > 1:
            # Give a concrete counterexample without emitting an unbounded pair list.
            issues[context] = ("evidence_conflict", "BLOCKED", list(variants.values())[:2])
        elif unknown:
            issues[context] = ("unsupported_unit", "UNKNOWN", [unknown])
    return issues


def compare(claim, row, flag):
    ref = [row["id"]]
    for key in BIND:
        if claim[key] is None or row[key] is None:
            flag("identity_unresolved", "UNKNOWN", ref)
            return
        if claim[key] != row[key]:
            flag(key + "_mismatch", "BLOCKED", ref)
            return

    stated, observed = claim["conditions"], row["conditions"]
    if stated.keys() - observed.keys():
        flag("unsupported_condition", "BLOCKED", ref)
    if observed.keys() - stated.keys():
        flag("omitted_condition", "UNKNOWN", ref)
    if any(stated[k] != observed[k] for k in stated.keys() & observed.keys()):
        flag("condition_mismatch", "BLOCKED", ref)

    if claim["kind"] == row["kind"] == "measurement":
        reported, measured = quantity(claim), quantity(row)
        if reported is None or measured is None:
            flag("unsupported_unit", "UNKNOWN", ref)
        elif reported[0] != measured[0]:
            flag("dimension_mismatch", "BLOCKED", ref)
        else:
            if reported[1] != measured[1]:
                flag("value_mismatch", "BLOCKED", ref)
            if reported[2] != measured[2]:
                flag("error_mismatch", "BLOCKED", ref)
    elif "measurement" in (claim["kind"], row["kind"]):
        flag("kind_mismatch", "BLOCKED", ref)
    elif claim["stance"] == "assertion":
        if claim["kind"] == "causal" and row["kind"] == "association":
            flag("strength_overreach", "BLOCKED", ref)
        elif claim["kind"] != row["kind"]:
            flag("kind_mismatch", "UNKNOWN", ref)
        if claim["polarity"] != row["polarity"]:
            flag("polarity_mismatch", "BLOCKED", ref)


def finding(code, status, claim=None, evidence=()):
    return dict(code=code, status=status, claim=claim, evidence=list(evidence),
                action=HELP.get(code, "Review the identified fields and cited records."))


def audit_claim(claim, records, conflicting):
    issues, sources = [], []
    seen = set()

    def flag(code, status, refs=()):
        issues.append(finding(code, status, claim["id"], refs))

    if claim["stance"] == "ambiguous":
        flag("ambiguous_claim", "UNKNOWN")
    elif claim["stance"] != "assertion":
        flag("non_assertion", "REVIEW")
    if not claim["refs"]:
        flag("no_references", "UNKNOWN")
    for ref in claim["refs"]:
        row = records.get(ref)
        if row is None:
            flag("unknown_reference", "UNKNOWN", [ref])
            continue
        sources.append({k: row[k] for k in ("id", "source", "locator")})
        compare(claim, row, flag)
        context = scope(row)
        if context in conflicting and context not in seen:
            flag(*conflicting[context])
            seen.add(context)
    status = worst(i["status"] for i in issues)
    return dict(id=claim["id"], status=status, sources=sources), issues


def audit(root, challenge=False):
    result = dict(claims=[], findings=[], summary=dict.fromkeys(EXIT, 0))
    try:
        report, claims, records = load(root, challenge)
        result.update(study=report["study"], verified_sha256=report["sha256"])
        conflicting = conflicts(records)
        for claim in claims.values():
            item, issues = audit_claim(claim, records, conflicting)
            result["claims"].append(item)
            result["summary"][item["status"]] += 1
            result["findings"].extend(issues)
    except Invalid as exc:
        result["findings"].append(finding(exc.code, exc.status))
    result["status"] = worst(f["status"] for f in result["findings"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Local bundle directory")
    parser.add_argument("--challenge", action="store_true", help="Use challenge.json as the report")
    parser.add_argument("--format", choices=("json", "text"), default="text")
    args = parser.parse_args()
    result = audit(args.root, args.challenge)
    if args.format == "json":
        print(json.dumps(result, sort_keys=True))
    else:
        print(result["status"], result.get("study", ""), result["summary"])
        for item in result["claims"]:
            print(item["id"], item["status"], item["sources"])
        for f in result["findings"]:
            print(f["status"], f["code"], f["claim"] or "-", f["evidence"], f["action"])
    return EXIT[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
