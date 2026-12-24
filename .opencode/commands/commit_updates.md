---
description: Run commit_updates - commit any new changes to workflows, career pages, tooling or the tracked data workflows depend on
---

You are running the **commit_updates** workflow for the jobber project in
`D:\Coding\jobber`. Read `AGENTS.md` and `output-formats.md` (template 5) first.

Goal: put everything that changed since the last commit — new/changed workflow
playbooks, career-page tooling, docs and scripts — into clean git commits, then
report.

**`data/` is git-ignored, local-only personal data** (config, state, career-page
registry, custom site adapters) — never `git add` or commit anything under it,
even with `-f`. Only `data.example/` is tracked. If the user changed something
under `data/` (state, a new career page registry entry/adapter) that is expected
and simply stays local; mention it briefly under **Skipped / ignored** only when
relevant (it won't show in `git status`).

Never push, never force-push, never rewrite history, never touch credentials.
`__pycache__/` and `*.tmp` are git-ignored throwaway files — never commit them.

## Steps

1. **Check state**:
   - `git status --short` → list of modified / untracked files.
   - `git diff --stat` (unstaged) and `git diff --cached --stat` (already staged).
   - If there is nothing to commit (working tree clean and staging area empty):
     output template 5 in its "nothing to commit" form with the last commit line
     from `git log --oneline -n 1` and stop.
2. **Review and safety check**:
   - Inspect what changed (`git diff <files>` or read new files) so commit messages
     describe the real change. Never commit secrets, credentials, tokens, cookies
     or personal mail bodies. If a staged/untracked file looks like a secret or
     throwaway scratch, do not commit it — note it in **Skipped / ignored**.
   - Expected commit-worthy paths (only commit what actually changed):
     - **workflows & docs**: `.opencode/commands/*`, `AGENTS.md`, `README.md`,
       `output-formats.md`, `job-requirements.md`, `statuses.md`, `.gitignore`,
       `data.example/*`
     - **career-page tooling**: `scripts/career_fetch.py`
     - **tooling**: `scripts/jobber.py`, `scripts/sheet_admin.py`
     - (nothing under `data/` is ever committed)
   - Any other changed/new file: read it, and if it is part of the project's
     workflows/data commit it in the closest matching group; otherwise leave it
     unstaged and list it under **Skipped / ignored**.
3. **Commit in logical groups** (one commit per non-empty group, in this order;
   skip empty groups):
   - workflows & docs → e.g. `docs: update workflows, requirements and output formats`
     (or `feat: add <workflow> workflow` when a new workflow was added)
   - career-page tooling → e.g. `feat: update career-page fetch engine`
   - tooling → e.g. `feat: update jobber/sheet tooling` (describe the real change)
   - Stage ONLY that group's files with `git add <explicit files...>` (never
     `git add -A`), then `git commit -m "<message>"`. Repeat for the next group.
   - Commit messages: short imperative subject, conventional prefix (`feat:`,
     `docs:`, `chore:`, `fix:`).
4. **Verify**: `git status --short` should show only intentionally skipped files
   (ideally empty); `git log --oneline -n <number of commits made>` for the hashes.
5. **Report** using template **5** in `output-formats.md` exactly.
