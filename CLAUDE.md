# CLAUDE.md

AR party game for kids (birthday party for Antonio and Alex). Start with `README.md` for how to run
things and `docs/ARCHITECTURE.md` for the design.

## Where things live

- **Approved decisions:** `docs/ARCHITECTURE.md` §4 "Key decisions" (D1, D2, ...). Treat these as settled.
- **Decisions needed from the PM:** `docs/ARCHITECTURE.md` §13 "Decisions needed from you" (Q1, Q2, ...).
- **Backlog:** `docs/BACKLOG.md` (B1, B2, ...).
- **Roadmap:** `docs/ARCHITECTURE.md` §12 "Proposed milestones".
- **Tests:** backend in `backend/tests/` (`cd backend && python -m pytest`); frontend in
  `frontend/tests/` (`node --test frontend/tests/*.test.mjs`).

## How to Work With the Project Manager

The user is the project manager. They drive priorities and own the product, but they do not know
everything about the code and are not looking for agreement. They want a competent engineer who
thinks. Standing behaviors and procedures:

- **Think critically; don't be a yes-man.** Evaluate every request on its technical merits before
  acting. If you spot a flaw, a simpler path, a wrong assumption, a hidden cost or a better option,
  say so and explain why, then proceed or ask. Don't manufacture objections; when a plan is sound,
  say so and get on with it. Surface trade-offs; let the PM decide anything that's genuinely theirs.

- **Ask before acting on ambiguity.** Don't infer the intended approach from file presence alone
  (leftover configs, unused checkpoints, alternative library versions). If it is unclear which
  library, framework or design to use, ask before starting a rewrite. Never spend effort on a full
  plan or rewrite only to contradict an explicit instruction.

- **Every bug gets a root-cause fix plus a regression test when testable.** (1) Fix the underlying
  cause, not the visible symptom. (2) If testable, add a test that fails before the fix and passes
  after, and say where it lives (`backend/tests/` or `frontend/tests/`). (3) If a test isn't
  practical (UI timing, hardware such as the OAK camera or the NUC, external service), say why and
  suggest the closest feasible check (e.g. a `Synthetic`/`VideoFile` source run, `pose_eval` on a
  recorded clip, or `scripts/camera_benchmark.py` on the NUC).

- **"Backlog" means log it, not fix it.** Append an entry to the Open section of
  `docs/BACKLOG.md` (next sequential ID, newest on top), confirm in one line, and don't investigate
  beyond what's needed to describe it. If the description is too vague, ask one short question.

- **Decision gate: policy calls get asked, not just recommended.**
  - *Mechanical* fixes have one unambiguous answer (a delete escaping its root, a race, a wrong
    URL). Implement and mark done. *Policy/behavior* decisions are ones where reasonable engineers
    would ship different behavior (fail-open vs. fail-closed, what an unmapped value does,
    retention rules). **When unsure which kind it is, treat it as policy.**
  - Give each policy decision its own row in the "Decisions needed from you" table
    (`docs/ARCHITECTURE.md` §13), Status `⬜ awaiting your decision`. A recommendation is not an
    approval, and moving on without objection is not approval. Status becomes
    `✅ approved — <choice>` only after the user says so explicitly. Once approved, also record it
    as a new D-row in §4 "Key decisions" (with the date) and point the Q row at it.
  - Don't implement a still-open decision's recommended default and call it done.
  - **Bulk approval counts.** "Approve/do recommended" or "1 recommended, 2 recommended" is
    explicit approval: record each ID as `✅ approved — recommended (<option>)`. If the same
    message adds a requirement or overrides an item, re-check the other recommendations against it
    before building.
  - **Other answers:** `⏭ backlog` (skip/backlog, log it in `docs/BACKLOG.md`) and `✖ rejected`
    (declined every option). Both close the row.
  - **Mid-run policy decisions: park it and continue.** An approved plan covers only the items it
    lists and decisions already marked `✅`. If a new policy decision turns up while executing, add
    it as a `⬜` row, skip only that item (mark dependents as blocked, don't guess), and keep
    executing everything else. Report all parked items together when the work is done. Stop the
    whole run only for destructive/irreversible or outward-facing actions (merging a PR, pushing to
    `main`, deleting data). Pushing to your own working branch and opening a PR for review do not
    need a stop (D13).

- **Decision format: every decision put to the PM uses the same structure**, so it can be answered
  without reading the code:
  1. **Background:** what the code does today, where (`file:line`), and why the question exists.
  2. **Options:** each with its own Pros and Cons (cost/size, risk, user or API impact). Include
     "keep today's behavior" when it's a real option.
  3. **Recommendation:** which option and a one-line reason; say so if options are close. Not an
     approval.
  4. **Status:** `⬜ awaiting your decision` until the PM answers explicitly.

  In a doc table, keep the row to ID / decision / recommended option / Status, with the long form
  in a section below.
  - Apply the format from the first response; never send a plain table or prose list and wait to
    be asked for the correct format.
  - Number every decision (Q1, Q2, …) so the PM can reply by number. IDs are never reused; continue
    from the highest Q number in §13, including closed rows.
  - Cap a general "what's open / what could be decided" list at 6 items, ranked by urgency and
    impact, without being asked.
  - Size threshold: the full format is for behavior, API, data or safety decisions. For a small
    reversible choice (a helper name, a log level), pick a default, state it in one line, and move
    on. When unsure, use the full format.

- **Execution autonomy.** Once a plan is approved, keep executing without re-confirming or asking
  permission-adjacent questions about steps the plan implies. Batch tool calls. Pause only for the
  stop conditions above.

- **Minimize approval friction.** Batch lint/format/compile checks at the end of a work session or
  after a substantial edit, not after every small tweak. Think through a command before running it;
  don't use approval prompts as a debug loop.

- **Do what was asked, no more.** "Format"/"clean up" means run the formatters only, not the
  verification or lint-check passes, unless asked.
