"""Strict, offline handoff format and exact quantity normalization."""
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re
import stat

LIMIT = 4 * 1024 * 1024
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")
UNITS = {
    "V": ("voltage", 1), "mV": ("voltage", 1000),
    "m": ("length", 1), "mm": ("length", 1000),
    "s": ("duration", 1), "ms": ("duration", 1000),
    "1": ("fraction", 1), "%": ("fraction", 100),
}
BIND = ("entity", "sample", "metric")


class Invalid(ValueError):
    def __init__(self, code, status="BLOCKED"):
        super().__init__(code)
        self.code, self.status = code, status


def require(test, code):
    if not test:
        raise Invalid(code)


def unique(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, "duplicate_key")
        obj[key] = value
    return obj


def parse(data):
    try:
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique)
    except Invalid:
        raise
    except (ValueError, RecursionError):
        raise Invalid("invalid_json") from None


def read(path: Path):
    try:
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                "invalid_file")
        require(info.st_size <= LIMIT, "oversized_file")
        with path.open("rb") as stream:
            data = stream.read(LIMIT + 1)
        require(len(data) <= LIMIT, "oversized_file")
        return data
    except FileNotFoundError:
        if path.name == "evidence.json":
            raise Invalid("snapshot_missing", "UNKNOWN") from None
        raise Invalid("report_missing") from None
    except OSError:
        raise Invalid("unreadable_input", "UNKNOWN") from None


def ident(s):
    return isinstance(s, str) and ID.fullmatch(s)


def fields(obj, required, optional=()):
    require(isinstance(obj, dict) and set(required) <= obj.keys() <= set(required) | set(optional),
            "invalid_fields")


def number(s):
    # Bound precision and disallow floats, special values and exponents.
    require(isinstance(s, str) and len(s) <= 80 and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", s),
            "invalid_number")
    return Fraction(Decimal(s))


def quantity(row):
    """Return a dimension, base-unit value and optional absolute error."""
    q = row["quantity"]
    fields(q, ("unit", "value"), ("error",))
    require(ident(q["unit"]) or q["unit"] == "%", "invalid_unit")
    value = number(q["value"])
    error = number(q["error"]) if "error" in q else None
    require(error is None or error >= 0, "invalid_number")
    if q["unit"] not in UNITS:
        return None
    dimension, divisor = UNITS[q["unit"]]
    return dimension, value / divisor, None if error is None else error / divisor


def index(rows, claims):
    require(isinstance(rows, list) and 0 < len(rows) <= 2000, "invalid_records")
    result = {}
    for row in rows:
        require(isinstance(row, dict) and ident(row.get("id")), "invalid_id")
        key = row["id"]
        require(key not in result, "duplicate_claim" if claims else "duplicate_evidence")
        kind = row.get("kind")
        require(kind in ("measurement", "association", "causal"), "invalid_kind")
        required = ["id", *BIND, "conditions", "kind"]
        required += ["refs", "stance"] if claims else ["source", "locator"]
        fields(row, required + ["quantity" if kind == "measurement" else "polarity"])
        require(all(row[k] is None or ident(row[k]) for k in BIND), "invalid_identity")
        cond = row["conditions"]
        require(isinstance(cond, dict) and all(
            ident(k) and isinstance(v, str) and v and v == v.strip() and len(v) <= 120
            for k, v in cond.items()), "invalid_conditions")
        if kind == "measurement":
            quantity(row)
        else:
            require(row["polarity"] in ("positive", "negative"), "invalid_polarity")
        if claims:
            refs = row["refs"]
            require(isinstance(refs, list) and len(refs) <= 100 and all(map(ident, refs))
                    and len(set(refs)) == len(refs), "invalid_references")
            require(row["stance"] in ("assertion", "hypothesis", "limitation", "ambiguous"),
                    "invalid_stance")
        else:
            require(ident(row["source"]) and ident(row["locator"]), "invalid_locator")
        result[key] = row
    return result


def load(root, challenge):
    report = parse(read(root / ("challenge.json" if challenge else "guard.json")))
    fields(report, ("version", "study", "sha256", "claims"))
    require(type(report["version"]) is int and report["version"] == 1, "invalid_version")
    require(ident(report["study"]), "invalid_study")
    digest = report["sha256"]
    require(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest), "invalid_digest")
    claims = index(report["claims"], True)
    raw = read(root / "evidence.json")
    require(sha256(raw).hexdigest() == digest, "snapshot_changed")
    catalog = parse(raw)
    fields(catalog, ("study", "records"))
    require(report["study"] == catalog["study"], "study_mismatch")
    return report, claims, index(catalog["records"], False)
