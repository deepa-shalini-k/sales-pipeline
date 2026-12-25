# Sales pipeline: a Claude Code plugin

A config-driven Claude Code plugin for any sales team: it finds well-timed accounts, researches them, drafts grounded outreach, and turns call notes into a qualification score, a clean CRM record and an AE handoff. Shown here configured for Anthropic's EMEA pipeline.

**Using it? Start with the [user guide](docs/USER_GUIDE.md).**

> The Anthropic configurations are a public work sample. They were prepared independently, not by or on behalf of Anthropic. They produce drafts only and contact nobody.

## The problem

A business development rep's week goes into finding who to talk to, reading about them, writing something worth opening, and keeping the CRM honest afterwards. A general chat assistant helps with each step, but it starts from zero every time, and it can state things nobody checked.

## What it does

| Command | You get |
| - | - |
| `/configure` | A config for your market, from one questionnaire |
| `/find-accounts` | A digest of new accounts, each with a dated, linked trigger and a fit score |
| `/research` | A brief where every claim has a source |
| `/map-use-cases` | 3 to 5 use cases for that account, ranked |
| `/write-outreach` | A multi-touch sequence, checked for a real fact and no filler |
| `/prep-call` | A one-page call plan, questions mapped to your methodology |
| `/post-call` | Scorecard with quoted evidence, CRM record, AE handoff |
| `/log-outreach`, `/pipeline-report` | Reply, positive reply and meeting rates |
| `/run-pipeline` | The first four stages for today's top accounts |

Battlecards are planned, not built.

## How it works

**The model reads and drafts, people decide, code calculates.** Each stage returns structured data, and plain Python checks it before anything is saved:

- A fact without a URL and retrieval date is dropped.
- Fit scores, qualification scores and pipeline rates are computed by code, so the same input always gives the same number.
- A MEDDPICC element counts only if its quoted evidence is word for word in the notes.
- A CRM value without support in the notes is left empty and flagged. Impossible dates and unknown picklist values are rejected.
- Drafts must quote a fact from the research and pass a banned-phrase, length and number check.
- Nothing is ever sent, and nothing is written to a CRM.

Why code and not the model: a score you cannot reproduce is a score nobody on the team will trust, and a plausible guess in a CRM field is worse than a blank one.

The market lives in one config file: seller, products, countries, triggers, personas, methodology, outreach rules and CRM fields. The [life sciences](config/anthropic-emea-lifesciences.yaml), [financial services](config/anthropic-emea-finserv.yaml) and [Postable](config/postable-lovable.yaml) configs run on the same code.

## Sample outputs

[Fictional post-call sample](samples/post-call-fictional/): [notes](samples/post-call-fictional/notes.md), [scorecard](samples/post-call-fictional/scorecard.md), [CRM record](samples/post-call-fictional/crm-record.json), [handoff](samples/post-call-fictional/handoff.md).

Samples about real companies are added only after each fact has been checked by hand against its source.

## Results so far

| Measure | Result |
| - | - |
| Signal finder | One test run (25 December 2026): 8 sourced accounts; a second run added no duplicates |
| Rule-following on qualification (16 fictional call notes) | 15/16 match on every status and the verdict |
| CRM eval (same notes) | 16/16: gaps flagged, bad values rejected, nothing invented |
| Model cost per call-notes record | About $0.03 (16 records, $0.45, API prices as reported by Claude Code) |

How to read the eval: the first run scored 7/16 on qualification and 14/16 on CRM, mostly because the model marked things "assumed" on thin evidence. The extraction rules were then tightened and one wrong expected answer was corrected. The rules were tuned on these same notes, so 15/16 is not a score on unseen data.

The expected answers were drafted with Claude against [these rules](docs/EXTRACTION.md) and have not been reviewed by a sales practitioner. The result shows the model follows the written rules, not that it qualifies the way an experienced rep would. Check the rules against how your team qualifies before relying on a score.

## What's missing and what's next

Known limits:

- Not yet used by a working sales team. No outreach has been sent, so there are no reply rates, and cost per researched account has not been measured.
- Fit scores bunch together when an account has one trigger and no published headcount.
- Code can check that a quote is in the notes, not that the model read it correctly. Review the scorecard.
- Code cannot tell that a job title or sentence names a person. It catches emails, phone numbers and profile links only.
- Some news sites refuse automated fetches; those sources need opening by hand.
- Installing and running in the Claude app has not been tested yet.

Upcoming:

- **Battlecards**, every claim sourced and dated; later a Lovable front end on the Claude API.
- **Paid data sources** for company, funding and contact data, with your own API key.
- **Direct CRM integration**, one approved record at a time.
- **Approved call and email capture**, with participants informed and a person approving before anything is written.

## Install

Needs Claude Code and Python 3.9 or later. No other packages, no API keys.

```
/plugin marketplace add deepa-shalini-k/sales-pipeline
/plugin install sales-pipeline@deepa-shalini-k
```

Then `/configure`. To write a config by hand, copy [config/template.yaml](config/template.yaml) to `config/<name>.yaml` in your own folder. The one optional environment variable is `SALES_PIPELINE_HOME`.

Tests: `python -m unittest discover tests`. Model eval: `python tests/run_eval.py`.

MIT licence.
