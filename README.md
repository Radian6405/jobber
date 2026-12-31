# jobber

Personal job-search automation: find jobs on LinkedIn and company career pages,
filter/shortlist them against [`job-requirements.md`](job-requirements.md), let you
pick manually (nothing auto-applies), record what you applied to in a Google Sheet,
and keep the `Result` column updated from Gmail reply mails.

## Workflows

Each workflow is a playbook in `.opencode/playbooks/`, triggered by its `/command` in `.opencode/commands/`:

| Workflow | Trigger | What it does |
| --- | --- | --- |
| `linkedin_finder` | `/linkedin_finder` | Searches LinkedIn, filters by requirements + salary (>15 LPA), shows a numbered shortlist; your picks are added to the sheet. |
| `careers_finder` | `/careers_finder [slug]` | Same as `linkedin_finder`, but reads jobs from the career pages registered in `data/career_pages.json` (same requirements, salary rule and output). |
| `add_career_page` | `/add_career_page <url>` | Probes a career page, figures out how to fetch its jobs, verifies it, and records the site + fetch instructions in `data/career_pages.json` / `data/career-pages.md`. |
| `email_update` | `/email_update` | Scans new Gmail mail for application replies, classifies them (ack, assessment, interview, offer, rejected…), and updates the sheet. |
| `commit_updates` | `/commit_updates` | Commits & pushes workflow/tooling changes to the public repo and a generic-message data snapshot of `data/` to a separate private repo. |

## Typical flow

1. `/linkedin_finder` or `/careers_finder` → numbered shortlist in chat.
2. Reply with picks: `applying 1,3,5; skip 2,4` (or `all`). Applied jobs are appended to the sheet with `Result = Applied` and today's date.
3. Apply manually; run `/email_update` whenever you want reply mails processed.
4. Adding a new company career page: `/add_career_page https://...` → then `/careers_finder`.
5. `/commit_updates` to commit new workflows/career pages/state.

## `data/` — your personal data

1. Copy `data.example/config.json` → `data/config.json` and fill in your values.
2. Edit `job-requirements.md` and `statuses.md` for your search/sheet.
3. Run `python scripts/jobber.py init`; the rest of `data/` is created as you use the workflows.
