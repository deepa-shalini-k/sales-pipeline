# User guide

For salespeople. You do not need to code. You type commands, read what comes back, and decide what to use.

## 1. Install

**Claude Code**

1. Install Python 3.9 or later from python.org. On Windows, tick "Add Python to PATH".
2. Make a folder for your sales work and open it in Claude Code. Your config and records will be kept there.
3. Type `/plugin marketplace add deepa-shalini-k/sales-pipeline`
4. Type `/plugin install sales-pipeline@deepa-shalini-k`

**Claude app** (not yet tested end to end)

1. Download the repository from GitHub as a ZIP file.
2. Open the Plugins page, choose Add, then Upload plugin, and pick the ZIP.
3. Create a Project to hold your config and reference files.

If a command name clashes with another plugin, use the long form, for example `/sales-pipeline:research`.

## 2. Set up

Have these ready:

- What you sell, and a product page or sheet
- Your countries, industry and company size
- The job titles you sell to
- Your qualification method (MEDDPICC, BANT, SPICED or your own)
- The CRM fields you fill in

Type `/configure`. Answer the questions in one go, read the one-screen summary, and approve it. Run `/configure` again to change a single answer.

If you do not work for the company you name, the config is **draft only**: everything is labelled as a work sample.

## 3. A day with the plugin

Replace `mymarket` with your config's name.

| Step | Type | You get | Check |
| - | - | - | - |
| Find | `/find-accounts --config mymarket` | New accounts with a trigger, link, date and score | Open the links. Is the trigger real and recent? |
| Research | `/research Acme --config mymarket` | Brief with sourced facts and open questions | Does each source say what the brief says? |
| Use cases | `/map-use-cases Acme --config mymarket` | 3 to 5 ranked ideas | Would the named role care? |
| Write | `/write-outreach Acme "CIO" --config mymarket` | A sequence of messages | Every claim, and the tone. Fill in the names yourself. |
| Send | You, from your own email or LinkedIn | | |
| Log | `/log-outreach --config mymarket sent step 1 to Acme CIO by email today` | A logged send or reply | Date and step |
| Report | `/pipeline-report --config mymarket` | Reply and meeting rates | Small numbers mean little |
| Prepare | `/prep-call Acme "CIO" --config mymarket` | One-page call plan | Cut questions you already know the answer to |
| After the call | `/post-call Acme notes.txt --config mymarket` | Score, CRM record, AE handoff | See below |

`/run-pipeline --config mymarket` does Find, Research, Use cases and Write for the top three accounts.

**Running it daily.** You can create a scheduled task in Claude that runs `/find-accounts --config mymarket`. A task that runs in the cloud starts without the files on your computer, so give it your `accounts` spreadsheet tab (see section 5) or it will report companies you have already seen.

## 4. Approvals

Nothing leaves your machine unless you send or import it yourself.

- **Drafts:** read every word. Delete anything you cannot stand behind.
- **Scorecard:** compare each quoted line with your notes. Change a status if the quote does not really show it.
- **CRM record:** read "missing" and "rejected" first. Fill gaps only with what you know, then import the CSV into your CRM.
- **Handoff:** check the "confirmed" list before the Account Executive sees it.

## 5. Where your data lives

**Claude Code:** in your folder, under `data/<config name>/`. These are ordinary text and CSV files you can open and correct.

| File or folder | Holds |
| - | - |
| `accounts.csv`, `accounts.json` | Accounts found. To correct one, edit `accounts.json`; the CSV is rebuilt from it. |
| `digests/` | Daily digests |
| `briefs/`, `usecases/`, `outreach/`, `callplans/` | Stage outputs |
| `calls/`, `crm/` | Scorecards, handoffs, CRM records |
| `outreach_log.jsonl` | One line per send or outcome. Delete a wrong line to correct it. |
| `runs.jsonl` | Tokens and time used per stage |

**Claude app:** a new chat cannot see an old chat's files. Keep records in one spreadsheet with `accounts`, `outreach` and `crm` tabs, and your config in a Project.

## 6. Example configs

In the `config` folder:

- `anthropic-emea-lifesciences`: EMEA biotech, pharma, CRO and medtech. Draft only.
- `anthropic-emea-finserv`: a shorter financial services example. Draft only.
- `postable-lovable`: a live config for a product sold to people who build on Lovable.
- `template.yaml`: a blank one to copy.

Try one: `/find-accounts --config anthropic-emea-lifesciences`.

## 7. Limits and troubleshooting

The plugin will not send messages, write to your CRM, record calls, or guess a missing fact.

| Problem | Fix |
| - | - |
| "python is not recognized" | Install Python and restart Claude Code. |
| "No config called ..." | Run `/configure`, or check the spelling. |
| "Config is not valid" | The message names the line or field. Ask `/configure` to fix it. |
| "Drafts rejected" | The message says which check failed. Claude retries; you can also ask for changes. |
| Fewer accounts than expected | Widen the countries or triggers. Triggers without a dated source are dropped on purpose. |
| A field is empty in the CRM record | The notes did not support it. Add it to your notes and run `/post-call` again. |
| "This config is draft-only" when logging | Draft-only work is never sent, so there is nothing to log. |

## 8. Privacy

- Draft-only mode applies to any company you do not work for.
- Records and samples name companies and roles, not people. Call notes may name people: keep them private and follow your employer's rules.
- The plugin records nothing. If you bring in a transcript, the participants must have been informed, using a tool your employer has approved (GDPR).
- Your notes and research are processed by Claude under your plan's terms. Do not paste in material you are not allowed to share with it.
