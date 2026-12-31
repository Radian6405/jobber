---
description: Run commit_updates - commit and push workflow/tooling changes to the public jobber repo and personal data snapshots to the private jobber-data repo
---

You are running the **commit_updates** workflow for the jobber project in
`D:\Coding\jobber`. Read `AGENTS.md` and `output-formats.md` (template 5) first.

Goal: commit everything that changed since the last run and push it to GitHub,
across **two separate git repos**:

| Repo | Location | Remote | Contents |
| --- | --- | --- | --- |
| `jobber` (**public**) | repo root `D:\Coding\jobber` | `origin` → `Radian6405/jobber` | workflows, docs, scripts, `data.example/` — `data/` is git-ignored and never committed here |
| `jobber-data` (**private**) | `data/` (its own nested git repo) | `origin` → `Radian6405/jobber-data` | personal `config.json`, `state/*.json`, `career_pages.json`, `career-pages.md`, `sites/*.py` |

Rules:
- **Never** stage/commit `data/` in the public repo (even with `-f`); **never**
  commit secrets or the OAuth credentials JSON (it lives outside the repo anyway).
- Normal `git push` only — never force-push, never rewrite history, never push
  the private data repo anywhere public.
- Data-repo commit messages must be **sanitized/generic** — e.g.
  `chore: data snapshot` (or `chore: data snapshot - shortlist update`). Never
  put emails, sheet IDs, company names or personal details in commit messages.
- `__pycache__/`, `*.tmp`, `data/state/scratch/` are git-ignored — never commit them.

## Steps

1. **Check both repos**:
   - Public: `git status --short`; `git diff --stat`; `git diff --cached --stat`.
   - Data: `git -C data status --short`; `git -C data diff --stat`.
   - If both are clean and nothing is staged → output template 5 in its
     "nothing to commit" form (with the latest commit line of each repo from
     `git log --oneline -n 1` / `git -C data log --oneline -n 1`) and stop.
2. **Review & safety check**:
   - Inspect what changed (`git diff <files>` / `git -C data diff <files>` or read
     new files) so public commit messages describe the real change.
   - Never commit credentials/tokens/cookies/personal mail bodies. If a file looks
     like a secret or throwaway scratch, leave it out and list it under
     **Skipped / ignored**.
   - Expected public paths (only what actually changed):
     - **workflows & docs**: `.opencode/playbooks/*`, `.opencode/commands/*`, `AGENTS.md`, `README.md`,
       `output-formats.md`, `job-requirements.md`, `statuses.md`, `.gitignore`,
       `data.example/*`
     - **career-page tooling**: `scripts/career_fetch.py`
     - **tooling**: `scripts/jobber.py`, `scripts/sheet_admin.py`
   - Expected private data paths (`data/`): `.gitignore`, `config.json`,
     `career_pages.json`, `career-pages.md`, `sites/*.py`,
     `state/jobs.json`, `state/pending_shortlist.json`, `state/email_cursor.json`,
     `state/last_decision.json`. Anything else under `data/` — inspect and skip if
     it is scratch/secret.
3. **Commit public repo in logical groups** (one commit per non-empty group, in
   this order; skip empty groups):
   - workflows & docs → e.g. `docs: update workflows, requirements and output formats`
     (or `feat: add <workflow> workflow` when a new workflow was added)
   - career-page tooling → e.g. `feat: update career-page fetch engine`
   - tooling → e.g. `feat: update jobber/sheet tooling` (describe the real change)
   - Stage ONLY that group's files with `git add <explicit files...>` (never
     `git add -A` in the public repo), `git commit -m "<message>"`.
   - Commit messages: short imperative subject, conventional prefix (`feat:`,
     `docs:`, `chore:`, `fix:`).
4. **Commit private data repo** (if `git -C data status --short` is non-empty):
   - `git -C data add -A`, then check `git -C data diff --cached --name-only`:
     must contain only expected `data/` files (no `state/scratch/`, no credentials).
     If something suspicious is staged, unstage it and note it under
     **Skipped / ignored**.
   - `git -C data commit -m "chore: data snapshot"` (one commit per run; optionally
     add a generic suffix like `- shortlist update` or `- new career page`).
5. **Push**:
   - If public commits were made: `git push` (normal push; branch `main`).
   - If a data commit was made: `git -C data push` (normal push; branch `main`).
   - If a push fails: report the commit hash + error; the commit stays local and
     will be pushed on the next run. Do not retry more than once or force-push.
6. **Verify**: `git status --short` and `git -C data status --short` should be
   clean (or only intentionally skipped files); collect short hashes from both logs.
7. **Report** using template **5** in `output-formats.md` exactly.
