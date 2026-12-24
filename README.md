# jobber

Personal job-search automation: find jobs on LinkedIn and company career pages,
filter/shortlist them against [`job-requirements.md`](job-requirements.md), let you
pick manually (nothing auto-applies), record what you applied to in a Google Sheet,
and keep the `Result` column updated from Gmail reply mails.

## Workflows

Each workflow is a playbook in `.opencode/commands/` triggered from chat:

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

## `data/` — your personal data (local only, git-ignored)

Everything user-specific lives in **`data/`**, which is **not tracked by the public repo**
(only the empty template `data.example/config.json` is). It can be backed up as its own
**private git repo** nested at `data/` (e.g. `jobber-data`) — `/commit_updates` commits
and pushes both repos, using generic messages for the private one.

- `data/config.json` — your Google email, spreadsheet ID, sheet tab, legacy row range, credentials path.
- `data/state/` — tracked jobs, pending shortlist, Gmail cursor, scratch files.
- `data/career_pages.json` + `data/career-pages.md` — your registered career pages and fetch instructions.
- `data/sites/<slug>.py` — custom fetch adapters for non-standard career pages.

Everything **outside `data/`** is generic code/docs, so the git repo itself can be
shared as-is. To set it up on a new machine (or for someone else):

1. Copy `data.example/config.json` → `data/config.json` and fill in your values.
2. Edit `job-requirements.md` and `statuses.md` for your search/sheet.
3. Run `python scripts/jobber.py init`; the rest of `data/` is created as you use the workflows.

## Key files

- `job-requirements.md` — editable search/filter/salary spec (read on every run).
- `statuses.md` — editable `Result` vocabulary + classification rules.
- `output-formats.md` — mandatory chat output templates for every workflow.
- `scripts/jobber.py` — state CLI (jobs, shortlists, decisions, Gmail cursor).
- `scripts/sheet_admin.py` — keeps the sheet's Result dropdown/table in sync.
- `scripts/career_fetch.py` — career-page registry + fetch engine (adapters in `data/sites/`).
- `AGENTS.md` — full rules, constants (from `data/config.json`) and cheat-sheet for the agent.
