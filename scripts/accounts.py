"""Signal finder (stage 1) and research brief (stage 2): source checks, fit score, de-duplication."""
import urllib.request

import core

COLUMNS = ["company", "country", "segment", "employees", "score", "fit", "trigger", "trigger_date",
           "source_url", "retrieved", "reason", "unknowns", "first_seen"]


def sourced(item, as_of):
    """A fact counts only with a URL and a real retrieval date that is not in the future."""
    retrieved = core.parse_date(item.get("retrieved"))
    return core.is_url(item.get("source_url")) and retrieved is not None and retrieved <= as_of


def fit_score(cfg, account, as_of):
    """Deterministic 0-100 score. Unknown values earn nothing and are listed."""
    rules = cfg["fit_scoring"]
    weights = {t["type"]: t["weight"] for t in cfg["triggers"]}
    best = {}
    for trigger in account["triggers"]:
        age = (as_of - core.parse_date(trigger["date"])).days
        if trigger["type"] not in weights or age > rules["max_age_days"] or age < 0:
            continue
        value = weights[trigger["type"]] * (1.0 if age <= rules["fresh_days"] else 0.5)
        best[trigger["type"]] = max(value, best.get(trigger["type"], 0))
    parts = {"triggers": min(1.0, sum(best.values()) / rules["trigger_saturation"])}
    unknowns = []

    def match(label, value, allowed):
        if "*" in allowed:
            return 1.0
        if value in (None, ""):
            unknowns.append(label)
            return 0.0
        return 1.0 if str(value).lower() in {a.lower() for a in allowed} else 0.0

    parts["vertical"] = match("segment", account.get("segment"), cfg["vertical"]["segments"])
    parts["geography"] = match("country", account.get("country"), cfg["geography"]["countries"])
    employees = account.get("employees")
    band = cfg["company_size"]["employees"]
    if employees is None:
        unknowns.append("employees")
        parts["size"] = 0.0
    else:
        parts["size"] = 1.0 if band["min"] <= employees <= band["max"] else 0.0
    total = sum(rules["weights"].values())
    score = round(100 * sum(rules["weights"][k] * parts[k] for k in rules["weights"]) / total)
    cut = rules["thresholds"]
    fit = "strong" if score >= cut["strong"] else "moderate" if score >= cut["moderate"] else "weak"
    return {"score": score, "fit": fit, "unknowns": unknowns, "live_triggers": sorted(best)}


def excluded(cfg, account):
    rules = cfg["exclusions"]
    key = core.company_key(account["company"])
    if key in {core.company_key(c) for c in rules["companies"]} or key == core.company_key(cfg["seller"]["company"]):
        return "company is on the exclusion list"
    kind = (account.get("company_type") or "").lower()
    if kind and kind in {t.lower() for t in rules["types"]}:
        return f"company type '{kind}' is excluded"
    country, allowed = account.get("country"), cfg["geography"]["countries"]
    if country and "*" not in allowed and country.lower() not in {c.lower() for c in allowed}:
        return f"{country} is outside the target geography"
    return None


def add_candidates(cfg, payload):
    """Turn the model's candidates into new accounts. Safe to run twice."""
    core.check_schema(payload, "candidates")
    as_of = core.parse_date(payload["as_of"])
    store = core.data_dir(cfg) / "accounts.json"
    accounts = core.read_json(store, default={})
    by_domain = {a["domain"]: k for k, a in accounts.items() if a.get("domain")}
    result = {"added": [], "duplicates": [], "skipped": [], "dropped_triggers": []}
    known_types = {t["type"] for t in cfg["triggers"]}

    for candidate in payload["candidates"]:
        name = candidate["company"]
        kept = []
        for trigger in candidate["triggers"]:
            date = core.parse_date(trigger.get("date"))
            problem = None
            if not sourced(trigger, as_of):
                problem = "no source URL and retrieval date"
            elif date is None or date > as_of:
                problem = "no real event date"
            elif (as_of - date).days > cfg["fit_scoring"]["max_age_days"]:
                problem = "too old"
            elif trigger["type"] not in known_types:
                problem = "trigger type is not in the config"
            elif core.personal_data(trigger["summary"]):
                problem = "contains personal data"
            if problem:
                result["dropped_triggers"].append({"company": name, "summary": trigger["summary"], "why": problem})
            else:
                kept.append(trigger)
        key = core.company_key(name)
        domain = (candidate.get("domain") or "").lower().removeprefix("www.") or None
        key = by_domain.get(domain, key)
        why = excluded(cfg, candidate) or (None if kept else "no sourced trigger left")
        if not why and core.personal_data(candidate.get("reason", "")):
            why = "reason contains personal data"
        if why:
            result["skipped"].append({"company": name, "why": why})
            continue
        if key in accounts:
            seen = {(t["type"], t["source_url"]) for t in accounts[key]["triggers"]}
            accounts[key]["triggers"] += [t for t in kept if (t["type"], t["source_url"]) not in seen]
            result["duplicates"].append(name)
            continue
        account = {**candidate, "domain": domain, "triggers": kept, "first_seen": payload["as_of"]}
        account.update(fit_score(cfg, account, as_of))
        accounts[key] = account
        if domain:
            by_domain[domain] = key
        result["added"].append(name)

    limit = cfg["schedule"]["accounts_per_run"]
    if len(result["added"]) > limit:
        ranked = sorted(result["added"], key=lambda n: (-accounts[core.company_key(n)]["score"], n))
        for name in ranked[limit:]:
            accounts.pop(core.company_key(name), None)
            result["skipped"].append({"company": name, "why": f"over the limit of {limit} per run"})
        result["added"] = ranked[:limit]

    core.write_json(store, accounts)
    core.write_csv(core.data_dir(cfg) / "accounts.csv", COLUMNS, [row(a) for a in ranked_accounts(accounts)])
    result["digest"] = str(write_digest(cfg, accounts, payload["as_of"], result))
    return result


def ranked_accounts(accounts):
    return sorted(accounts.values(), key=lambda a: (-a["score"], a["company"].lower()))


def row(account):
    newest = max(account["triggers"], key=lambda t: t["date"])
    return {**account, "trigger": newest["summary"], "trigger_date": newest["date"],
            "source_url": newest["source_url"], "retrieved": newest["retrieved"],
            "unknowns": ", ".join(account["unknowns"])}


def write_digest(cfg, accounts, day, result):
    """The digest holds every account first seen that day, so re-runs keep it intact."""
    todays = [a for a in ranked_accounts(accounts) if a["first_seen"] == day]
    folder = core.data_dir(cfg, "digests")
    core.write_json(folder / f"{day}.json", {"config": cfg["_name"], "date": day, "accounts": todays})
    lines = [f"# Account digest, {day}", "", core.label(cfg) + f"{len(todays)} new account(s) for `{cfg['_name']}`.", ""]
    for n, account in enumerate(todays, 1):
        lines.append(f"## {n}. {account['company']}: {account['score']}/100 ({account['fit']} fit)")
        lines.append(f"{account.get('country') or 'country unknown'}; {account.get('segment') or 'segment unknown'}")
        lines.append("")
        lines.append(account["reason"])
        lines.append("")
        for t in account["triggers"]:
            lines.append(f"- {t['type']} ({t['date']}): {t['summary']} [source]({t['source_url']}), retrieved {t['retrieved']}")
        if account["unknowns"]:
            lines.append(f"- Unknown: {', '.join(account['unknowns'])}")
        lines.append("")
    if result["skipped"]:
        lines += ["## Skipped in the last run", ""]
        lines += [f"- {s['company']}: {s['why']}" for s in result["skipped"]]
    return core.write_text(folder / f"{day}.md", "\n".join(lines) + "\n")


def account_file(cfg, kind, company):
    return core.data_dir(cfg, kind) / f"{core.slug(company)}.json"


# ---------- research brief ----------

FACT_SECTIONS = ("business_lines", "triggers", "ai_maturity")


def facts_of(brief):
    return {f["id"]: f for section in FACT_SECTIONS for f in brief[section]}


def save_brief(cfg, payload):
    core.check_schema(payload, "brief")
    as_of = core.parse_date(payload["as_of"])
    found = core.personal_data({k: v for k, v in payload.items() if k != "company"})
    if found:
        raise core.SpError(f"Remove personal data from the brief: {', '.join(found)}")
    ids = [f["id"] for s in FACT_SECTIONS for f in payload[s]]
    if len(ids) != len(set(ids)):
        raise core.SpError("Fact ids must be unique across the brief.")
    dropped = []
    for section in FACT_SECTIONS:
        kept = [f for f in payload[section] if sourced(f, as_of)]
        dropped += [f["claim"] for f in payload[section] if not sourced(f, as_of)]
        payload[section] = kept
    live = set(facts_of(payload))
    functions = []
    for item in payload["buying_functions"]:
        item["fact_ids"] = [i for i in item["fact_ids"] if i in live]
        if item["fact_ids"]:
            functions.append(item)
        else:
            dropped.append(f"buying function '{item['function']}' (no sourced fact behind it)")
    payload["buying_functions"] = functions
    path = account_file(cfg, "briefs", payload["company"])
    core.write_json(path, payload)
    core.write_text(path.with_suffix(".md"), render_brief(cfg, payload))
    return {"brief": str(path.with_suffix(".md")), "facts": len(live), "dropped": dropped}


def render_brief(cfg, brief):
    lines = [f"# {brief['company']}: research brief, {brief['as_of']}", "", core.label(cfg).strip(), ""]
    for section, title in zip(FACT_SECTIONS, ("Business lines", "Recent triggers", "Signs of AI maturity")):
        lines += [f"## {title}", ""]
        lines += [f"- {f['claim']} [source]({f['source_url']}), retrieved {f['retrieved']}" for f in brief[section]] or ["- Unknown"]
        lines.append("")
    lines += ["## Functions likely to buy", ""]
    lines += [f"- **{f['function']}**: {f['rationale']}" for f in brief["buying_functions"]] or ["- Unknown"]
    lines += ["", "## Personas to approach (roles only)", ""]
    lines += [f"- **{p['role']}**: {p['rationale']}" for p in brief["personas"]]
    lines += ["", "## Unknown, and the question that would answer it", ""]
    lines += [f"- {u['topic']}: {u['question']}" for u in brief["unknowns"]] or ["- Nothing listed"]
    return "\n".join(lines) + "\n"


def load_brief(cfg, company):
    path = account_file(cfg, "briefs", company)
    if not path.exists():
        raise core.SpError(f"No brief for {company}. Run /research first.")
    return core.read_json(path)


def check_links(urls, timeout=20):
    """Report which sources respond. A block by the site is not the same as a dead link."""
    results = []
    for url in sorted(set(urls)):
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (link check)"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                status = response.status
        except urllib.error.HTTPError as exc:
            status = exc.code
        except Exception as exc:  # network errors vary by platform
            status = type(exc).__name__
        # Only a missing page is broken. No network (as in a sandbox) or a refusal proves nothing about the link.
        state = "ok" if status == 200 else "BROKEN" if status in (404, 410) else "not checked, open by hand"
        results.append({"url": url, "status": status, "state": state})
    return results
