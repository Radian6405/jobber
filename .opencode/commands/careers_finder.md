---
description: Run careers_finder - fetch jobs from registered career pages, filter against job-requirements.md, shortlist, then record your picks in the sheet
---

You are running the **careers_finder** workflow for the jobber project in
`D:\Coding\jobber`. It is the career-page twin of `linkedin_finder`: same
requirements, same filters/salary rules, same state/sheet flow and the same
output templates — only the job source differs (registered career pages instead
of LinkedIn). Read `AGENTS.md`, `job-requirements.md`, `statuses.md`, and
`output-formats.md` first and obey them.

Constants: read `data/config.json` — `google_email` (as `user_google_email`),
`spreadsheet_id`, `sheet_tab` (default `Sheet1`), and `legacy_first_row`..`legacy_last_row`.

## Timeout / failure discipline (read first — never hang)

- `scripts/career_fetch.py` has its own per-request timeout (25 s) and retries a
  failing site once. If a site fails, it reports `ok: false` with an `error`; do
  not retry the same site more than once more, skip it and mention it in
  `**Notes:**`.
- Never put many long shell calls in one command; run `career_fetch.py` per step.
- Web searches for salary: at most 5 parallel `websearch` calls per message, 1–2
  searches per job. A failed search is retried once, then that job's salary counts
  as not verified.
- Budgets from `job-requirements.md`: `Max new career-page jobs to evaluate per
  run` (default 100; rounds/triage do not count) and `Max retries per failed/timed-out
  tool call` (default 1). There is no unbounded loop anywhere in this workflow.
- If `scripts/career_fetch.py` output shows no sites registered, tell the user to
  run `add_career_page` first and stop.

## A. Setup

1. Run `python scripts/jobber.py init`.
2. **Sync legacy sheet rows**: `read_sheet_values` range `Sheet1!A1:E300`,
   `include_hyperlinks: true`. Build `data/state/scratch/legacy.json` for **legacy rows
   only (sheet rows `legacy_first_row`..`legacy_last_row` from `data/config.json`)**
   with a non-empty Company:
   `{"sheet_row", "company", "role", "result", "url"}` (url = D hyperlink map if
   present, else the link cell if it starts with `http`; stop parsing at the
   `Hyperlinks in range …` section). Run
   `python scripts/jobber.py import-legacy --file data/state/scratch/legacy.json`.
   For non-legacy jobs (sheet_row ≥ 42) compare state `result` to column C; if the
   sheet differs, trust the sheet and sync with
   `python scripts/jobber.py set-result <key> "<sheet value>" --note "synced from sheet"`.
3. Check pending shortlist: `python scripts/jobber.py pending`.
   - If the user's message is a **decision reply** (section D), go straight to D.
   - If a pending shortlist exists and the user asked for a new run anyway, say so
     and ask whether to decide the pending one first or discard it.
4. Start a run: `python scripts/jobber.py new-run --source careers_finder` → capture
   `run_id`.
   - If the user named a site (e.g. `careers_finder quantbox`), remember it and use
     `--site <slug>` in step 5; otherwise use `--all`.

## B. Fetch from career pages

5. Run `python scripts/career_fetch.py fetch --all` (or `--site <slug>`).
   The command prints JSON: `fetched_at`, `out_file` (`data/state/scratch/career_jobs.json`),
   `total_jobs`, and per-site `slug, name, ok, count, error, sample`.
   - Remember each site's `ok/count/error` for the report Notes.
   - If `total_jobs` is 0 or every site failed: skip evaluation; run step 11
     (`dismiss-queue`, if any) and output the "No jobs at all" variant of template 1
     with header `## careers_finder — run <run_id>` and a `**Notes:**` line explaining
     the failures. Stop.
6. **Dedupe against state**:
   `python scripts/jobber.py filter-new --file data/state/scratch/career_jobs.json --out data/state/scratch/career_untracked.json --print-new`
   → JSON: `input, new, tracked, by_site, tracked_reasons, new_file, jobs[]`
   (`jobs` = compact metadata of untracked jobs: site, job_id, company, title,
   location, workplace_type, employment_type, posted_date, has_description).
   - `tracked` counts fetched jobs already known (same `cp:<site>:<job_id>` key, same
     URL, or same company+title) — never re-evaluate or re-record them.
   - If `new` is 0: run `dismiss-queue` (LinkedIn leftovers only), output the
     "No jobs at all" variant of template 1 with header `careers_finder — run <run_id>`
     and Notes with sites fetched + `all <input> fetched jobs already tracked`. Stop.

## C. Evaluate new career-page jobs

7. **Triage from metadata (free — not counted in the budget).**
   From `data/state/scratch/career_untracked.json` (read compact fields with a short
   Python snippet; never dump descriptions here), reject clearly out-of-scope
   postings using the same rules as `job-requirements.md`:
   - title: senior/lead/principal/staff/manager/architect/head, intern/internship/
     apprentice/trainee, contract/part-time, non-software roles (QA/test, DevOps/SRE/
     support, sales/marketing, analyst, designer, etc.)
   - location clearly not India (e.g. US/Europe-only; "Remote - US"; unknown/no
     location text may be kept for a closer look)
   - employment type stated and not full-time (Part-time, Contract, Internship, Temporary)
   - **Do NOT prefilter on recency** — career pages have no recency limit
     (`job-requirements.md` → Career pages).
   Write these rejects as `record` items:
   `{"site": "<slug>", "source_job_id": "<job_id>", "company", "title", "location",
     "workplace_type", "employment_type", "posted_date", "apply_url",
     "status": "filtered_out", "reason": "triage: <short reason>", "run_id": "<run_id>"}`
   into `data/state/scratch/record_triage.json` and run
   `python scripts/jobber.py record --file data/state/scratch/record_triage.json`.
   (Keys become `cp:<site>:<job_id>` so they are never shown again.)
8. **Pick evaluation candidates.** From the remaining untracked jobs, order
   round-robin across sites (registry order), and within each site newest first
   (`posted_date` descending, unknown dates last). Take at most
   `Max new career-page jobs to evaluate per run` (default **100**). Remember the
   leftover count (untracked + not triaged + beyond budget) for `**Notes:**`.
9. **Descriptions**: jobs with `has_description: false` (detail-only platforms like
   Workday / SmartRecruiters) need a detail fetch. Group the chosen candidates by
   site and run
   `python scripts/career_fetch.py details --site <slug> --ids "id1,id2,..."`
   for each such site (this updates `data/state/scratch/career_jobs.json`). If a detail
   fetch fails for a job, record it as `filtered_out` with reason
   `details: fetch failed` (note it) and continue.
10. **Evaluate each candidate** exactly like `linkedin_finder` steps 8–12:
    - Read only what you need for each candidate from
      `data/state/scratch/career_jobs.json`: company, title, location, workplace_type,
      employment_type, posted_date, apply_url, salary_text, and from
      `description_text` the experience/years wording + a short excerpt (use a short
      Python snippet via shell to print the first ~600 chars and sentences matching
      `year|experience|fresher|graduate|qualification|senior|intern|contract` —
      keep context small).
    - Hard filters in order: title/seniority; full-time (description + field);
      location in India (city/state in India or remote/hybrid with India
      eligibility); **experience rule** — minimum required years ≤ 1 eligible,
      minimum ≥ 2 reject (`reason: "experience: requires N+ years"`), 2+ only
      preferred → accept with concern; other exclusions. (On career pages the
      fetched posting IS the employer posting, so no extra employer-page fetch is
      needed when the description is present.)
    - **Salary check** for jobs passing the hard filters: follow the Salary rule in
      `job-requirements.md` (job-stated salary first, else 1–2 `websearch` calls on
      AmbitionBox/Glassdoor India/Levels.fyi/6figr/Naukri/LinkedIn/Indeed for the
      company + role + India + 0–2 yrs band; typical value = `salary_lpa`; unknown
      small company → not verified). Keep if `salary_lpa > 15`; else
      `filtered_out` with `reason: "salary: ~<X> LPA (< 15 LPA)"` or
      `"salary: not verified (>15 LPA)"`.
    - Score 0–100 using the Fit score guidance, fill `concerns`. Filtered-out jobs get
      `match_score: null`.
    - Write ALL evaluated candidates to `data/state/scratch/record_career.json`:
      ```json
      [{"site":"quantbox","source_job_id":"4001041101","company":"Quantbox Research",
        "title":"Software Developer","location":"Bengaluru, India",
        "workplace_type":"On-site","employment_type":"Full-time",
        "experience_text":"0-1 yrs","salary":"...","salary_lpa": 18.0,
        "salary_source":"AmbitionBox (url)","salary_notes":"range 16-22 LPA",
        "posted_date":"2026-12-20","apply_url":"https://...",
        "description_excerpt":"...","match_score": 82,"concerns": null,
        "status":"shortlisted","reason": null,"run_id":"<run_id>"}]
      ```
      and run `python scripts/jobber.py record --file data/state/scratch/record_career.json`.
      Keys become `cp:<site>:<source_job_id>`.

## D. Present the shortlist (same output as linkedin_finder)

11. Sort shortlisted jobs by `match_score` descending (tie-break: newer
    `posted_date` first, unknown last). Build `data/state/scratch/shortlist.json`:
    `{"run_id": "<run_id>", "items": [{"n": 1, "key": "cp:..."}, ...]}` and run
    `python scripts/jobber.py shortlist --file data/state/scratch/shortlist.json`.
12. Output the **shortlist message** using template **1** in `output-formats.md`
    with header `## careers_finder — run <run_id>` — exactly those headings, table
    columns and order (includes `Salary`). Add a `**Notes:**` line with: sites
    fetched/ok/failed (with errors), triage counts, budget reached + leftover count,
    and any failed detail/salary lookups. If there were no new jobs at all, use the
    "No jobs at all" variant.
13. **Stop and wait.** Do not dismiss anything, do not write to the sheet yet.

## E. Decision (user replied to the shortlist)

14. Load `python scripts/jobber.py pending`. If nothing is pending, say so and ask
    what they want to do.
15. Parse the reply into shortlist numbers exactly as in `linkedin_finder` section E
    (all / `applying 1,3; skip 2,4` / "apply only 1,3" → `--skip-rest` / ask if unclear).
    If the user also gives application links they applied to on their own, handle
    them per step 18 (manual rows).
16. Run `python scripts/jobber.py decide --applied "..." --skipped "..."` (add
    `--skip-rest` / `--date` only as before). The command prints `applied`
    (`key, company, title, link, applied_on`) and `skipped`.
17. **Write applied jobs to the sheet** — identical to `linkedin_finder` step 19:
    - manual self-found links (if any): `webfetch` title → `data/state/scratch/manual.json`
      → `python scripts/jobber.py add-manual --file data/state/scratch/manual.json`;
    - fresh sheet read `Sheet1!A1:E300` to find `first = last_row + 1`;
    - `python scripts/sheet_admin.py ensure-rows --needed <first + k - 1>`;
    - `modify_sheet_values` range `Sheet1!A<first>:E<first + k - 1>`,
      `value_input_option: "USER_ENTERED"`, rows `[company, title, "Applied", link,
      applied_on]` (`link` = `apply_url` if present else `linkedin_url`);
    - read back to verify, write `data/state/scratch/sheet_rows.json` and run
      `python scripts/jobber.py mark-sheet --file data/state/scratch/sheet_rows.json`;
    - on sheet write failure: report and revert those jobs with
      `set-status <key> shortlisted --note "sheet write failed"`.
18. **Dismiss queue**: `python scripts/jobber.py dismiss-queue` → only LinkedIn jobs
    are ever in the queue (career-page jobs have no LinkedIn id). Drain any queued
    leftovers with `tools.linkedin.dismiss_job` as in `linkedin_finder` step 20 and run
    `python scripts/jobber.py mark-dismissed <keys...>`; if the queue is empty just
    report 0 dismissed.
19. **Final report**: output template **2** in `output-formats.md` with header
    `## careers_finder — decision recorded` — same sections/columns/order (applied
    rows with sheet rows, skipped list, LinkedIn dismiss counts + failure bullets or
    summary). Nothing else — the workflow is complete.
