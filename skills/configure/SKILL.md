---
name: configure
description: "Set up or change a sales pipeline config: what you sell, where, to whom, buying signals, qualification, outreach and CRM. Use on first run or when asked to change one setting."
argument-hint: "[--config <name>] [setting to change]"
allowed-tools: Read Write Edit Bash WebFetch AskUserQuestion
model: sonnet
---

# Configure

`sp` means `python "${CLAUDE_PLUGIN_ROOT}/scripts/sp.py"`. Run `sp config` to see existing configs.

**Changing one setting:** if a config exists and the user names what to change, ask only that, edit `config/<name>.yaml`, validate, and confirm.

**First setup: one questionnaire, asked once.** Ask everything below in one go. Use the question form if the host has one (several short forms back to back if it limits questions per form); otherwise send one message listing every question and take one reply. Pre-fill nothing and pick nothing for the user. You may offer options to choose from, such as personas for their industry.

1. What you sell: company, products, and an optional product sheet or website to read.
2. Do you work for this company? Yes sets `mode: live`; no sets `mode: draft_only`.
3. Where: regions or countries to target.
4. Who: industries and sub-segments, company size and segment, companies or types to exclude.
5. Which people: personas (suggest some for the industry; the user edits).
6. Buying signals: which of funding_round, grant, new_leader, job_posting, partnership_expansion, regulatory_approval, ai_in_reports, product_launch to watch, and how much each matters (1 to 5). Public web only.
7. Qualification: MEDDPICC, BANT, SPICED or custom.
8. Outreach: channels (email, linkedin, social_dm), tone, touches per sequence and spacing.
9. Output: spreadsheet, CSV, document or markdown; CRM system and the fields to fill.
10. Schedule: daily, weekly or on demand, and accounts per run.

Then:
- If a product sheet or website was given, read it. Take product names and capabilities only from what it says.
- Start from `${CLAUDE_PLUGIN_ROOT}/config/template.yaml`. The shipped examples in that folder show the finished shape, including MEDDPICC elements and fit weights.
- Weights, thresholds, pains, goals and use cases that the user did not give are your proposals: list them in the summary as proposals.
- Keep to the simple YAML subset: spaces, `key: value`, `- item`, `[a, b]`, `{k: v}`, one-line quoted strings.
- Ask again only if a required answer is missing.
- Show a one-screen summary and wait for approval. Then save `config/<name>.yaml` in the user's folder and run `sp config --file config/<name>.yaml`. Fix any errors it reports and re-validate.
- If they chose a daily or weekly schedule, tell them to create a scheduled task that runs `/find-accounts --config <name>`. Do not create it for them.
