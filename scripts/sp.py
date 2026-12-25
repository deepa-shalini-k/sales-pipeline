"""The one command line the skills call. Every result prints as JSON; problems print as plain text."""
import argparse
import csv
import datetime as dt
import json
import sys
import time

import accounts
import core
import drafting
import qualify
import tracker


def payload(path):
    return core.read_json(path)


def today(value):
    if not value:
        return dt.date.today()
    date = core.parse_date(value)
    if not date:
        raise core.SpError(f"'{value}' is not a real date (YYYY-MM-DD)")
    return date


def cmd_config(args):
    if args.file:
        cfg = core.yaml_lite.load(core.Path(args.file).read_text(encoding="utf-8"))
        errors = core.config_errors(cfg)
        if errors:
            raise core.SpError("Config is not valid:\n  - " + "\n  - ".join(errors))
        return {"valid": True, "file": args.file}
    if not args.config:
        return {"configs": core.list_configs()}
    cfg = core.load_config(args.config)
    return {"summary": core.config_summary(cfg), "path": str(core.find_config(args.config)),
            "data_dir": str(core.data_dir(cfg)), "config": cfg}


def cmd_seen(args):
    cfg = core.load_config(args.config)
    stored = core.read_json(core.data_dir(cfg) / "accounts.json", default={})
    return {"seen": sorted(a["company"] for a in stored.values()), "today": dt.date.today().isoformat()}


def cmd_links(args):
    def urls(value):
        if isinstance(value, dict):
            return [u for k, v in value.items() for u in ([v] if k == "source_url" else urls(v))]
        if isinstance(value, list):
            return [u for v in value for u in urls(v)]
        return []

    results = accounts.check_links(urls(core.read_json(args.file)))
    return {"checked": len(results), "not_ok": [r for r in results if r["state"] != "ok"]}


def cmd_runlog(args):
    cfg = core.load_config(args.config)
    marker = core.home() / "data" / ".run.json"
    core.write_json(marker, {"config": cfg["_name"], "stage": args.stage, "started": time.time()})
    return {"logging": args.stage}


def cmd_import(args):
    """Rebuild local state from CSV tabs kept in the Claude app."""
    cfg = core.load_config(args.config)
    with open(args.file, encoding="utf-8-sig", newline="") as handle:
        rows = [{k: v.lstrip("'") for k, v in r.items() if v not in (None, "")} for r in csv.DictReader(handle)]
    if args.kind == "outreach":
        for r in rows:
            if "step" in r:
                r["step"] = int(r["step"])
        logged = sum(tracker.log_event(cfg, r)["logged"] for r in sorted(rows, key=lambda r: (r["date"], r["event"] != "sent")))
        return {"imported": logged}
    store = core.data_dir(cfg) / "accounts.json"
    known = core.read_json(store, default={})
    added = 0
    for r in rows:
        key = core.company_key(r["company"])
        if key in known:
            continue
        trigger = {"type": "imported", "summary": r.get("trigger", ""), "date": r.get("trigger_date", ""),
                   "source_url": r.get("source_url", ""), "retrieved": r.get("retrieved", "")}
        known[key] = {"company": r["company"], "country": r.get("country"), "segment": r.get("segment"),
                      "score": int(r.get("score", 0)), "fit": r.get("fit", "weak"), "reason": r.get("reason", ""),
                      "unknowns": [u for u in r.get("unknowns", "").split(", ") if u],
                      "first_seen": r.get("first_seen", ""), "triggers": [trigger]}
        added += 1
    core.write_json(store, known)
    return {"imported": added}


def cmd_export(args):
    cfg = core.load_config(args.config)
    folder = core.data_dir(cfg, "export")
    events = core.read_jsonl(tracker.log_path(cfg))
    core.write_csv(folder / "outreach.csv", ["date", "account", "channel", "persona", "step", "variant", "event"], events)
    records = [core.read_json(p)["record"] for p in sorted((core.data_dir(cfg) / "crm").glob("*.json"))]
    core.write_csv(folder / "crm.csv", list(records[0]) if records else ["account_name"], records)
    stored = core.read_json(core.data_dir(cfg) / "accounts.json", default={})
    core.write_csv(folder / "accounts.csv", accounts.COLUMNS, [accounts.row(a) for a in accounts.ranked_accounts(stored)])
    return {"exported_to": str(folder)}


def build_parser():
    parser = argparse.ArgumentParser(prog="sp", description="Sales pipeline deterministic steps")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, help_text, run, needs_config=True, takes_input=False):
        p = sub.add_parser(name, help=help_text)
        if needs_config:
            p.add_argument("--config", required=True)
        if takes_input:
            p.add_argument("--input", required=True, help="JSON file written by the skill")
        p.set_defaults(run=run)
        return p

    p = add("config", "list, show or validate configs", cmd_config, needs_config=False)
    p.add_argument("--config")
    p.add_argument("--file", help="validate this YAML file")
    add("seen", "accounts already found", cmd_seen)
    p = add("digest", "score and store new accounts", None, takes_input=True)
    p.set_defaults(run=lambda a: accounts.add_candidates(core.load_config(a.config), payload(a.input)))
    for name, help_text, function in (
        ("brief", "check and store a research brief", accounts.save_brief),
        ("usecases", "check and rank use cases", drafting.save_use_cases),
        ("outreach", "check and store drafts", drafting.save_outreach),
        ("callplan", "check and store a call plan", drafting.save_call_plan),
        ("log", "log a send or an outcome", tracker.log_event),
    ):
        add(name, help_text, lambda a, f=function: f(core.load_config(a.config), payload(a.input)), takes_input=True)
    p = add("postcall", "score, CRM record and handoff", None, takes_input=True)
    p.add_argument("--notes", required=True)
    p.set_defaults(run=lambda a: qualify.run(core.load_config(a.config), payload(a.input),
                                             core.Path(a.notes).read_text(encoding="utf-8-sig")))
    p = add("report", "weekly pipeline report", None)
    p.add_argument("--week-ending")
    p.set_defaults(run=lambda a: tracker.report(core.load_config(a.config), today(a.week_ending)))
    p = add("links", "check that sources respond", cmd_links, needs_config=False)
    p.add_argument("--file", required=True)
    p = add("runlog", "mark the start of a stage for token logging", cmd_runlog)
    p.add_argument("--stage", required=True)
    add("export", "write CSV tabs", cmd_export)
    p = add("import", "load CSV tabs", cmd_import)
    p.add_argument("--kind", choices=["accounts", "outreach"], required=True)
    p.add_argument("--file", required=True)
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        print(json.dumps(args.run(args), indent=2, ensure_ascii=False))
    except (core.SpError, core.yaml_lite.YamlError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
