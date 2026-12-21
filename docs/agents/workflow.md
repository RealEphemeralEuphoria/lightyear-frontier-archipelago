# Working method

Work follows Matt Pocock's loop: `/grill-with-docs` -> `/to-spec` -> `/to-tickets` -> `/implement` -> `/code-review` -> `/retro`. Run `/ask-matt` when unsure which skill fits. Tickets are GitHub issues for this repo. See `docs/agents/issue-tracker.md`.

When the work is tied to tickets, start by reading the open tickets and their blockers, then work one ticket at a time. For release, review, or repository maintenance work not assigned to a ticket, skip the ticket loop unless the user asks to create or follow tickets.

**Start of every session:** find the phase before doing anything. Read the open tickets and their blockers on the tracker, `git log`, `git status`, and `GLOSSARY.md` if it exists. Run the test command to confirm a green baseline:

```sh
.venv/bin/python -m unittest discover -s tests -v
```

Say which phase we are in, then continue from the next unfinished ticket, one ticket at a time.

**New idea mid-flight:** file it as a `needs-triage` issue and return to the current ticket. If it cannot wait, say so and ask before switching: `/prototype` for a design question, `/wayfinder` if it is too big for one session, `/handoff` to fork it.

The project-level Matt Pocock skills live in `skills/`. Their pinned upstream version is in `skills/POCOCK-SKILLS-VERSION.txt`.
