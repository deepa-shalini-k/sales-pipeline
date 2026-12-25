# How to read call notes (stage 7)

Return JSON matching `schemas/postcall.schema.json`. Code checks every quote against the notes and computes the score.

## Elements
Give every element in the config's methodology exactly one status:

- **confirmed**: the buyer side stated it, directly and specifically. For an economic buyer: the person who signs is identified by role and the buyer says so. For a champion: someone has committed to act or has acted (booked a meeting, shared material, offered to argue the case). Interest or politeness is not enough.
- **assumed**: there is a signal, but it is second-hand, vague, hedged ("I think", "probably", "usually"), or the seller's own inference written in the notes.
- **unknown**: the notes say nothing that bears on it, or say only that nobody knows yet.

**Be strict. `unknown` is the normal state after one call.** `assumed` needs a statement that is about that element itself. Do not infer one element from evidence for another, or from the fact that a meeting or follow-up exists.

| Element | Needs a statement about | Does not count |
| - | - | - |
| Metrics | a quantity to be moved: a time, cost, count or rate, today's or the target | "it is slow", "they wait weeks" with no figure |
| Economic buyer | who holds or signs the budget | a senior person merely being present |
| Decision criteria | what options will be judged on | that alternatives exist |
| Decision process | the steps or approvals that lead to a decision | a next meeting, a follow-up, asking a colleague |
| Paper process | legal, security, procurement or contract steps | |
| Identify pain | a problem the buyer has today | a problem only the seller suspects is confirmed (it is assumed) |
| Champion | someone acting, or promising to act, to win support for this inside their organisation | interest, asking for material or a proposal, running a neutral evaluation, agreeing to check with someone |
| Competition | another option, including building it or doing nothing | |

`evidence` is one or more quotes copied exactly from the notes, character for character. Unknown has none. `next_question` is the question that would close the gap.

## Disqualifiers
Only those listed in the config, only when the buyer states it, each with an exact quote.

## CRM fields
Fill only fields whose `source` is `notes`. A field with nothing to record is left out: never write "none", "not agreed" or "no next step" as a value. Each needs a `value` and an `evidence` quote. If the notes do not support a field, leave it out. Never guess.

- `contact_role`: the role only, never a name.
- Picklists: use an allowed value exactly. `stage`: Qualification for a first conversation about fit; Discovery when pains and process are being explored; Evaluation when they are testing or comparing; Proposal once a proposal is asked for or sent; Closed Lost when disqualified.
- Dates: `YYYY-MM-DD`. Resolve relative dates ("next Tuesday") from the call date. If the notes give an impossible or vague date ("31 November", "sometime in spring"), copy it as written into `value`; code will reject it and flag the field.
- Numbers: plain numbers, only if a figure is stated.

## Handoff
`why_account`, `why_now` and `next_step`, in two or three sentences each, using only what the notes and brief say. Invented people in sample notes stay out of the handoff: use roles.
