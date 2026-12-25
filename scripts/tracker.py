"""Outreach tracker (stage 5 in the run order): log sends and outcomes, compute the metrics."""
import datetime as dt

import core

OUTCOMES = ("reply", "positive_reply", "meeting_booked", "no")
POSITIVE = {"positive_reply", "meeting_booked"}


def log_path(cfg):
    return core.data_dir(cfg) / "outreach_log.jsonl"


def contact_key(event):
    return core.company_key(event["account"]), event["persona"].strip().lower()


def log_event(cfg, payload):
    if cfg["mode"] != "live":
        raise core.SpError("This config is draft-only: nothing is sent, so there is nothing to log.")
    core.check_schema(payload, "logevent")
    date = core.parse_date(payload["date"])
    if date > dt.date.today():
        raise core.SpError("The date is in the future.")
    if core.personal_data(payload):
        raise core.SpError("Log the app or company and the role, not emails, phone numbers or profile links.")
    events = core.read_jsonl(log_path(cfg))
    sends = [e for e in events if e["event"] == "sent" and contact_key(e) == contact_key(payload)]
    if payload["event"] == "sent":
        if "step" not in payload or "channel" not in payload:
            raise core.SpError("A send needs a channel and a sequence step.")
        if any(e["step"] == payload["step"] for e in sends):
            return {"logged": False, "why": "that step is already logged for this contact"}
        payload.setdefault("variant", "default")
    else:
        if not any(core.parse_date(e["date"]) <= date for e in sends):
            raise core.SpError("Log the send first: there is no earlier message to this contact.")
        if any(e["event"] == payload["event"] and e["date"] == payload["date"] and contact_key(e) == contact_key(payload) for e in events):
            return {"logged": False, "why": "that outcome is already logged"}
    core.append_jsonl(log_path(cfg), payload)
    return {"logged": True, "log": str(log_path(cfg))}


def rate(part, whole):
    return round(100 * part / whole, 1) if whole else None


def metrics(events, start=None, end=None):
    """Rates are per contact (account + persona), so follow-ups do not dilute them."""
    contacts = {}
    for event in sorted(events, key=lambda e: e["date"]):  # stable: log order breaks ties
        day = event["date"]
        if (start and day < start) or (end and day > end):
            continue
        contact = contacts.setdefault(contact_key(event), {"sends": [], "outcomes": set(), "credit": None})
        if event["event"] == "sent":
            contact["sends"].append(event)
        else:
            if not contact["outcomes"] and contact["sends"]:
                contact["credit"] = contact["sends"][-1]["variant"]
            contact["outcomes"].add(event["event"])
    reached = {k: c for k, c in contacts.items() if c["sends"]}

    def summary(group):
        n = len(group)
        replied = sum(bool(c["outcomes"]) for c in group)
        positive = sum(bool(c["outcomes"] & POSITIVE) for c in group)
        meetings = sum("meeting_booked" in c["outcomes"] for c in group)
        return {"contacts": n, "messages_sent": sum(len(c["sends"]) for c in group), "replied": replied,
                "positive": positive, "meetings": meetings, "reply_rate": rate(replied, n),
                "positive_reply_rate": rate(positive, n), "meeting_rate": rate(meetings, n)}

    total = summary(list(reached.values()))
    total["by_persona"] = {p: summary([c for (_, q), c in reached.items() if q == p])
                           for p in sorted({p for _, p in reached})}
    variants = sorted({s["variant"] for c in reached.values() for s in c["sends"]})
    total["by_variant"] = {}
    for variant in variants:
        got = [c for c in reached.values() if any(s["variant"] == variant for s in c["sends"])]
        replies = sum(c["credit"] == variant for c in got)
        total["by_variant"][variant] = {"contacts": len(got), "replies_credited": replies, "reply_rate": rate(replies, len(got))}
    return total


def report(cfg, week_ending=None):
    end = week_ending or dt.date.today()
    start = end - dt.timedelta(days=6)
    events = core.read_jsonl(log_path(cfg))
    week = [e for e in events if start.isoformat() <= e["date"] <= end.isoformat()]
    data = {
        "week": [start.isoformat(), end.isoformat()],
        "activity_this_week": {k: sum(e["event"] == k for e in week) for k in ("sent",) + OUTCOMES},
        "to_date": metrics(events, end=end.isoformat()),
    }
    show = lambda v: "n/a" if v is None else f"{v}%"
    total = data["to_date"]
    lines = [f"# Pipeline report, {start} to {end}", "", core.label(cfg).strip(), "", "## This week", ""]
    lines += [f"- {k.replace('_', ' ')}: {v}" for k, v in data["activity_this_week"].items()]
    lines += ["", "## To date (rates are per contact)", "",
              f"- Contacts: {total['contacts']}, messages sent: {total['messages_sent']}",
              f"- Reply rate: {show(total['reply_rate'])} ({total['replied']}/{total['contacts']})",
              f"- Positive reply rate: {show(total['positive_reply_rate'])} ({total['positive']}/{total['contacts']})",
              f"- Meetings booked: {total['meetings']} ({show(total['meeting_rate'])})",
              "", "## By persona", "", "| Persona | Contacts | Reply | Positive | Meetings |", "| - | - | - | - | - |"]
    lines += [f"| {p} | {m['contacts']} | {show(m['reply_rate'])} | {show(m['positive_reply_rate'])} | {m['meetings']} |"
              for p, m in total["by_persona"].items()]
    lines += ["", "## By message variant", "", "| Variant | Contacts who got it | Replies after it | Rate |", "| - | - | - | - |"]
    lines += [f"| {v} | {m['contacts']} | {m['replies_credited']} | {show(m['reply_rate'])} |" for v, m in total["by_variant"].items()]
    path = core.data_dir(cfg, "reports") / f"{end.isoformat()}.md"
    core.write_text(path, "\n".join(lines) + "\n")
    core.write_json(path.with_suffix(".json"), data)
    return {"report": str(path), **data}
