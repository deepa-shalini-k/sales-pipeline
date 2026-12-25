"""Use-case mapper (stage 3), outreach checks (stage 4) and call plans (stage 6)."""
import datetime as dt
import re

import core
from accounts import account_file, facts_of, load_brief

BANNED = [
    "i hope this finds you well", "hope this email finds you", "i hope you are well", "i hope you're well",
    "pick your brain", "just checking in", "touching base", "circle back", "quick question for you",
    "i came across your profile", "in today's fast-paced", "game-changer", "game changing", "revolutionize",
    "revolutionise", "synergy", "cutting-edge", "unlock the power",
]


def save_use_cases(cfg, payload):
    core.check_schema(payload, "usecases")
    brief = load_brief(cfg, payload["company"])
    facts = facts_of(brief)
    products = {p["id"]: p for p in cfg["seller"]["products"]}
    personas = {p["role"].lower() for p in cfg["personas"]} | {p["role"].lower() for p in brief["personas"]}
    errors = []
    for i, case in enumerate(payload["use_cases"], 1):
        where = f"use case {i}"
        if case["product"] not in products:
            errors.append(f"{where}: product '{case['product']}' is not in the catalogue {sorted(products)}")
        elif case["capability"] not in products[case["product"]]["capabilities"]:
            errors.append(f"{where}: '{case['capability']}' is not a capability of {case['product']}")
        if case["persona"].lower() not in personas:
            errors.append(f"{where}: persona '{case['persona']}' is in neither the config nor the brief")
        missing = [f for f in case["fact_ids"] if f not in facts]
        if missing:
            errors.append(f"{where}: fact id(s) not in the brief: {', '.join(missing)}")
    if errors:
        raise core.SpError("Use cases rejected:\n  - " + "\n  - ".join(errors))

    def rank(case):
        return 2 * case["evidence_strength"] + 2 * case["pain_relevance"] + min(len(set(case["fact_ids"])), 3)

    payload["use_cases"].sort(key=lambda c: (-rank(c), c["title"]))
    for case in payload["use_cases"]:
        case["rank_score"] = rank(case)
    path = account_file(cfg, "usecases", payload["company"])
    core.write_json(path, payload)
    lines = [f"# {payload['company']}: use cases", "", core.label(cfg).strip(), ""]
    for n, c in enumerate(payload["use_cases"], 1):
        cites = ", ".join(f"[{i}]({facts[i]['source_url']})" for i in c["fact_ids"])
        lines += [
            f"## {n}. {c['title']}", "",
            f"- Function: {c['function']}", f"- Capability: {c['capability']}",
            f"- Product: {products[c['product']]['name']}", f"- Owner: {c['persona']}",
            f"- Example: {c['example']}", f"- Why this rank ({c['rank_score']}): {c['reason']}",
            f"- Evidence: {cites}", "",
        ]
    core.write_text(path.with_suffix(".md"), "\n".join(lines) + "\n")
    return {"use_cases": str(path.with_suffix(".md")), "count": len(payload["use_cases"])}


def outreach_errors(cfg, brief, payload):
    facts = facts_of(brief)
    rules = cfg["outreach"]
    touches = {t["step"]: t for t in rules["touches"]}
    banned = BANNED + [p.lower() for p in rules.get("banned_phrases", [])]
    seller_text = str(cfg["seller"])
    errors = []
    steps = sorted(m["step"] for m in payload["messages"])
    if steps != sorted(touches):
        errors.append(f"expected exactly one message for each step {sorted(touches)}, got {steps}")
    for message in payload["messages"]:
        where = f"step {message['step']}"
        touch = touches.get(message["step"])
        if not touch:
            continue
        body = message["body"]
        subject = message.get("subject") or ""
        everything = f"{subject}\n{body}"
        if message["channel"] != touch["channel"]:
            errors.append(f"{where}: channel must be {touch['channel']}")
        if touch["subject"] and not subject.strip():
            errors.append(f"{where}: needs a subject line")
        words = len(body.split())
        if words > touch["max_words"]:
            errors.append(f"{where}: {words} words, limit is {touch['max_words']}")
        flat = core.normalise(everything)
        errors += [f"{where}: generic phrase '{p}'" for p in banned if core.normalise(p) in flat]
        fact = facts.get(message["fact_id"])
        anchor = core.normalise(message["anchor"])
        if not fact:
            errors.append(f"{where}: fact id '{message['fact_id']}' is not in the brief")
        elif len(anchor) < 4 and not any(c.isdigit() for c in anchor):
            errors.append(f"{where}: anchor '{message['anchor']}' is too short to show a specific fact")
        elif anchor not in core.normalise(body) or anchor not in core.normalise(fact["claim"]):
            errors.append(f"{where}: anchor '{message['anchor']}' must appear in both the message and fact {message['fact_id']}")
        known = core.numbers_in(" ".join(f["claim"] for f in facts.values()) + seller_text)
        stated = core.numbers_in(re.sub(r"\d+[- ]?min(ute)?s?\b", " ", everything, flags=re.I))
        errors += [f"{where}: number '{n}' is not in the research or the config" for n in sorted(stated - known)]
        if re.search(r"\[[^\]]*name[^\]]*\]", everything, re.I) is None and core.personal_data(everything):
            errors.append(f"{where}: contains personal contact details")
    return errors


def save_outreach(cfg, payload, start=None):
    core.check_schema(payload, "outreach")
    brief = load_brief(cfg, payload["company"])
    errors = outreach_errors(cfg, brief, payload)
    if errors:
        raise core.SpError("Drafts rejected:\n  - " + "\n  - ".join(errors))
    facts = facts_of(brief)
    start = start or dt.date.today()
    touches = {t["step"]: t for t in cfg["outreach"]["touches"]}
    payload["messages"].sort(key=lambda m: m["step"])
    for message in payload["messages"]:
        day = touches[message["step"]]["day"]
        message["day"] = day
        message["suggested_date"] = (start + dt.timedelta(days=day - 1)).isoformat()
        message["source_url"] = facts[message["fact_id"]]["source_url"]
    payload["label"] = "work sample, draft only" if cfg["mode"] == "draft_only" else "draft, needs your approval"
    name = f"{core.slug(payload['company'])}--{core.slug(payload['persona'])}"
    path = core.data_dir(cfg, "outreach") / f"{name}.json"
    core.write_json(path, payload)
    lines = [f"# Outreach: {payload['persona']} at {payload['company']}", "",
             core.label(cfg) + "Review every message before using it. The plugin never sends.", ""]
    for m in payload["messages"]:
        lines += [f"## Step {m['step']}: {m['channel']}, day {m['day']} ({m['suggested_date']})", ""]
        if m.get("subject"):
            lines += [f"**Subject:** {m['subject']}", ""]
        lines += [m["body"], "", f"Fact used: {facts[m['fact_id']]['claim']} [source]({m['source_url']}). Variant: `{m['variant']}`", ""]
    core.write_text(path.with_suffix(".md"), "\n".join(lines) + "\n")
    return {"outreach": str(path.with_suffix(".md")), "label": payload["label"]}


def save_call_plan(cfg, payload):
    core.check_schema(payload, "callplan")
    elements = {e["id"]: e["name"] for e in cfg["methodology"]["elements"]}
    errors = [f"question {i}: '{q['element']}' is not a {cfg['methodology']['name']} element"
              for i, q in enumerate(payload["questions"], 1) if q["element"] not in elements]
    if errors:
        raise core.SpError("Call plan rejected:\n  - " + "\n  - ".join(errors))
    covered = {q["element"] for q in payload["questions"]}
    lines = [f"# Call plan: {payload['persona']} at {payload['company']}", "", core.label(cfg).strip(), "",
             "## Goal", "", payload["goal"], "", "## Discovery questions", ""]
    lines += [f"{n}. {q['question']} *({elements[q['element']]})*" for n, q in enumerate(payload["questions"], 1)]
    lines += ["", "## Likely objections", ""]
    lines += [f"- **{o['objection']}** {o['response']}" for o in payload["objections"]]
    lines += ["", "## Demo idea", "", payload["demo_idea"]]
    gaps = [n for i, n in elements.items() if i not in covered]
    if gaps:
        lines += ["", f"Not covered on this call: {', '.join(gaps)}"]
    name = f"{core.slug(payload['company'])}--{core.slug(payload['persona'])}"
    path = core.data_dir(cfg, "callplans") / f"{name}.md"
    core.write_text(path, "\n".join(lines) + "\n")
    return {"call_plan": str(path), "questions": len(payload["questions"]), "not_covered": gaps}
