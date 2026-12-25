"""Post-call (stage 7): scorecard, CRM record and AE handoff. Code scores and checks; the model only reads."""
import hashlib

import core

VERDICTS = {"ready_for_ae": "Ready for AE", "nurture": "Nurture", "disqualify": "Disqualify"}


def check_elements(cfg, payload, notes):
    """Keep a status only when its quoted evidence really is in the notes."""
    method = cfg["methodology"]
    wanted = {e["id"]: e for e in method["elements"]}
    given = {}
    flags = []
    for item in payload["elements"]:
        if item["id"] not in wanted:
            raise core.SpError(f"'{item['id']}' is not a {method['name']} element.")
        if item["id"] in given:
            raise core.SpError(f"Element '{item['id']}' appears twice.")
        given[item["id"]] = item
    haystack = core.normalise(notes)
    result = []
    for element in method["elements"]:
        item = given.get(element["id"], {"status": "unknown", "evidence": []})
        quotes = [q for q in item["evidence"] if core.normalise(q) and core.normalise(q) in haystack]
        status = item["status"]
        if len(quotes) < len(item["evidence"]):
            flags.append(f"{element['name']}: removed a quote that is not in the notes")
        if status != "unknown" and not quotes:
            flags.append(f"{element['name']}: '{status}' changed to unknown, no quoted evidence")
            status = "unknown"
        if status == "unknown":
            quotes = []
        question = "" if status == "confirmed" else (item.get("next_question") or element["question"])
        result.append({"id": element["id"], "name": element["name"], "status": status,
                       "evidence": quotes, "next_question": question})
    return result, flags


def score(cfg, elements, disqualifiers):
    method = cfg["methodology"]
    weights = {e["id"]: e["weight"] for e in method["elements"]}
    points = method["status_points"]
    total = round(100 * sum(weights[e["id"]] * points[e["status"]] for e in elements) / sum(weights.values()), 1)
    status = {e["id"]: e["status"] for e in elements}
    blockers = [e["name"] for e in method["elements"] if e["required_for_ready"] and status[e["id"]] != "confirmed"]
    if disqualifiers or total < method["disqualify_below"]:
        verdict = "disqualify"
    elif total >= method["ready_min_score"] and not blockers:
        verdict = "ready_for_ae"
    else:
        verdict = "nurture"
    return total, verdict, blockers


def check_disqualifiers(cfg, payload, notes):
    allowed = {d["id"]: d["description"] for d in cfg["methodology"]["disqualifiers"]}
    haystack = core.normalise(notes)
    kept, flags = [], []
    for item in payload.get("disqualifiers", []):
        if item["id"] not in allowed:
            flags.append(f"ignored unknown disqualifier '{item['id']}'")
        elif not core.normalise(item["evidence"]) or core.normalise(item["evidence"]) not in haystack:
            flags.append(f"ignored disqualifier '{item['id']}': its quote is not in the notes")
        else:
            kept.append({**item, "description": allowed[item["id"]]})
    return kept, flags


def check_value(field, value, call_date):
    """Return (clean value, problem). Bad values are rejected, never repaired."""
    kind = field["type"]
    if kind == "picklist":
        if value not in field["values"]:
            return None, f"'{value}' is not an allowed value ({', '.join(field['values'])})"
    elif kind == "date":
        date = core.parse_date(value)
        if not date:
            return None, f"'{value}' is not a real date"
        if field.get("future") and date < call_date:
            return None, f"'{value}' is before the call on {call_date}"
    elif kind == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            return None, f"'{value}' is not a positive number"
    elif not isinstance(value, str):
        return None, f"'{value}' is not text"
    if core.personal_data(value):
        return None, "contains personal contact details"
    return value, None


def crm_record(cfg, payload, notes, scorecard, lead_source):
    call_date = core.parse_date(payload["call_date"])
    haystack = core.normalise(notes)
    given = dict(payload["crm"])
    record, missing, rejected = {}, [], []
    for field in cfg["crm"]["fields"]:
        name, source = field["name"], field["source"]
        item = given.pop(name, None)
        value = None
        if source == "account":
            value = payload["company"]
        elif source == "lead":
            value = lead_source
        elif item and item.get("value") not in (None, ""):
            quote = core.normalise(item.get("evidence") or "")
            if not quote or quote not in haystack:
                rejected.append({"field": name, "value": item["value"], "why": "no matching quote in the notes"})
            else:
                value, problem = check_value(field, item["value"], call_date)
                if problem:
                    rejected.append({"field": name, "value": item["value"], "why": problem})
        record[name] = value
        if value is None and field["required"]:
            missing.append(name)
    rejected += [{"field": k, "value": v.get("value"), "why": "not a CRM field in the config"} for k, v in given.items()]
    prefix = core.slug(cfg["methodology"]["name"]).replace("-", "_")
    record["qualification_score"] = scorecard["score"]
    record["qualification_verdict"] = scorecard["verdict"]
    for element in scorecard["elements"]:
        quote = f": {element['evidence'][0]}" if element["evidence"] else ""
        record[f"{prefix}_{element['id']}"] = element["status"] + quote
    return {"system": cfg["crm"]["system"], "record": record, "missing_required": missing, "rejected": rejected}


def lead_source_for(cfg, company):
    accounts = core.read_json(core.data_dir(cfg) / "accounts.json", default={})
    account = accounts.get(core.company_key(company))
    if not account:
        return None
    newest = max(account["triggers"], key=lambda t: t["date"])
    return f"Signal: {newest['type']} ({newest['source_url']})"


def run(cfg, payload, notes):
    core.check_schema(payload, "postcall")
    elements, flags = check_elements(cfg, payload, notes)
    disqualifiers, more = check_disqualifiers(cfg, payload, notes)
    flags += more
    digest = hashlib.sha256(core.normalise(notes).encode()).hexdigest()[:12]
    folder = core.data_dir(cfg, "calls")
    stem = core.slug(payload["company"])
    history = core.read_json(folder / f"{stem}.json", default=[])
    history = [h for h in history if h["notes_hash"] != digest]
    previous = history[-1] if history else None
    if previous:  # silence on a later call does not erase what an earlier one established
        before = {e["id"]: e for e in previous["elements"]}
        for element in elements:
            old = before.get(element["id"])
            if element["status"] == "unknown" and old and old["status"] != "unknown":
                element.update(status=old["status"], evidence=old["evidence"], next_question=old["next_question"],
                               carried_from=old.get("carried_from", previous["call_date"]))
    total, verdict, blockers = score(cfg, elements, disqualifiers)
    changes = []
    if previous:
        before = {e["id"]: e["status"] for e in previous["elements"]}
        changes = [f"{e['name']}: {before.get(e['id'], 'unknown')} -> {e['status']}"
                   for e in elements if before.get(e["id"], "unknown") != e["status"]]
    scorecard = {
        "company": payload["company"], "call_date": payload["call_date"],
        "methodology": cfg["methodology"]["name"], "elements": elements, "score": total,
        "verdict": verdict, "not_confirmed_but_required": blockers, "disqualifiers": disqualifiers,
        "previous_score": previous["score"] if previous else None,
        "score_change": round(total - previous["score"], 1) if previous else None,
        "changes": changes, "flags": flags, "notes_hash": digest,
    }
    crm = crm_record(cfg, payload, notes, scorecard, lead_source_for(cfg, payload["company"]))
    handoff = render_handoff(cfg, payload, scorecard, crm, notes)
    core.write_json(folder / f"{stem}.json", history + [scorecard])
    core.write_text(folder / f"{stem}-scorecard.md", render_scorecard(cfg, scorecard))
    core.write_text(folder / f"{stem}-handoff.md", handoff)
    out = core.data_dir(cfg, "crm")
    core.write_json(out / f"{stem}.json", crm)
    core.write_csv(out / f"{stem}.csv", list(crm["record"]), [crm["record"]])
    return {
        "score": total, "verdict": verdict, "score_change": scorecard["score_change"], "flags": flags,
        "missing_required": crm["missing_required"], "rejected": crm["rejected"],
        "files": [str(folder / f"{stem}-scorecard.md"), str(folder / f"{stem}-handoff.md"),
                  str(out / f"{stem}.json"), str(out / f"{stem}.csv")],
    }


def render_scorecard(cfg, card):
    lines = [f"# {card['methodology']} scorecard: {card['company']}", "", core.label(cfg).strip(), "",
             f"**Score {card['score']}/100. Verdict: {VERDICTS[card['verdict']]}.** Call date {card['call_date']}."]
    if card["previous_score"] is not None:
        lines.append(f"Change since last score: {card['score_change']:+} (was {card['previous_score']}).")
        lines += [f"- {c}" for c in card["changes"]]
    lines += ["", "| Element | Status | Evidence from the notes | Next question |", "| - | - | - | - |"]
    for e in card["elements"]:
        evidence = " ".join(f"\"{q}\"" for q in e["evidence"]).replace("|", "/")
        if e.get("carried_from"):
            evidence += f" (from {e['carried_from']})"
        lines.append(f"| {e['name']} | {e['status']} | {evidence} | {e['next_question'].replace('|', '/')} |")
    if card["disqualifiers"]:
        lines += ["", "## Disqualifiers", ""]
        lines += [f"- {d['description']}: \"{d['evidence']}\"" for d in card["disqualifiers"]]
    if card["flags"]:
        lines += ["", "## Flags from the checks", ""] + [f"- {f}" for f in card["flags"]]
    return "\n".join(lines) + "\n"


def render_handoff(cfg, payload, card, crm, notes):
    text = payload["handoff"]
    known = core.numbers_in(notes + payload["call_date"])
    brief = core.data_dir(cfg, "briefs") / f"{core.slug(payload['company'])}.json"
    if brief.exists():
        known |= core.numbers_in(brief.read_text(encoding="utf-8"))
    unsupported = core.numbers_in(" ".join(text.values())) - known
    if unsupported:
        raise core.SpError(f"Handoff states numbers found in neither the notes nor the brief: {', '.join(sorted(unsupported))}")
    by_status = lambda s: [e for e in card["elements"] if e["status"] == s]
    lines = [f"# AE handoff: {card['company']}", "", core.label(cfg).strip(), "",
             f"**{VERDICTS[card['verdict']]}**, {card['methodology']} {card['score']}/100", "",
             "## Why this account", "", text["why_account"], "", "## Why now", "", text["why_now"], "",
             "## Confirmed", ""]
    lines += [f"- {e['name']}: \"{e['evidence'][0]}\"" for e in by_status("confirmed")] or ["- Nothing yet"]
    lines += ["", "## Assumed, still to verify", ""]
    lines += [f"- {e['name']}: {e['next_question']}" for e in by_status("assumed")] or ["- Nothing"]
    lines += ["", "## Unknown", ""]
    lines += [f"- {e['name']}: {e['next_question']}" for e in by_status("unknown")] or ["- Nothing"]
    lines += ["", "## Recommended next step", "", text["next_step"]]
    if crm["missing_required"]:
        lines += ["", f"CRM fields still missing: {', '.join(crm['missing_required'])}"]
    return "\n".join(lines) + "\n"
