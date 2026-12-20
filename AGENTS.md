# Lightyear Frontier Archipelago - agent router

Read `docs/agents/workflow.md` first. Use the project-level Matt Pocock skills in `skills/` and the repo configuration in `docs/agents/`.

## Agent skills

### Issue tracker

Work is tracked in GitHub Issues for `RealEphemeralEuphoria/lightyear-frontier-archipelago`. See `docs/agents/issue-tracker.md`.

### Triage labels

Triage roles use the canonical labels. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context docs use `GLOSSARY.md` and `docs/adr/` when they exist. See `docs/agents/domain.md`.

### Working method

Follow the Pocock loop and session start rules in `docs/agents/workflow.md`.

## Project notes

- Build the APWorld with `./lightyear build`.
- Run tests with `.venv/bin/python -m unittest discover -s tests -v`.
- Preserve unrelated dirty files in the working tree.
- Do not put secrets or local filesystem paths in issues, commits, or PRs.
