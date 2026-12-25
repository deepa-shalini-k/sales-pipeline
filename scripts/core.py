"""Shared loading, validation and storage. Every skill goes through this module."""
import csv
import datetime as dt
import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

import yaml_lite

PLUGIN_ROOT = Path(__file__).resolve().parent.parent


class SpError(Exception):
    """A problem to show to the user as a plain message."""


def home():
    """Folder holding the user's config/ and data/."""
    return Path(os.environ.get("SALES_PIPELINE_HOME") or os.getcwd())


# ---------- validation ----------

_TYPES = {
    "object": dict, "array": list, "string": str, "boolean": bool,
    "integer": int, "number": (int, float), "null": type(None),
}


def parse_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        return None


def is_url(value):
    if not isinstance(value, str) or re.search(r"\s", value):
        return False
    parsed = urlparse(value)
    return parsed.scheme in ("http", "https") and "." in parsed.netloc


def schema_errors(value, schema, path="$", root=None):
    """Validate the JSON Schema keywords this plugin uses."""
    root = root or schema
    if "$ref" in schema:
        target = root
        for part in schema["$ref"].lstrip("#/").split("/"):
            target = target[part]
        return schema_errors(value, target, path, root)
    kinds = schema.get("type")
    if kinds:
        kinds = [kinds] if isinstance(kinds, str) else kinds
        ok = any(
            isinstance(value, _TYPES[k]) and not (k in ("integer", "number") and isinstance(value, bool))
            for k in kinds
        )
        if not ok:
            return [f"{path}: expected {' or '.join(kinds)}, got {type(value).__name__}"]
    errors = []
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: '{value}' is not one of {schema['enum']}")
    if isinstance(value, str):
        if len(value.strip()) < schema.get("minLength", 0):
            errors.append(f"{path}: must not be empty")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{path}: '{value}' has the wrong format")
        if schema.get("format") == "date" and not parse_date(value):
            errors.append(f"{path}: '{value}' is not a real date (YYYY-MM-DD)")
        if schema.get("format") == "uri" and not is_url(value):
            errors.append(f"{path}: '{value}' is not a valid http(s) URL")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value < schema.get("minimum", value):
            errors.append(f"{path}: must be at least {schema['minimum']}")
        if value > schema.get("maximum", value):
            errors.append(f"{path}: must be at most {schema['maximum']}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append(f"{path}: needs at least {schema['minItems']} item(s)")
        if len(value) > schema.get("maxItems", len(value)):
            errors.append(f"{path}: allows at most {schema['maxItems']} item(s)")
        if "items" in schema:
            for i, item in enumerate(value):
                errors += schema_errors(item, schema["items"], f"{path}[{i}]", root)
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing '{key}'")
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in props:
                errors += schema_errors(item, props[key], f"{path}.{key}", root)
            elif extra is False:
                errors.append(f"{path}: unknown field '{key}'")
            elif isinstance(extra, dict):
                errors += schema_errors(item, extra, f"{path}.{key}", root)
    return errors


def load_schema(name):
    folder = "config" if name == "icp" else "schemas"
    return read_json(PLUGIN_ROOT / folder / f"{name}.schema.json")


def check_schema(value, name):
    errors = schema_errors(value, load_schema(name))
    if errors:
        raise SpError(f"Invalid {name} output:\n  - " + "\n  - ".join(errors))
    return value


# ---------- config ----------

def find_config(name):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name or ""):
        raise SpError("Config names use letters, numbers, hyphens and underscores only.")
    for folder in (home() / "config", PLUGIN_ROOT / "config"):
        path = folder / f"{name}.yaml"
        if path.exists():
            return path
    raise SpError(f"No config called '{name}'. Run /configure, or pick one of: {', '.join(list_configs())}")


def list_configs():
    names = set()
    for folder in (home() / "config", PLUGIN_ROOT / "config"):
        names.update(p.stem for p in folder.glob("*.yaml") if p.stem != "template")
    return sorted(names)


def config_errors(cfg):
    if not isinstance(cfg, dict):
        return ["the file is empty or is not a list of settings"]
    errors = schema_errors(cfg, load_schema("icp"))
    if errors:
        return errors
    products = {p["id"] for p in cfg["seller"]["products"]}
    for i, case in enumerate(cfg["use_cases"]):
        if case["product"] not in products:
            errors.append(f"$.use_cases[{i}].product: '{case['product']}' is not in seller.products")
    for label, items, key in (
        ("seller.products", cfg["seller"]["products"], "id"),
        ("triggers", cfg["triggers"], "type"),
        ("personas", cfg["personas"], "role"),
        ("methodology.elements", cfg["methodology"]["elements"], "id"),
        ("crm.fields", cfg["crm"]["fields"], "name"),
        ("outreach.touches", cfg["outreach"]["touches"], "step"),
    ):
        seen = [item[key] for item in items]
        if len(seen) != len(set(seen)):
            errors.append(f"$.{label}: '{key}' values must be unique")
    thresholds = cfg["fit_scoring"]["thresholds"]
    if thresholds["moderate"] > thresholds["strong"]:
        errors.append("$.fit_scoring.thresholds: moderate must not exceed strong")
    if sum(cfg["fit_scoring"]["weights"].values()) <= 0:
        errors.append("$.fit_scoring.weights: at least one weight must be above 0")
    method = cfg["methodology"]
    if method["disqualify_below"] > method["ready_min_score"]:
        errors.append("$.methodology: disqualify_below must not exceed ready_min_score")
    for i, field in enumerate(cfg["crm"]["fields"]):
        if field["type"] == "picklist" and not field.get("values"):
            errors.append(f"$.crm.fields[{i}]: picklist '{field['name']}' needs values")
    days = [t["day"] for t in cfg["outreach"]["touches"]]
    if days != sorted(days):
        errors.append("$.outreach.touches: days must be in ascending order")
    return errors


def load_config(name):
    path = find_config(name)
    try:
        cfg = yaml_lite.load(path.read_text(encoding="utf-8"))
    except yaml_lite.YamlError as exc:
        raise SpError(f"{path.name} could not be read: {exc}") from exc
    errors = config_errors(cfg)
    if errors:
        raise SpError(f"Config '{name}' is not valid:\n  - " + "\n  - ".join(errors))
    cfg["_name"] = name
    return cfg


def config_summary(cfg):
    geo = cfg["geography"]["countries"]
    where = "any country" if "*" in geo else f"{len(geo)} countries"
    return (
        f"Config '{cfg['_name']}': {cfg['seller']['company']} ({cfg['mode']}), "
        f"{cfg['vertical']['industry']}, {where}, {len(cfg['triggers'])} triggers, "
        f"{cfg['methodology']['name']}, {cfg['schedule']['frequency']} x{cfg['schedule']['accounts_per_run']}"
    )


def label(cfg):
    """Line added to every rendered output in draft-only mode."""
    if cfg["mode"] != "draft_only":
        return ""
    company = cfg["seller"]["company"]
    return (
        f"**WORK SAMPLE. Draft only.** Prepared independently, not by or on behalf of {company}. "
        "Nothing here has been sent to anyone.\n\n"
    )


# ---------- storage ----------

def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-") or "unnamed"


_SUFFIXES = r"\b(inc|ltd|limited|llc|plc|gmbh|ag|sa|sas|se|nv|bv|ab|as|oy|srl|spa|group|holdings?)\b"


def company_key(name):
    """Stable key so 'Acme Bio Ltd.' and 'acme bio' are one account."""
    text = re.sub(r"\.(?=[a-z]\b)", "", str(name).lower())
    stripped = re.sub(_SUFFIXES, " ", re.sub(r"[^\w ]+", " ", text))
    return "".join(stripped.split()) or "".join(text.split())


def data_dir(cfg, *parts):
    path = home() / "data" / cfg["_name"]
    path = path.joinpath(*parts)
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_json(path, default=None):
    path = Path(path)
    if not path.exists():
        if default is not None:
            return default
        raise SpError(f"File not found: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise SpError(f"{path} is not valid JSON: {exc}") from exc


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temp, path)
    return path


def write_json(path, value):
    return write_text(path, json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def read_jsonl(path):
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_jsonl(path, value):
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(value, ensure_ascii=False) + "\n")


def csv_safe(value):
    """Stop spreadsheet apps from running a cell as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def write_csv(path, columns, rows):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        for row in rows:
            writer.writerow([csv_safe(row.get(c)) for c in columns])
    return Path(path)


def normalise(text):
    """Compare quotes without tripping on case, spacing or curly punctuation."""
    table = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-"})
    return " ".join(str(text).translate(table).lower().split())


def numbers_in(text):
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,.]*", str(text))}


_PERSONAL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\+\d[\d ().-]{7,}\d|linkedin\.com/in/", re.I)


def personal_data(value):
    """Emails, phone numbers and personal profile links have no place in records."""
    return sorted(set(_PERSONAL.findall(json.dumps(value, ensure_ascii=False))))
