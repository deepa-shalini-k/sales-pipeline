"""Code-only tests. Run: python -m unittest discover tests"""
import copy
import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import accounts  # noqa: E402
import core  # noqa: E402
import drafting  # noqa: E402
import qualify  # noqa: E402
import tracker  # noqa: E402
import yaml_lite  # noqa: E402

LIFE = "anthropic-emea-lifesciences"
SRC = {"source_url": "https://example.com/news", "retrieved": "2026-10-02"}


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        os.environ["SALES_PIPELINE_HOME"] = folder.name
        self.addCleanup(os.environ.pop, "SALES_PIPELINE_HOME", None)
        self.home = Path(folder.name)


def candidates(*items):
    return {"as_of": "2026-10-02", "candidates": list(items)}


def candidate(name="Acme Bio Ltd", **changes):
    base = {"company": name, "country": "Ireland", "segment": "biotech", "employees": 200, "reason": "Raised a round.",
            "triggers": [{"type": "funding_round", "summary": "Series B", "date": "2026-09-01", **SRC}]}
    return {**base, **changes}


BRIEF = {
    "company": "Acme Bio", "as_of": "2026-10-02",
    "business_lines": [{"id": "b1", "claim": "Acme Bio develops antibody therapies.", **SRC}],
    "triggers": [{"id": "t1", "claim": "Acme Bio raised a Series B of 40 million euros.", **SRC}],
    "ai_maturity": [{"id": "a1", "claim": "No source here"}],
    "buying_functions": [{"function": "R&D", "rationale": "Discovery work", "fact_ids": ["b1"]},
                         {"function": "IT", "rationale": "Unsupported", "fact_ids": ["a1"]}],
    "personas": [{"role": "CIO", "rationale": "Owns tools"}],
    "unknowns": [{"topic": "AI use", "question": "Which tools are approved today?"}],
}


def message(step, channel, **changes):
    base = {"step": step, "channel": channel, "subject": "Your Series B", "variant": "v1", "fact_id": "t1",
            "anchor": "Series B", "body": "Hi [first name], congratulations on the Series B. What changes first? [your name]"}
    return {**base, **changes}


def outreach(**changes):
    return {"company": "Acme Bio", "persona": "CIO",
            "messages": [message(1, "email", **changes), message(2, "email"), message(3, "linkedin", subject=None)]}


class Configs(Case):
    def test_shipped_configs_are_valid(self):
        self.assertEqual(core.list_configs(), ["anthropic-emea-finserv", LIFE, "postable-lovable"])
        for name in core.list_configs():
            core.load_config(name)

    def test_anthropic_configs_are_draft_only(self):
        for name in core.list_configs():
            cfg = core.load_config(name)
            if cfg["seller"]["company"] == "Anthropic":
                self.assertEqual(cfg["mode"], "draft_only")

    def test_bad_config_is_rejected_with_a_clear_message(self):
        cfg = core.load_config(LIFE)
        cfg.pop("_name")
        cfg["mode"] = "auto_send"
        del cfg["geography"]
        text = "\n".join(core.config_errors(cfg))
        self.assertIn("auto_send", text)
        self.assertIn("missing 'geography'", text)

    def test_unknown_product_in_a_use_case_is_rejected(self):
        cfg = core.load_config(LIFE)
        cfg.pop("_name")
        cfg["use_cases"][0]["product"] = "ghost"
        self.assertIn("ghost", core.config_errors(cfg)[0])

    def test_template_is_rejected_until_filled_in(self):
        cfg = yaml_lite.load((ROOT / "config" / "template.yaml").read_text(encoding="utf-8"), force_lite=True)
        self.assertTrue(core.config_errors(cfg))

    @unittest.skipUnless(yaml_lite._pyyaml, "PyYAML not installed")
    def test_lite_reader_matches_pyyaml(self):
        for path in (ROOT / "config").glob("*.yaml"):
            text = path.read_text(encoding="utf-8")
            self.assertEqual(yaml_lite.load(text, force_lite=True), yaml_lite.load(text), path.name)

    def test_lite_reader_refuses_what_it_cannot_read(self):
        with self.assertRaises(yaml_lite.YamlError):
            yaml_lite.load("a: |\n  text", force_lite=True)


class Digest(Case):
    def test_second_run_adds_no_duplicates(self):
        cfg = core.load_config(LIFE)
        first = accounts.add_candidates(cfg, candidates(candidate()))
        second = accounts.add_candidates(cfg, candidates(candidate("ACME BIO")))
        self.assertEqual(first["added"], ["Acme Bio Ltd"])
        self.assertEqual((second["added"], second["duplicates"]), ([], ["ACME BIO"]))
        self.assertIn("Acme Bio Ltd", Path(second["digest"]).read_text(encoding="utf-8"))
        self.assertIn("WORK SAMPLE", Path(second["digest"]).read_text(encoding="utf-8"))

    def test_unsourced_triggers_and_exclusions_are_dropped(self):
        cfg = core.load_config(LIFE)
        bare = candidate("Nosource", triggers=[{"type": "funding_round", "summary": "Rumour", "date": "2026-09-01"}])
        result = accounts.add_candidates(cfg, candidates(
            bare, candidate("Anthropic"), candidate("Uni", company_type="university"), candidate("Far", country="Japan")))
        self.assertEqual(result["added"], [])
        self.assertEqual(len(result["skipped"]), 4)
        self.assertEqual(len(result["dropped_triggers"]), 1)

    def test_score_is_deterministic_and_unknown_earns_nothing(self):
        cfg = core.load_config(LIFE)
        day = dt.date(2026, 10, 2)
        full = accounts.fit_score(cfg, candidate(), day)
        self.assertEqual(full, accounts.fit_score(cfg, candidate(), day))
        self.assertEqual(full["score"], 76)
        unknown = accounts.fit_score(cfg, candidate(employees=None), day)
        self.assertEqual((unknown["score"], unknown["unknowns"]), (66, ["employees"]))

    def test_run_limit(self):
        cfg = core.load_config(LIFE)
        result = accounts.add_candidates(cfg, candidates(*[candidate(f"Firm {i}") for i in range(12)]))
        self.assertEqual(len(result["added"]), 8)

    def test_formula_cells_are_neutralised(self):
        self.assertEqual(core.csv_safe("=1+1"), "'=1+1")


class Links(Case):
    def test_no_network_is_not_reported_as_broken(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")):
            self.assertEqual(accounts.check_links(["https://example.com/a"])[0]["state"], "not checked, open by hand")


class Drafts(Case):
    def setUp(self):
        super().setUp()
        self.cfg = core.load_config(LIFE)
        self.saved = accounts.save_brief(self.cfg, copy.deepcopy(BRIEF))
        self.brief = accounts.load_brief(self.cfg, "Acme Bio")

    def test_brief_drops_unsourced_facts(self):
        self.assertEqual(self.brief["ai_maturity"], [])
        self.assertEqual([f["function"] for f in self.brief["buying_functions"]], ["R&D"])

    def test_good_drafts_pass_and_are_labelled(self):
        out = drafting.save_outreach(self.cfg, outreach(), dt.date(2026, 10, 2))
        self.assertEqual(out["label"], "work sample, draft only")
        self.assertIn("WORK SAMPLE", Path(out["outreach"]).read_text(encoding="utf-8"))

    def test_bad_drafts_are_rejected(self):
        bad = {
            "generic phrase": {"body": "I hope this finds you well. Saw the Series B."},
            "limit is": {"body": "Series B " + "word " * 130},
            "must appear in both": {"anchor": "antibody pipeline"},
            "number '500'": {"body": "Congrats on the Series B. We saved 500 hours."},
            "not in the brief": {"fact_id": "zz"},
            "needs a subject": {"subject": ""},
        }
        for expected, change in bad.items():
            errors = drafting.outreach_errors(self.cfg, self.brief, outreach(**change))
            self.assertTrue(any(expected in e for e in errors), f"{expected}: {errors}")

    def test_use_cases_need_catalogue_product_and_real_facts(self):
        case = {"title": "A", "function": "R&D", "capability": "coding", "product": "claude_code", "persona": "CIO",
                "example": "could", "reason": "r", "fact_ids": ["b1"], "evidence_strength": 2, "pain_relevance": 2}
        good = {"company": "Acme Bio", "use_cases": [case, {**case, "title": "B", "pain_relevance": 3}, {**case, "title": "C"}]}
        drafting.save_use_cases(self.cfg, good)
        self.assertEqual(good["use_cases"][0]["title"], "B")
        with self.assertRaises(core.SpError):
            drafting.save_use_cases(self.cfg, {"company": "Acme Bio", "use_cases": [{**case, "fact_ids": ["a1"]}] * 3})

    def test_call_plan_questions_map_to_methodology(self):
        ids = [e["id"] for e in self.cfg["methodology"]["elements"]]
        plan = {"company": "Acme Bio", "persona": "CIO", "goal": "g", "demo_idea": "d",
                "questions": [{"element": i, "question": "q?"} for i in ids],
                "objections": [{"objection": "o", "response": "r"}] * 2}
        self.assertEqual(drafting.save_call_plan(self.cfg, plan)["not_covered"], [])
        plan["questions"][0]["element"] = "vibes"
        with self.assertRaises(core.SpError):
            drafting.save_call_plan(self.cfg, plan)


NOTES = "Buyer said: \"Reviews take three weeks.\" Buyer said: \"I sign the budget.\" Next step 2026-10-20."


def extraction(**crm):
    return {"company": "Acme Bio", "call_date": "2026-10-02", "disqualifiers": [], "crm": crm,
            "elements": [{"id": "identify_pain", "status": "confirmed", "evidence": ["Reviews take three weeks."]},
                         {"id": "economic_buyer", "status": "confirmed", "evidence": ["I sign the budget."]}],
            "handoff": {"why_account": "a", "why_now": "b", "next_step": "c"}}


class PostCall(Case):
    def setUp(self):
        super().setUp()
        self.cfg = core.load_config(LIFE)

    def record(self, cfg_payload, notes=NOTES):
        out = qualify.run(self.cfg, cfg_payload, notes)
        return out, core.read_json(self.home / "data" / LIFE / "crm" / "acme-bio.json")

    def test_bad_values_are_rejected_and_gaps_flagged(self):
        out, crm = self.record(extraction(
            stage={"value": "Hot lead", "evidence": "Next step"},
            next_step_date={"value": "2026-11-31", "evidence": "Next step 2026-10-20."},
            amount={"value": 50000, "evidence": "about fifty thousand"},
            owner={"value": "x", "evidence": "Next step"}))
        self.assertEqual({r["field"] for r in out["rejected"]}, {"stage", "next_step_date", "amount", "owner"})
        self.assertEqual({crm["record"][k] for k in ("stage", "next_step_date", "amount")}, {None})
        self.assertEqual(set(out["missing_required"]),
                         {"lead_source", "contact_role", "stage", "next_step", "next_step_date"})

    def test_invented_quote_does_not_count(self):
        payload = extraction()
        payload["elements"][1]["evidence"] = ["The CFO approved it."]
        out, _ = self.record(payload)
        self.assertEqual(out["score"], 16.7)
        self.assertEqual(len(out["flags"]), 2)

    def test_rescoring_shows_the_change_and_is_deterministic(self):
        first, _ = self.record(extraction())
        again, _ = self.record(extraction())
        self.assertEqual((first["score"], again["score"], again["score_change"]), (33.3, 33.3, None))
        later = extraction()
        later["elements"] = [{"id": "champion", "status": "confirmed", "evidence": ["I will push this."]}]
        out, _ = self.record(later, "Buyer said: \"I will push this.\"")
        self.assertEqual((out["score"], out["score_change"]), (50.0, 16.7))

    def test_handoff_cannot_state_new_numbers(self):
        payload = extraction()
        payload["handoff"]["why_now"] = "They have 900 staff."
        with self.assertRaises(core.SpError):
            qualify.run(self.cfg, payload, NOTES)

    def test_eval_cases_agree_with_the_scoring_rules(self):
        for path in (ROOT / "tests" / "evals").glob("*.json"):
            expected = core.read_json(path)["expected"]
            elements = [{"id": k, "name": k, "status": v} for k, v in expected["statuses"].items()]
            _, verdict, _ = qualify.score(self.cfg, elements, expected["disqualifiers"])
            self.assertEqual(verdict, expected["verdict"], path.name)


class Tracker(Case):
    def test_twenty_messages_give_the_hand_checked_rates(self):
        cfg = core.load_config("postable-lovable")

        def log(app, event, date, **more):
            return tracker.log_event(cfg, {"date": date, "account": app, "persona": "solo builder", "event": event, **more})

        for i in range(1, 17):  # 16 first messages: 8 of variant a, 8 of variant b
            log(f"App {i}", "sent", "2026-10-01", channel="social_dm", step=1, variant="a" if i <= 8 else "b")
        for i in range(1, 5):  # 4 follow-ups: 20 messages in all
            log(f"App {i + 8}", "sent", "2026-10-04", channel="social_dm", step=2, variant="c")
        for app in ("App 1", "App 2"):
            log(app, "reply", "2026-10-02")
        log("App 9", "positive_reply", "2026-10-05")
        log("App 9", "meeting_booked", "2026-10-06")
        log("App 16", "no", "2026-10-06")
        out = tracker.report(cfg, dt.date(2026, 10, 7))["to_date"]
        self.assertEqual((out["messages_sent"], out["contacts"], out["replied"], out["positive"], out["meetings"]),
                         (20, 16, 4, 1, 1))
        self.assertEqual((out["reply_rate"], out["positive_reply_rate"], out["meeting_rate"]), (25.0, 6.2, 6.2))
        self.assertEqual(out["by_variant"]["a"]["replies_credited"], 2)
        self.assertEqual(out["by_variant"]["c"], {"contacts": 4, "replies_credited": 1, "reply_rate": 25.0})

    def test_draft_only_cannot_log_and_outcomes_need_a_send(self):
        event = {"date": "2026-10-01", "account": "X", "persona": "CIO", "event": "reply"}
        with self.assertRaises(core.SpError):
            tracker.log_event(core.load_config(LIFE), dict(event))
        with self.assertRaises(core.SpError):
            tracker.log_event(core.load_config("postable-lovable"), dict(event))


if __name__ == "__main__":
    unittest.main()
