# jobber — job search automation

Personal job pipeline: find jobs on LinkedIn **and registered company career
pages**, filter/shortlist against `job-requirements.md`, let the user pick, record
what they applied to, and keep the Google Sheet status updated from Gmail reply
mails.

## Files

**`data/` is the user-specific folder** (personal config, state, career pages,
custom adapters). It is ignored by the public repo (which tracks only generic
code/docs + `data.example/config.json`) and is its **own private git repo**
(`jobber-data`, remote `Radian6405/jobber-data`). Never `git add` anything under
`data/` in the public repo; `/commit_updates` commits & pushes `data/` to its
private repo separately. `job-requirements.md` and `statuses.md` stay outside as
editable specs.

| Path | What |
| --- | --- |
| `job-requirements.md` | **User-editable** search/filter spec. Read it fresh on every `linkedin_finder` / `careers_finder` run. |
| `statuses.md` | **User-editable** `Result` vocabulary + classification/write rules. Read on every workflow. |
| `output-formats.md` | **Mandatory** chat output templates for all workflows. Copy the exact structure every time. |
| `data/config.json` | **Personal config**: `google_email`, `spreadsheet_id`, `sheet_tab`, `legacy_first_row`, `legacy_last_row`, `timezone`, `credentials_path`. Read it — never hardcode these. |
| `data.example/config.json` | Template to create your own `data/config.json` (when sharing the repo without `data/`). |
| `data/career_pages.json` | Registry of career-page sites: platform, config, fetch instructions, notes, counts. Source of truth for `careers_finder`. |
| `data/career-pages.md` | Auto-generated human-readable view of `data/career_pages.json` (never edit by hand). |
| `.opencode/playbooks/linkedin_finder.md` | LinkedIn finder playbook (`/linkedin_finder`). |
| `.opencode/playbooks/email_update.md` | Gmail reply scanner playbook (`/email_update`). |
| `.opencode/playbooks/add_career_page.md` | Career-page onboarding playbook (`/add_career_page <url>`). |
| `.opencode/playbooks/careers_finder.md` | Career-page finder playbook (`/careers_finder [slug]`). |
| `.opencode/playbooks/commit_updates.md` | Commit & push playbook (`/commit_updates`): public `jobber` repo (workflows/docs/tooling) + private `jobber-data` repo (`data/`). |
| `scripts/career_fetch.py` | Career-page registry CLI + fetch engine (greenhouse, lever, ashby, workday, smartrecruiters, json_api, html_links, custom). |
| `data/sites/<slug>.py` | Optional custom fetch adapters for non-standard career pages. |
| `data/state/jobs.json` | Master local state: every job ever seen, status, history, sheet row. **Never edit by hand** — use `jobber.py`. |
| `data/state/pending_shortlist.json` | Latest numbered shortlist awaiting the user's pick. |
| `data/state/email_cursor.json` | Gmail cursor (`last_checked_at`) + processed message ids. |
| `data/state/scratch/` | Throwaway JSON inputs for `jobber.py` commands. |
| `scripts/jobber.py` | State helper CLI (`python scripts/jobber.py <cmd>`). |
| `scripts/sheet_admin.py` | Keeps the sheet's `Table1` Result-column dropdown, table row range and trimmed Result cells in sync with `statuses.md` / appends. |

## Constants (all user-specific values live in `data/config.json`)

Read `data/config.json` at the start of every workflow — never hardcode these:

- `google_email` → `user_google_email` for Google Workspace tools
- `spreadsheet_id` → the tracking spreadsheet
- `sheet_tab` → tab name (e.g. `Sheet1`); columns are always `A=Company`, `B=Role`, `C=Result`, `D=Link`, `E=Applied on`
- `legacy_first_row` .. `legacy_last_row` → pre-existing sheet rows (linked in state as `legacy:r<row>`)
- `timezone` (IST for our data), `credentials_path` (used by `scripts/sheet_admin.py`)
- Dates are `YYYY-MM-DD`, timezone IST (`Asia/Kolkata`)

## Greeting / first message in a new chat

If the user opens a chat with a greeting ("hi", "hello", "hey", …) or asks what
this project can do, reply with exactly this short menu and nothing else (no
tool calls, no workflow starts):

Hi! **jobber** has 5 workflows:

- `/linkedin_finder` — search LinkedIn, filter/shortlist jobs per `job-requirements.md`, then record your picks in the sheet.
- `/careers_finder` — same as linkedin_finder, but searches the company career pages registered in `data/career_pages.json` (`/careers_finder <slug>` for one site).
- `/add_career_page <url>` — inspect a career page, work out how to fetch its jobs, verify it, and add it to the site registry.
- `/email_update` — scan new Gmail application replies, classify them, and update the sheet's Result column.
- `/commit_updates` — commit any new workflows, career pages, tooling or tracked-state changes to git.

## Workflow routing

- User says something like "run linkedin_finder" / `/linkedin_finder` → follow
  `.opencode/playbooks/linkedin_finder.md`.
- User says "run email_update" / `/email_update` → follow
  `.opencode/playbooks/email_update.md`.
- User gives a career-page link to add ("add_career_page <url>" /
  `/add_career_page <url>`) → follow `.opencode/playbooks/add_career_page.md`.
- User says "run careers_finder" / `/careers_finder [slug]` → follow
  `.opencode/playbooks/careers_finder.md`.
- User says "run commit_updates" / `/commit_updates` → follow
  `.opencode/playbooks/commit_updates.md`.
- User replies to a shortlist ("applying 1,3; skip 2,4" / "all") → follow the
  **Decision** section of whichever finder (linkedin_finder or careers_finder)
  produced the pending shortlist (check the pending file's items/run).
- Never start a workflow the user did not ask for.

## Hard rules

1. **No auto-applying, ever.** The user applies manually. Never use LinkedIn
   submit/apply/save/message/connect tools. The only LinkedIn write allowed is
   dismissing decided jobs (`dismiss_job`) as described in the playbooks.
2. **Gmail is read-only**, and only application-related mail may be opened.
   Never send/delete/label/archive mail.
3. **Google Sheet**
   - Append new applied rows after the last table row (never insert, never reorder).
   - Legacy rows (`legacy_first_row`..`legacy_last_row` from `data/config.json`): the **only** cell ever written is `C` (`Result`), and only
     by `email_update` on a matching reply mail. Never backfill `Applied on`, never
     touch old `Company`/`Role`/`Link`.
   - `email_update` writes only column C of existing rows.
   - Values in `Result` come from `statuses.md`. The sheet is a Google Sheets
     **Table** (`Table1`) whose `Result` column is a DROPDOWN: only values in the
     table's list are accepted. Before appending rows, run
     `python scripts/sheet_admin.py ensure-rows --needed <last row to write>` so
     the new rows fall inside the table. Whenever a status is added/renamed in
     `statuses.md`, run `python scripts/sheet_admin.py sync-statuses`.
4. **State** changes go through `python scripts/jobber.py ...`. Do not hand-edit
   JSON state. Scratch input files go under `data/state/scratch/`.
5. If a tool result is ambiguous or a write fails, stop and report; never guess
   or silently retry a destructive action.
6. **Output formats are fixed.** Every workflow message to the user
   (`linkedin_finder`, `careers_finder`, `email_update`, `add_career_page`,
   `commit_updates`) must use the matching template in `output-formats.md` exactly (same headings, same
   table columns, same order, empty sections shown as `_None_`). Do not improvise
   other formats or add extra sections.
   - `add_career_page` never writes to the sheet or `data/state/jobs.json`; it only
     updates `data/career_pages.json`, `data/career-pages.md` (via `career_fetch.py register`)
     and optional `data/sites/<slug>.py`.
7. **Bounded runs — never hang.** Browser/tool calls can be slow or time out.
   Never put more than a few LinkedIn calls in one `execute` block, never request
   more than 2 search pages per call, and never retry a timed-out call more than
   once (with a smaller scope). A term that times out twice is skipped and noted
   in the report's `**Notes:**` line. Respect the run budgets in
   `job-requirements.md` (pages per call, max new jobs to evaluate per run).
   There is no unbounded loop anywhere.

## State model (quick reference)

Pipeline `status`: `filtered_out` → `shortlisted` → `applied` | `skipped_by_user`.
Current application `Result` lives in field `result` (mirrors sheet column C for
applied jobs). History of every change is in `status_history`; processed mails in
`email_updates`. Salary research lives in `salary_lpa` (number, LPA),
`salary_source`, `salary_notes`; jobs at or below the minimum in
`job-requirements.md` (15 LPA) are `filtered_out` with a `salary: ...` reason.

`legacy:r<row>` jobs: `status=applied`, `legacy=true`, `result` = sheet value,
`applied_on=null`, `dismissed=true` (never dismissed on LinkedIn).

Job keys: `li:<linkedin_job_id>` (LinkedIn), `cp:<site_slug>:<source_job_id>`
(career pages; `origin=careers_finder`, `source=career_page`, `site=<slug>`),
`manual:…` (user-found), `legacy:r<row>`. Career-page jobs have no
`linkedin_job_id`, so `dismiss-queue` never includes them.

## Quick tool cheat-sheet

```
python scripts/jobber.py init
python scripts/jobber.py check-dup --company "X" --title "Y" [--linkedin-id ID] [--url URL]
python scripts/jobber.py new-ids "id1,id2,..." [--out file.json]
python scripts/jobber.py new-run --source linkedin_finder   # or --source careers_finder
python scripts/jobber.py filter-new --file data/state/scratch/career_jobs.json --out data/state/scratch/career_untracked.json --print-new
python scripts/jobber.py record --file data/state/scratch/<file>.json --run-id <run_id>
python scripts/jobber.py shortlist --file data/state/scratch/<file>.json
python scripts/jobber.py pending
python scripts/jobber.py decide --applied "1,3" --skipped "2,4" [--skip-rest] [--date YYYY-MM-DD]
python scripts/jobber.py add-manual --file data/state/scratch/<file>.json   # jobs the user applied to on their own
python scripts/jobber.py mark-sheet --file data/state/scratch/sheet_rows.json
python scripts/jobber.py dismiss-queue
python scripts/jobber.py mark-dismissed li:123 ... [--note "..."]
python scripts/jobber.py email-cursor-baseline
python scripts/jobber.py email-cursor
python scripts/jobber.py match-mail --from "..." --subject "..." [--snippet "..."] [--body-file path]
python scripts/jobber.py email-apply --file data/state/scratch/<file>.json [--force]
python scripts/jobber.py email-cursor-set --until <ISO> --processed "id1,id2"
python scripts/jobber.py list [--status S] [--result R] [--run-id ID] [--json]
python scripts/jobber.py set-result <key> <Result> --note "manual change"
python scripts/jobber.py set-status <key> filtered_out --reason "salary: ~12 LPA (< 15 LPA)"
python scripts/jobber.py set-salary <key> --lpa 18 --source "AmbitionBox" --notes "range 16-22 LPA"
python scripts/sheet_admin.py ensure-rows --needed 51   # before appending rows
python scripts/sheet_admin.py sync-statuses             # after editing statuses.md dropdown values
python scripts/sheet_admin.py trim-results
python scripts/career_fetch.py list [--json]                     # registered career pages
python scripts/career_fetch.py register --file data/state/scratch/site.json
python scripts/career_fetch.py fetch --all | --site <slug>       # -> data/state/scratch/career_jobs.json + summary
python scripts/career_fetch.py details --site <slug> --ids "id1,id2"
python scripts/career_fetch.py render-md                        # regenerate data/career-pages.md
```

Google Workspace tools require `user_google_email` and `spreadsheet_id` from
`data/config.json`.
