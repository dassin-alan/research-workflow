#!/usr/bin/env python3
"""Local scientific workflow records. Checks are structural, not scientific approval."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid

PACKAGE = Path(__file__).resolve().parents[1]
STAGES = json.loads((PACKAGE / "references/stages.json").read_text(encoding="utf-8"))["stages"]
IDS = [stage["id"] for stage in STAGES]
STUDY_TYPES = ("experimental", "computational", "review", "theoretical")
TZ = timezone.utc


def now() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def emit(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def digest(path: Path) -> str:
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def local_path(root: Path, relative: str) -> Path:
    candidate = Path(relative)
    if candidate.is_absolute() or not relative.strip() or ".." in candidate.parts:
        raise ValueError(f"Use a project-relative path without '..': {relative}")
    resolved = (root / candidate).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"Path leaves project (including symlinks): {relative}")
    if any(part.lower() in {".env", "credentials", "secrets", ".git", ".venv"}
           or part.lower().startswith(".env.") for part in candidate.parts):
        raise ValueError(f"Private/runtime path cannot enter research records: {relative}")
    return resolved


def read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    temporary.replace(path)


def append_jsonl(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(value, ensure_ascii=False) + "\n")


def jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]


def load_project(root: Path) -> dict:
    state = read_json(root / ".research/state.json")
    if (not isinstance(state, dict) or state.get("schema_version") != 1
            or state.get("study_type") not in STUDY_TYPES
            or state.get("current_stage") not in IDS + ["finished"]):
        raise ValueError("Invalid project state/schema")
    completed = state.get("completed", [])
    if completed != IDS[:len(completed)]:
        raise ValueError("Completed stages must form an ordered prefix")
    expected = IDS[len(completed)] if len(completed) < len(IDS) else "finished"
    if state["current_stage"] != expected:
        raise ValueError("Current stage and completion history disagree")
    return state


def stage_files(stage: dict, state: dict) -> list[str]:
    paths = list(stage["artifacts"])
    if stage["id"] == "analysis":
        paths.append(".research/analysis/proof_check.md" if state["study_type"] == "theoretical"
                     else ".research/analysis/runs.jsonl" if state["study_type"] in {"experimental", "computational"}
                     else ".research/analysis/synthesis_check.md")
    return paths


def raw_files(root: Path) -> list[Path]:
    directory = local_path(root, "data/raw")
    return sorted(local_path(root, path.relative_to(root).as_posix())
                  for path in directory.rglob("*") if path.is_file()) if directory.exists() else []


def fingerprint(root: Path, stage: dict, state: dict) -> str:
    records = []
    for relative in stage_files(stage, state):
        path = local_path(root, relative)
        records.append((relative, digest(path) if path.is_file() else "MISSING"))
    for relative in stage.get("watch_paths", []):
        folder = local_path(root, relative)
        for path in sorted(folder.rglob("*")) if folder.exists() else []:
            if path.is_file():
                safe = local_path(root, path.relative_to(root).as_posix())
                records.append((path.relative_to(root).as_posix(), digest(safe)))
    # Bound review records to actual data/figure/archive files and successful run artifacts.
    for relative in stage_files(stage, state):
        if relative.endswith("manifest.json"):
            value = read_json(local_path(root, relative))
            for entry in value.get("files", value.get("figures", [])):
                for name in [entry.get("path")] + entry.get("source_paths", []) + [entry.get("script_path")]:
                    if name:
                        path = local_path(root, name)
                        records.append((name, digest(path) if path.is_file() else "MISSING"))
        elif relative.endswith("runs.jsonl"):
            for run in jsonl(local_path(root, relative)):
                if run.get("status") == "succeeded":
                    for entry in run.get("inputs", []) + run.get("outputs", []) + [run.get("script", {})]:
                        if entry.get("path"):
                            path = local_path(root, entry["path"])
                            records.append((entry["path"], digest(path) if path.is_file() else "MISSING"))
    return hashlib.sha256(json.dumps(sorted(records), ensure_ascii=False).encode()).hexdigest()


def table(path: Path, columns: set[str], minimum: int = 1) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not columns.issubset(reader.fieldnames or []):
            raise ValueError(f"Missing CSV columns: {sorted(columns - set(reader.fieldnames or []))}")
        rows = [row for row in reader if any(value and str(value).strip() for value in row.values())]
    if len(rows) < minimum:
        raise ValueError(f"Need at least {minimum} actual row(s), found {len(rows)}")
    if any(None in row for row in rows):
        raise ValueError("CSV row has extra unquoted fields")
    return rows


def verify_entries(root: Path, entries: list[dict], minimum: int = 1) -> None:
    if not isinstance(entries, list) or len(entries) < minimum:
        raise ValueError(f"Manifest needs at least {minimum} file record(s)")
    seen = set()
    for entry in entries:
        relative = entry.get("path", "")
        if relative in seen:
            raise ValueError(f"Duplicate manifest path: {relative}")
        seen.add(relative)
        path = local_path(root, relative)
        if not path.is_file() or digest(path) != entry.get("sha256"):
            raise ValueError(f"Missing or changed artifact: {relative}")


def check_artifact(root: Path, relative: str, state: dict) -> None:
    # local_path resolves aliases, so relative inventory paths need the same root.
    root = root.resolve()
    path = local_path(root, relative)
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError("Missing or empty artifact")
    if path.suffix == ".md":
        text = path.read_text(encoding="utf-8-sig")
        if "[[REQUIRED:" in text:
            raise ValueError("Required template sections still unfilled")
        if not any(line.strip() and not line.lstrip().startswith(("#", "<!--", "-->")) for line in text.splitlines()):
            raise ValueError("Headings alone are not a completed artifact")
    elif relative.endswith("raw_manifest.json"):
        entries = read_json(path).get("files", [])
        verify_entries(root, entries, minimum=0 if state["study_type"] == "theoretical" else 1)
        actual = {item.relative_to(root).as_posix() for item in raw_files(root)}
        if actual != {item["path"] for item in entries}:
            raise ValueError("Raw-data inventory changed; review then create a fresh snapshot")
    elif relative.endswith("source_data_manifest.json"):
        entries = read_json(path).get("figures", [])
        verify_entries(root, entries)
        for entry in entries:
            if entry.get("kind") not in {"measured", "computed", "schematic"}:
                raise ValueError("Figure kind must distinguish measured/computed/schematic")
            if entry.get("qa_status") != "reviewed":
                raise ValueError("Figure requires an actual rendered-image review")
            sources = entry.get("source_paths", [])
            if not sources and entry["kind"] != "schematic":
                raise ValueError("Data figure lacks source data")
            verify_entries(root, [{"path":name,"sha256":entry.get("source_sha256", {}).get(name)} for name in sources], minimum=0)
            verify_entries(root, [{"path":entry.get("script_path", ""),"sha256":entry.get("script_sha256")}])
    elif relative.endswith("archive/manifest.json"):
        verify_entries(root, read_json(path).get("files", []))
    elif relative.endswith("search_log.csv"):
        rows = table(path, {"date", "source", "query", "status", "result_file"})
        if not any(row["status"] == "success" and local_path(root, row["result_file"]).is_file() for row in rows):
            raise ValueError("No successful, saved search record")
    elif relative.endswith("evidence.csv"):
        rows = table(path, {"evidence_id", "title", "source_url", "locator", "verification_status"})
        ids = [row["evidence_id"] for row in rows]
        if any(not item for item in ids) or len(ids) != len(set(ids)):
            raise ValueError("Evidence IDs must be nonempty and unique")
        if not any(row["verification_status"] in {"source_read", "support_checked"}
                   and row["locator"].strip() and row["source_url"].strip() for row in rows):
            raise ValueError("Metadata alone cannot support a literature synthesis; record original-source reading")
    elif relative.endswith("data_dictionary.csv"):
        table(path, {"variable", "definition", "unit", "missing_rule", "source"})
    elif relative.endswith("claim_evidence_matrix.csv"):
        rows = table(path, {"claim_id", "claim", "evidence_type", "evidence_refs", "manuscript_location", "scope_limit", "status"})
        literature = {row["evidence_id"] for row in table(local_path(root, ".research/literature/evidence.csv"), {"evidence_id"})}
        claim_ids = [row["claim_id"] for row in rows]
        if any(not item for item in claim_ids) or len(claim_ids) != len(set(claim_ids)):
            raise ValueError("Claim IDs must be nonempty and unique")
        for row in rows:
            if row["evidence_type"] not in {"observed", "computed", "literature", "theory", "planned", "hypothesis"}:
                raise ValueError(f"Unknown evidence type for {row['claim_id']}")
            if row["status"] not in {"supported", "limited"} or not row["manuscript_location"].strip():
                raise ValueError(f"Unsupported or unlocated manuscript claim: {row['claim_id']}")
            if row["evidence_type"] in {"planned", "hypothesis"}:
                if row["status"] != "limited" or not row["scope_limit"].strip():
                    raise ValueError("Plans and hypotheses require explicit limits")
            elif not row["evidence_refs"].strip():
                raise ValueError(f"Missing evidence for {row['claim_id']}")
            for item in filter(None, map(str.strip, row["evidence_refs"].split("|"))):
                if item not in literature and not local_path(root, item).is_file():
                    raise ValueError(f"Unresolved evidence reference: {item}")
    elif relative.endswith("issues.csv"):
        rows = table(path, {"issue_id", "severity", "status", "evidence", "resolution"}, minimum=0)
        if any(row["severity"] in {"P0", "P1"} and row["status"] != "resolved" for row in rows):
            raise ValueError("Unresolved critical/major audit issue")
    elif path.suffix == ".bib":
        if not re.search(r"@\w+\s*\{[^,]+,", path.read_text(encoding="utf-8-sig")):
            raise ValueError("No bibliography entry; actual citation support still needs source review")
    elif relative.endswith("runs.jsonl"):
        runs = [run for run in jsonl(path) if run.get("status") == "succeeded" and run.get("exit_code") == 0]
        if not runs:
            raise ValueError("No actual successful analysis run")
        for run in runs:
            verify_entries(root, [run.get("script", {})])
            verify_entries(root, run.get("inputs", []))
            verify_entries(root, run.get("outputs", []))


def check_stage(root: Path, stage_id: str, include_review: bool = True, check_priors: bool = True) -> dict:
    state = load_project(root)
    stage = STAGES[IDS.index(stage_id)]
    errors = []
    for relative in stage_files(stage, state):
        try:
            check_artifact(root, relative, state)
        except (ValueError, OSError, KeyError, TypeError) as error:
            errors.append(f"{relative}: {error}")
    for prior in IDS[:IDS.index(stage_id)] if check_priors else []:
        if prior not in state["completed"]:
            errors.append(f"Preceding stage not recorded complete: {prior}")
        elif include_review:
            prior_result = check_stage(root, prior, include_review=True, check_priors=False)
            if not prior_result["passed"]:
                errors.append(f"Preceding stage is stale or invalid: {prior}")
                break
    if include_review and not errors:
        reviews = [record for record in jsonl(root / ".research/reviews.jsonl") if record.get("stage") == stage_id]
        record = reviews[-1] if reviews else {}
        if record.get("decision") != "approved":
            errors.append("Stage review has not been approved")
        elif stage["review_kind"] == "human" and record.get("reviewer_kind") != "human":
            errors.append("This stage requires a real human decision record")
        elif record.get("fingerprint") != fingerprint(root, stage, state):
            errors.append("Reviewed artifacts changed; review is stale")
    return {"stage": stage_id, "title": stage["title"], "passed": not errors,
            "verification_scope": "structural_records_and_hashes_only", "blockers": errors}


def initialize(args: argparse.Namespace) -> int:
    root = Path(args.root).absolute()
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        raise ValueError("Initialization refuses a nonempty destination; use status for existing projects")
    if root.is_symlink() or (hasattr(root, "is_junction") and root.is_junction()):
        raise ValueError("Initialization refuses a symlink/junction destination")
    root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(PACKAGE / "assets/project", root, dirs_exist_ok=True)
    for directory in ("data/raw", "data/derived", "analysis", "results/tables", "results/figures"):
        (root / directory).mkdir(parents=True, exist_ok=True)
    for path in root.rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("{{PROJECT_TITLE}}", args.title).replace("{{WORKFLOW_CLI}}", "$env:RESEARCH_WORKFLOW_CLI"), encoding="utf-8")
    state = {"schema_version":1, "project_id":str(uuid.uuid4()), "title":args.title,
             "study_type":args.study_type, "created_at":now(), "current_stage":"question", "completed":[], "history":[]}
    save_json(root / ".research/state.json", state)
    emit({"initialized":str(root), "current_stage":"question", "research_results":"NONE", "next":"Fill .research/question.md, then check"})
    return 0


def show_status(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    state = load_project(root)
    statuses = []
    for stage in STAGES:
        completed = stage["id"] in state["completed"]
        valid = check_stage(root, stage["id"])["passed"] if completed else False
        statuses.append({"id":stage["id"], "title":stage["title"], "status":"recorded_complete" if valid else "stale" if completed else "current" if stage["id"] == state["current_stage"] else "pending"})
    emit({"root":str(root), "title":state["title"], "study_type":state["study_type"], "current_stage":state["current_stage"], "stages":statuses,
          "meaning":"Workflow records only; no publication, ethical, experimental or scientific acceptance is implied"})
    return 0


def check_command(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    selected = args.stage or load_project(root)["current_stage"]
    if selected == "finished":
        results = [check_stage(root, stage) for stage in IDS]
        emit(results)
        return 0 if all(result["passed"] for result in results) else 2
    result = check_stage(root, selected, include_review=not args.artifacts_only)
    emit(result)
    return 0 if result["passed"] else 2


def review(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    state = load_project(root)
    selected = args.stage or state["current_stage"]
    if selected == "finished":
        raise ValueError("Select a stage explicitly to review a finished workflow")
    stage = STAGES[IDS.index(selected)]
    if len(args.note.strip()) < 10:
        raise ValueError("Record the actual decision basis, at least 10 characters")
    if args.kind == "human" and not args.human_confirmation:
        raise ValueError("Use --human-confirmation only for a decision actually supplied by the human reviewer")
    if args.decision == "approved":
        result = check_stage(root, selected, include_review=False)
        if not result["passed"]:
            emit(result)
            return 2
        if stage["review_kind"] == "human" and args.kind != "human":
            raise ValueError("This stage needs an actual human decision; an agent cannot impersonate it")
    record = {"recorded_at":now(), "stage":selected, "reviewer":args.reviewer,
              "reviewer_kind":args.kind, "decision":args.decision, "note":args.note,
              "fingerprint":fingerprint(root, stage, state), "identity_scope":"self_reported_not_authenticated"}
    append_jsonl(root / ".research/reviews.jsonl", record)
    emit(record)
    return 0


def advance(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    state = load_project(root)
    selected = state["current_stage"]
    if selected == "finished":
        raise ValueError("All workflow stages have already been recorded complete")
    result = check_stage(root, selected)
    if not result["passed"]:
        emit(result)
        return 2
    state["completed"].append(selected)
    state["current_stage"] = IDS[len(state["completed"])] if len(state["completed"]) < len(IDS) else "finished"
    state["history"].append({"at":now(), "action":"advance", "from":selected, "to":state["current_stage"]})
    save_json(root / ".research/state.json", state)
    emit({"recorded_complete":selected, "next_stage":state["current_stage"], "scientific_acceptance":"NOT_IMPLIED"})
    return 0


def reopen(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    state = load_project(root)
    index = IDS.index(args.stage)
    if index > len(state["completed"]):
        raise ValueError("Cannot jump over incomplete preceding stages")
    if not args.reason.strip():
        raise ValueError("Reopening needs a reason")
    state["history"].append({"at":now(), "action":"reopen", "from":state["current_stage"], "to":args.stage, "reason":args.reason})
    state["completed"] = state["completed"][:index]
    state["current_stage"] = args.stage
    save_json(root / ".research/state.json", state)
    # Preserve prior records but explicitly invalidate the reopened stage and descendants.
    for stage_id in IDS[index:]:
        append_jsonl(root / ".research/reviews.jsonl", {"recorded_at":now(), "stage":stage_id,
                      "decision":"reopened", "reason":args.reason})
    emit({"reopened":args.stage, "reason":args.reason})
    return 0


def file_record(root: Path, relative: str) -> dict:
    path = local_path(root, relative)
    if not path.is_file():
        raise ValueError(f"Input/output file is missing: {relative}")
    return {"path":path.relative_to(root).as_posix(), "sha256":digest(path), "size":path.stat().st_size}


def snapshot(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    load_project(root)
    names = [path.relative_to(root).as_posix() for path in raw_files(root)] if args.kind == "raw" else args.path
    if args.kind == "archive" and not names:
        raise ValueError("Archive snapshots need explicit --path selections")
    relative = ".research/data/raw_manifest.json" if args.kind == "raw" else ".research/archive/manifest.json"
    # Compare resolved paths before writing. A spelling such as ./state.json
    # must not let a changing control file into a reproducibility manifest.
    paths = {local_path(root, name) for name in names}
    if local_path(root, relative) in paths:
        raise ValueError("A manifest cannot include itself")
    live = {local_path(root, name) for name in (".research/state.json", ".research/reviews.jsonl")}
    if paths & live:
        raise ValueError("Live state/review records change during advance; select stable research deliverables instead")
    records = [file_record(root, name) for name in sorted(path.relative_to(root).as_posix() for path in paths)]
    value = {"captured_at":now(), "files":records}
    save_json(local_path(root, relative), value)
    emit({"manifest":relative, "file_count":len(records), "meaning":"Current file baseline, not data authenticity"})
    return 0


def run_analysis(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    load_project(root)
    script = file_record(root, args.script)
    if Path(args.script).suffix != ".py":
        raise ValueError("The tracked runner executes a local Python analysis script")
    if not args.input or not args.output:
        raise ValueError("Specify actual --input and --output files for provenance")
    inputs = [file_record(root, name) for name in args.input]
    outputs = [local_path(root, name) for name in args.output]
    if len(set(outputs)) != len(outputs):
        raise ValueError("Output paths must be unique")
    for path in outputs:
        if path.exists() or path == local_path(root, args.script) or path.is_relative_to(root / "data/raw") or path.is_relative_to(root / ".research"):
            raise ValueError("Outputs must be new result files outside raw data and workflow records; use a new run directory")
    raw_before = {path.relative_to(root).as_posix():digest(path) for path in raw_files(root)}
    runtime = Path(args.python).resolve() if args.python else Path(sys.executable)
    if not runtime.is_file() or args.timeout <= 0:
        raise ValueError("Select an existing Python runtime and positive timeout")
    run_id = datetime.now(TZ).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
    log_relative = f".research/analysis/logs/{run_id}.log"
    log = local_path(root, log_relative)
    log.parent.mkdir(parents=True, exist_ok=True)
    command = [str(runtime), str(local_path(root, args.script))] + args.arg
    record = {"run_id":run_id, "started_at":now(), "command":command, "script":script,
              "inputs":inputs, "outputs":[], "log_path":log_relative, "status":"failed", "exit_code":None}
    # Capture the selected executable's actual version; no shell interpolation.
    version = subprocess.run([str(runtime), "--version"], capture_output=True, text=True, timeout=10, check=False)
    record["python_version"] = (version.stdout or version.stderr).strip()
    try:
        with log.open("w", encoding="utf-8") as stream:
            completed = subprocess.run(command, cwd=root, stdout=stream, stderr=subprocess.STDOUT, timeout=args.timeout, check=False)
        record["exit_code"] = completed.returncode
        raw_after = {path.relative_to(root).as_posix():digest(path) for path in raw_files(root)}
        if raw_before != raw_after:
            record["error"] = "Raw inputs changed during execution; preserved for review, never silently rolled back"
        elif any(digest(local_path(root, item["path"])) != item["sha256"] for item in inputs + [script]):
            record["error"] = "Tracked script or input changed during execution"
        elif completed.returncode == 0:
            record["outputs"] = [file_record(root, name) for name in args.output]
            if any(item["size"] == 0 for item in record["outputs"]):
                record["error"] = "An output file is empty"
            else:
                record["status"] = "succeeded"
    except (subprocess.TimeoutExpired, OSError, ValueError) as error:
        record["error"] = str(error)
    record["finished_at"] = now()
    append_jsonl(root / ".research/analysis/runs.jsonl", record)
    emit(record)
    return 0 if record["status"] == "succeeded" else 2


def fetch_crossref(path: str, parameters: dict | None = None) -> dict:
    url = "https://api.crossref.org/works" + path
    if parameters:
        url += "?" + urllib.parse.urlencode(parameters)
    request = urllib.request.Request(url, headers={"User-Agent":"ResearchWorkflow/1.0 (public metadata client)", "Accept":"application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def search(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    load_project(root)
    if not 1 <= args.rows <= 100:
        raise ValueError("Search rows must be between 1 and 100")
    suffix = uuid.uuid4().hex[:12]
    relative = f".research/literature/searches/crossref-{suffix}.json"
    value = {"source":"Crossref", "query":args.query, "searched_at":now(), "status":"failed", "records":[], "evidence_scope":"bibliographic_metadata_only"}
    try:
        response = fetch_crossref("", {"query.bibliographic":args.query,"rows":args.rows})
        value.update(status="success", records=response["message"]["items"], total_reported=response["message"].get("total-results"))
    except (OSError, ValueError, KeyError) as error:
        value["error"] = str(error)
    save_json(local_path(root, relative), value)
    log = local_path(root, ".research/literature/search_log.csv")
    with log.open("a", encoding="utf-8", newline="") as stream:
        csv.DictWriter(stream, fieldnames=["date","source","query","filters","status","count","result_file","error"]).writerow({"date":value["searched_at"],"source":"Crossref","query":args.query,"filters":f"rows={args.rows}","status":value["status"],"count":len(value["records"]),"result_file":relative,"error":value.get("error", "")})
    emit({"status":value["status"], "count":len(value["records"]), "result_file":relative, "scope":value["evidence_scope"], "error":value.get("error")})
    return 0 if value["status"] == "success" else 2


def normalize_title(value: str) -> str:
    return "".join(character for character in value.casefold() if character.isalnum())


def verify_doi(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    load_project(root)
    identifier = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", args.doi.strip(), flags=re.I)
    if not re.fullmatch(r"10\.\d{4,9}/\S+", identifier):
        raise ValueError("Invalid DOI syntax")
    result = {"doi":identifier, "verified_at":now(), "status":"UNVERIFIED", "support_for_claim":"NOT_ASSESSED"}
    try:
        metadata = fetch_crossref("/" + urllib.parse.quote(identifier, safe=""))["message"]
        title = (metadata.get("title") or [""])[0]
        year = ((metadata.get("published") or metadata.get("issued") or {}).get("date-parts") or [[None]])[0][0]
        matching = normalize_title(title) == normalize_title(args.expected_title)
        if args.expected_year is not None:
            matching = matching and year == args.expected_year
        matching = matching and metadata.get("DOI", "").casefold() == identifier.casefold()
        result.update(status="MATCH" if matching else "MISMATCH", actual_title=title, actual_year=year,
                      expected_title=args.expected_title, expected_year=args.expected_year, metadata=metadata)
    except (OSError, ValueError, KeyError) as error:
        result["error"] = str(error)
    relative = f".research/literature/verifications/{uuid.uuid4().hex[:12]}.json"
    save_json(local_path(root, relative), result)
    emit({"status":result["status"], "record":relative, "support_for_claim":"NOT_ASSESSED"})
    return 0 if result["status"] == "MATCH" else 2


def doctor(args: argparse.Namespace) -> int:
    registry = read_json(PACKAGE / "references/skills-registry.json")
    codex_home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    roots = list(dict.fromkeys((PACKAGE.parent, codex_home / "skills", Path.home() / ".agents/skills")))
    results = []
    for skill in registry["skills"]:
        paths = [root / skill["name"] / "SKILL.md" for root in roots]
        present = [str(path) for path in paths if path.is_file()]
        results.append({"name":skill["name"], "installed":bool(present), "paths":present,
                        "required":skill.get("required",False), "runtime_status":skill["runtime_status"]})
    missing = [item["name"] for item in results if item["required"] and not item["installed"]]
    emit({"python":sys.version.split()[0], "skills":results, "required_missing":missing,
          "scope":"File discovery only; external services and scientific quality are not implied"})
    return 2 if missing else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    init = sub.add_parser("init", help="Create a new project; refuses nonempty directories")
    init.add_argument("--root", required=True)
    init.add_argument("--title", required=True)
    init.add_argument("--study-type", choices=STUDY_TYPES, default="experimental")
    init.set_defaults(handler=initialize)
    status = sub.add_parser("status", help="Show persisted stages and stale completions")
    status.add_argument("--root", required=True)
    status.set_defaults(handler=show_status)
    check = sub.add_parser("check", help="Check actual artifacts, records and content hashes")
    check.add_argument("--root", required=True)
    check.add_argument("--stage", choices=IDS)
    check.add_argument("--artifacts-only", action="store_true")
    check.set_defaults(handler=check_command)
    reviewers = sub.add_parser("review", help="Record an actual review decision; human identities are self-reported")
    reviewers.add_argument("--root", required=True)
    reviewers.add_argument("--stage", choices=IDS)
    reviewers.add_argument("--reviewer", required=True)
    reviewers.add_argument("--kind", choices=["agent", "human"], required=True)
    reviewers.add_argument("--decision", choices=["approved", "changes_requested"], required=True)
    reviewers.add_argument("--note", required=True)
    reviewers.add_argument("--human-confirmation", action="store_true")
    reviewers.set_defaults(handler=review)
    advancing = sub.add_parser("advance", help="Advance only after current artifacts and recorded decisions pass")
    advancing.add_argument("--root", required=True)
    advancing.set_defaults(handler=advance)
    reopening = sub.add_parser("reopen", help="Return to an earlier stage and invalidate dependent stage reviews")
    reopening.add_argument("--root", required=True)
    reopening.add_argument("--stage", choices=IDS, required=True)
    reopening.add_argument("--reason", required=True)
    reopening.set_defaults(handler=reopen)
    snapshots = sub.add_parser("snapshot", help="Hash raw files or an explicit archive allowlist")
    snapshots.add_argument("--root", required=True)
    snapshots.add_argument("--kind", choices=["raw", "archive"], required=True)
    snapshots.add_argument("--path", action="append", default=[])
    snapshots.set_defaults(handler=snapshot)
    running = sub.add_parser("run", help="Execute a local analysis script and record real inputs/outputs/exit/log")
    running.add_argument("--root", required=True)
    running.add_argument("--script", required=True)
    running.add_argument("--input", action="append", default=[])
    running.add_argument("--output", action="append", default=[])
    running.add_argument("--arg", action="append", default=[])
    running.add_argument("--python")
    running.add_argument("--timeout", type=int, default=600)
    running.set_defaults(handler=run_analysis)
    searching = sub.add_parser("search", help="Public Crossref search; metadata does not imply claim support")
    searching.add_argument("--root", required=True)
    searching.add_argument("--query", required=True)
    searching.add_argument("--rows", type=int, default=5)
    searching.set_defaults(handler=search)
    verifying = sub.add_parser("verify-doi", help="Check expected title/year against DOI registration metadata")
    verifying.add_argument("--root", required=True)
    verifying.add_argument("--doi", required=True)
    verifying.add_argument("--expected-title", required=True)
    verifying.add_argument("--expected-year", type=int)
    verifying.set_defaults(handler=verify_doi)
    diagnostic = sub.add_parser("doctor", help="Inspect actual installed skill paths and declared dependencies")
    diagnostic.set_defaults(handler=doctor)
    args = parser.parse_args()
    try:
        return args.handler(args)
    except (ValueError, OSError, KeyError, TypeError) as error:
        emit({"error":str(error), "action":args.action})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
