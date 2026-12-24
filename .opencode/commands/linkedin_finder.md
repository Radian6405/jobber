---
description: Run linkedin_finder - search LinkedIn, filter against job-requirements.md, shortlist, then record your picks in the sheet
---

You are running the **linkedin_finder** workflow for the jobber project in
`D:\Coding\jobber`. Follow every step below in order. Read `AGENTS.md`,
`job-requirements.md`, `statuses.md`, and `output-formats.md` first and obey them.

Constants: read `data/config.json` — `google_email` (as `user_google_email`),
`spreadsheet_id`, `sheet_tab` (default `Sheet1`), and `legacy_first_row`..`legacy_last_row`.

## Timeout / failure discipline (read first — never hang)

- LinkedIn browser calls are slow (~10 s per search page, ~2–8 s per job detail).
  **Never request more than 2 search pages in one tool call** (`max_pages: 2`) and
  never chain many calls in one `execute` block (one short step per block).
- A tool call that hasn't returned in ~90 s, or comes back aborted/interrupted,
  counts as a timeout. On timeout/error: retry that step **once** with a smaller
  scope (e.g. `max_pages: 1`, fewer parallel calls). If it fails again, skip that
  keyword/page/job, record a note, and continue. Never loop-retry.
- If several calls time out in a row, call `tools.linkedin.close_session()` once,
  then retry the failed call once; if it still fails, stop the run gracefully and
  report what you have (with a `**Notes:**` line).
- Job details: at most 5 parallel `get_job_details` calls per `execute`; if a
  batch fails, retry those ids once in smaller batches, then skip whatever still
  fails (note it).
- Web searches for salary: at most 5 parallel `websearch` calls per message, 1–2
  searches per job. A failed search is retried once, then the salary counts as
  not verified.
- Budgets from `job-requirements.md`: `Max new jobs to evaluate per run` (default
  60) and `Max retries per failed/timed-out tool call` (default 1). Hitting the
  evaluation budget is normal — say so in `**Notes:**`.
- There is no unbounded loop anywhere in this workflow.

## A. Setup

1. Run `python scripts/jobber.py init`.
2. **Sync legacy sheet rows** (also the source for dedupe):
   - Call `tools["google-workspace"].read_sheet_values` with range `Sheet1!A1:E300`,
     `include_hyperlinks: true`.
   - Parse the row lines (`rowNumber<TAB>Company<TAB>Role<TAB>Result<TAB>Link<TAB>Applied on`;
     stop at the `Hyperlinks in range ...` section) and the hyperlink lines
     (`- Sheet1!D<row>: <url>`). For **legacy rows only (sheet rows
     `legacy_first_row`..`legacy_last_row` from `data/config.json`)** with a
     non-empty Company: `url` = hyperlink URL for `D<row>` if present, else the link
     cell text if it starts with `http`, else `""`. Strip whitespace from every
     value. (Rows ≥ 42 are tracked jobs under their own keys — do not put them in
     `legacy.json` or they would be duplicated as `legacy:r<row>`.)
   - Write `data/state/scratch/legacy.json` as a list of
     `{"sheet_row": <int>, "company": "...", "role": "...", "result": "...", "url": "..."}`
     and run `python scripts/jobber.py import-legacy --file data/state/scratch/legacy.json`.
3. Check for an unresolved pending shortlist: `python scripts/jobber.py pending`.
   - If the user's message is a **decision reply** (see section E), go straight to E.
   - If a pending shortlist exists and the user asked for a new run anyway, say so
     and ask whether to decide the pending one first or discard it; only replace it
     after the user confirms.
4. Start a run: `python scripts/jobber.py new-run --source linkedin_finder` → capture
   `run_id`.

## B. Search LinkedIn

5. **Search in rounds of pages** so every keyword's newest jobs are covered first
   and no single tool call is long. Read from `job-requirements.md`:
   `Max pages per keyword` (P, default 10), pages per call = **2** (fixed),
   `Max new jobs to evaluate per run` (M, default 60), posting recency, keywords.
   - LinkedIn's redesigned search drops `location`/`job_type`/`experience_level`
     (`section_errors` says `filters_dropped`): so send only `keywords` as
     `"<keyword> in India"` (no location/job_type/experience_level args), plus
     `date_posted`, `sort_by: "date"`, `start`, and `max_pages: 2`.
     (`easy_apply` stays false/unset; filter full-time and experience from details.)
   - For round `r = 0, 1, ...` while `2*r < P`:
     - `start = r * 50`. For each keyword (at most 2–3 calls per `execute` block,
       one keyword per call), call `tools.linkedin.search_jobs` with
       `keywords: "<kw> in India"`, `date_posted`, `sort_by: "date"`,
       `max_pages: min(2, P - 2*r)`, `start: start`.
     - Add returned `job_ids` to a deduplicated ordered list. Stop paging a
       keyword when it returns fewer than 25 ids per page or `pagination` says
       there is nothing more; on the 2nd failure for a keyword, skip that keyword
       and remember a note.
     - After each round run `python scripts/jobber.py new-ids "<csv>"` and count
       `new`. When `len(new) >= M`, stop searching and note
       `evaluation budget (<M>) reached` for the report.
     - If a call times out, follow the discipline above (one retry with
       `max_pages: 1`), never keep retrying.
   - This is the only search step; do not call `search_jobs` with `max_pages > 2`
     or `dismiss_ids`.

6. Final untracked set: `python scripts/jobber.py new-ids "<csv>"` → `new` array
   (cap it to the first M ids, in collected order). If it is empty, record
   nothing; still process `dismiss-queue` (step 20) for leftovers, then output
   the "No jobs at all" variant of template 1 with a `**Notes:**` line if
   anything was skipped.

## C. Evaluate each new job

7. Fetch details for the new ids with `tools.linkedin.get_job_details({job_id})`.
   Use at most 5 parallel calls per `execute` block (one batch of 5 per block),
   extract only the fields you need, and keep raw output out of your context:
   `company`, `title`, `location`, `workplace_type` (on-site/hybrid/remote),
   `employment_type`, `posted_date`, `salary` (if shown), `experience_text` (short
   quote of the years-of-experience requirement), `description_excerpt` (≤ 300 chars
   of the most relevant part), and the external apply URL if the details expose one.
   If a detail call fails, note it and move on (do not record a guess).
8. Apply the hard filters from `job-requirements.md` in this order and decide
   pass/fail with a short `reason` for every job:
   a. Title/seniority (reject senior/lead/principal/staff/manager/architect,
      internships, contract/part-time titles, non-software roles like QA/DevOps/support)
   b. Employment type must be full-time (LinkedIn field + description; reject
      internships/contract/temporary roles even if tagged full-time)
   c. Location must be in India (city/state in India, or remote/hybrid with India
      eligibility). Reject remote-US/EMEA/global-only and unclear non-India roles.
   d. **Experience rule** — find the minimum required years in the description
      (e.g. "0-1 years", "1-2 years", "2+ years", "freshers", "up to 2 years",
      "minimum 2 years", "2 years preferred"). Minimum ≤ 1 → eligible; minimum ≥ 2
      → reject (`reason` starts with `experience: ` and quotes the wording). If 2+
      is only preferred/a plus, accept and put the concern in `concerns`.
   e. Other hard exclusions from the requirements file.
   When in doubt about a required qualification, read the description text you
   fetched carefully; do not invent requirements that aren't written.
   **Employer-posting check (mandatory when years are missing):** if the description
   does not clearly state the years required (e.g. "not stated"), fetch the
   employer's apply link (`webfetch` on `apply_url`, or `websearch` the exact role
   on the company careers site) and read its experience section *before* passing
   the job. If the employer posting requires 2+ years → reject with
   `reason: "experience: employer posting requires N+ years"`. (This step caught
   DoorDash 3+ yrs, Southwest 2+ yrs and Apple 3+ yrs that the LinkedIn text hid.)
9. **Salary check (hard filter — see the Salary rule in `job-requirements.md`)**:
   Run this only for jobs that passed all of step 8. Aim to finish it in batches
   of up to 5 parallel `websearch` calls.
   - If the posting/JD states a salary → use it directly as `salary_lpa`
     (convert to LPA; note `salary_source: "job posting"`).
   - Otherwise search popular salary sites for this **company + role + location +
     0–2 yrs band**: AmbitionBox, Glassdoor India, Levels.fyi, 6figr, Naukri,
     LinkedIn Salary, Indeed India. Example query:
     `"<company>" "<role>" salary India AmbitionBox Glassdoor`.
     At most 2 searches per job; one search may cover two roles at the same company.
   - Set `salary_lpa` to the **typical value** of the range found (median /
     most-reported figure, else the range midpoint — never the top of the range;
     number in LPA), `salary_source` to the site + URL used, `salary_notes` to the
     full range / quote / reasoning. If no reliable data exists for an unknown small company or staffing
     agency → `salary_lpa: null`, `salary_source: null`, `salary_notes: "no data"`.
     For a known high-paying company + standard SWE/ML role you may estimate from
     the closest comparable role and say so in `salary_notes`.
   - Minimum is `15` LPA from the requirements file:
     - `salary_lpa > 15` → job stays a shortlist candidate.
     - `salary_lpa <= 15` → `filtered_out`, `reason: "salary: ~<X> LPA (< 15 LPA)"`.
     - `salary_lpa` null/unverified → `filtered_out`,
       `reason: "salary: not verified (>15 LPA)"`.
   - Salary research must respect the timeout discipline (1 retry, then not verified)
     and the `**Notes:**` line if searches failed.
10. For each **shortlisted** job, call `tools.linkedin.get_job_apply_url({job_id})`
    to get the employer's application link (fall back to the LinkedIn job URL if it
    fails or returns nothing useful). Record whether it is Easy Apply or external
    in `concerns` only if useful.
11. Score each shortlisted job 0–100 using the **Fit score guidance** in
    `job-requirements.md` and fill `match_score` and `concerns` (short string or
    null). Filtered-out jobs get `match_score: null`.
12. Write ALL evaluated jobs (both statuses) to `data/state/scratch/record.json`:
    ```json
    [{"linkedin_job_id":"...","company":"...","title":"...","location":"...",
      "workplace_type":"...","employment_type":"...","experience_text":"...",
      "salary":"...","salary_lpa": 18.0, "salary_source": "AmbitionBox (url)",
      "salary_notes": "range 16-22 LPA", "posted_date":"...", "apply_url":"...",
      "description_excerpt":"...", "match_score": 82, "concerns": "...",
      "status": "shortlisted", "reason": null, "run_id": "<run_id>"}]
    ```
    (`reason` is required for `filtered_out`, e.g. `"experience: requires 2+ years"`,
    `"salary: ~12 LPA (< 15 LPA)"`, `"salary: not verified (>15 LPA)"`.)
    Then run `python scripts/jobber.py record --file data/state/scratch/record.json`.
    The command returns each job's `key`.

## D. Present the shortlist

13. Sort shortlisted jobs by `match_score` descending (tie-break: newer `posted_date`).
    Build `data/state/scratch/shortlist.json`:
    `{"run_id": "<run_id>", "items": [{"n": 1, "key": "li:..."}, ...]}`
    and run `python scripts/jobber.py shortlist --file data/state/scratch/shortlist.json`.
14. In chat, output the **shortlist message** using template **1** in
    `output-formats.md` — exactly those headings, table columns and order (includes
    the `Salary` column). Fill it from the sorted shortlist and the filtered-out
    jobs (group filtered-out by reason category). If there were no new jobs at
    all, use the "No jobs at all" variant of template 1.
15. **Stop and wait.** Do not dismiss anything, do not write to the sheet yet.

## E. Decision (user replied to the shortlist)

16. Load `python scripts/jobber.py pending`. If nothing is pending, say so and ask
    what they want to do.
17. Parse the user's reply into shortlist numbers:
    - `all` / "apply to all" → all numbers applied.
    - `applying 1,3; skip 2,4` → applied = [1,3], skipped = [2,4].
    - "apply only 1,3" → applied = [1,3], rest skipped (use `--skip-rest`).
    - "skip 1,3" / "not 1,3" with nothing else named → skipped = [1,3], rest applied.
    - If some numbers are unmentioned and the intent is unclear, ask before deciding.
    - If the user mentions numbers that aren't in the pending shortlist, point that out.
18. Run
    `python scripts/jobber.py decide --applied "1,3" --skipped "2,4"` (add
    `--skip-rest` only when the intent is "only these"; add `--date YYYY-MM-DD`
    only if the user says a different date than today IST).
    The command prints JSON: `applied` (with `key, company, title, link, applied_on`)
    and `skipped`.
19. **Write applied jobs to the sheet**:
    - If the user also mentioned application links they applied to **on their own**
      (found outside jobber), get each role title from the posting (`webfetch` the
      URL title), write `data/state/scratch/manual.json` =
      `[{"company":"...","title":"...","url":"...","applied_on":"YYYY-MM-DD"}]`,
      run `python scripts/jobber.py add-manual --file data/state/scratch/manual.json`,
      and treat its `added` rows exactly like `decide`'s `applied` rows (same sheet
      write block, same `mark-sheet`).
    - Freshly read the sheet range `Sheet1!A1:E300` to find the last row with a
      non-empty Company (`last_row`). `first = last_row + 1`. Re-read is required even
      if you read earlier in the session.
    - If `applied` is non-empty, first run
      `python scripts/sheet_admin.py ensure-rows --needed <first + k - 1>` so the
      new rows are inside the sheet's `Table1` (its Result dropdown validates
      column C; rows outside the table lose the dropdown/formatting).
    - Then write one block:
      `modify_sheet_values` range `Sheet1!A<first>:E<first + k - 1>`,
      `value_input_option: "USER_ENTERED"`, values in the same order as `decide`
      output: `[company, title, "Applied", link, applied_on]` per job.
      (`link` = `apply_url` if present else `linkedin_url`.) `Applied` is in the
      table dropdown.
    - Read the written range back to verify each row. Build
      `data/state/scratch/sheet_rows.json` = `[{"key": "...", "sheet_row": 42}, ...]`
      for the verified rows and run `python scripts/jobber.py mark-sheet --file
      data/state/scratch/sheet_rows.json`.
    - If the sheet write fails: report the error and revert those jobs with
      `python scripts/jobber.py set-status <key> shortlisted --note "sheet write failed"`.
20. **Dismiss decided jobs on LinkedIn**:
    - `python scripts/jobber.py dismiss-queue` → all decided jobs not yet dismissed
      (applied, skipped, filtered-out from this and earlier runs).
    - For each item call `tools.linkedin.dismiss_job({job_id})` (small parallel
      batches). This is the only LinkedIn write allowed.
    - Success → collect the key. If the tool says the job is already
      gone/dismissed/not listed, collect the key too with a note. Other errors
      (session, browser, timeout) → leave it queued and mention in the report.
    - Run `python scripts/jobber.py mark-dismissed <keys...>` (add `--note` when there
      were "already gone" cases).
21. **Final report**: output the **decision confirmation** using template **2** in
    `output-formats.md` — exactly those sections, table columns and order (applied
    rows written with their sheet row numbers, skipped list, LinkedIn dismiss
    counts + any failure bullets). Nothing else to do — the workflow is complete
    when the user's decision is recorded.
