---
description: Run email_update - scan new Gmail application mails since last check, classify them, and update the sheet Result column
---

You are running the **email_update** workflow for the jobber project in
`D:\Coding\jobber`. Follow every step in order. Read `AGENTS.md` and
`statuses.md` first and obey their rules.

Constants: read `data/config.json` — `google_email` (as `user_google_email`),
`spreadsheet_id`, `sheet_tab` (default `Sheet1`), and `legacy_first_row`..`legacy_last_row`.

**Privacy rule:** Gmail is read-only. Use `search_gmail_messages` (headers +
snippets) only to scope candidates. Open a mail body with
`get_gmail_message_content` ONLY when its sender/subject/snippet plausibly relates
to an application I made (a tracked applied company/ATS, or words like
application/interview/assessment/offer). Never read unrelated personal mail
bodies, never send/delete/label anything.

## A. Setup

1. `python scripts/jobber.py init`
2. Read `statuses.md` (vocabulary + classification rules) and `job-requirements.md`
   only if you need context about the user.
3. **Sync legacy rows from the sheet** (gives the `Result` values for old rows):
   - `read_sheet_values` range `Sheet1!A1:E300`, `include_hyperlinks: true`.
   - Build `data/state/scratch/legacy.json` for **legacy rows only (sheet rows
     `legacy_first_row`..`legacy_last_row` from `data/config.json`)** with
     non-empty Company: `{"sheet_row", "company", "role", "result", "url"}` (url = D
     hyperlink map if present, else the link cell if it starts with `http`). Do not
     include rows after `legacy_last_row` — they are tracked under their own keys.
   - `python scripts/jobber.py import-legacy --file data/state/scratch/legacy.json`
   - If any legacy job's state `result` differs from the sheet, the import already
     synced it. For non-legacy jobs with a `sheet_row`, compare state `result` to
     column C: if the sheet differs, trust the sheet and sync via
     `python scripts/jobber.py set-result <key> "<sheet value>" --note "synced from sheet"`.
4. **Cursor**:
   - Run `python scripts/jobber.py email-cursor-baseline` → prints the cursor. On the
     very first run this sets `last_checked_at` to the start of the earliest applied
     date (or now if nothing applied yet).
   - Capture `run_started_at` = now in IST ISO (`+05:30`), e.g.
     `python -c "from datetime import datetime,timezone,timedelta;print(datetime.now(timezone(timedelta(hours=5,minutes=30))).isoformat(timespec='seconds'))"`.
   - Compute the Gmail `after:` epoch = epoch seconds of (`last_checked_at` − 300s)
     with Python.

## B. Scan Gmail

5. Call `search_gmail_messages` with:
   - `query`: `after:<epoch> -in:drafts -in:sent -in:chats`
   - `include_headers: true`, `page_size: 100` (paginate with `page_token` until no
     more results).
   - Collect every message: `message_id`, `thread_id`, date, `From`, `Subject`,
     `Snippet`. Skip ids already present in the cursor's `processed_ids`.
   - Remember every new id (processed or not) for the cursor update at the end.
6. **Scope candidates** (do not open bodies here). A message is an
   application-mail candidate if any of these holds:
   - `python scripts/jobber.py match-mail --from "<from>" --subject "<subject>" --snippet "<snippet>"`
     returns candidates with score ≥ 4; or
   - the sender domain is an ATS / recruiting / job-portal domain
     (greenhouse, lever, myworkdayjobs/workday, ashbyhq, icims, oraclecloud,
     smartrecruiters, successfactors, taleo, brassring, jobvite, workable,
     rippling, eightfold, phenompeople, dover, gem, wellfound, hackerrank,
     codility, hackerearth, hirevue, mettl, etc.); or
   - the sender/subject/snippet clearly talks about an application to a company
     in a tracked applied job.
   Everything else is out of scope: never open its body. Its id still goes into
   `processed` (so it is not scanned again), and it is not reported individually
   (just a count).
7. For each candidate, open the body once with `get_gmail_message_content`
   (`message_id`, `user_google_email`, default text body). Save the body text to
   `data/state/scratch/mail_<message_id>.txt` when you need it for matching, then run
   `match-mail` with `--body-file` plus from/subject/snippet and take the top
   candidates. Use judgment from the body (company, role title, team/req id,
   greeting) to pick the exact job `key`.
   - If the mail is clearly about my application but no tracked `applied` job
     matches (score 0 / wrong company), put it in **unmatched** — do not edit
     anything.
   - If two or more tracked jobs are plausible and the mail doesn't disambiguate
     (e.g. several roles at the same company), put it in **ambiguous** — do not
     guess; include the top candidates in the report.

## C. Classify and update

8. For each matched mail decide `classification` and target `result` using
   `statuses.md`. Ignore marketing/job-alert/recruiter-cold-outreach mails (no
   update; treat like out-of-scope). Apply the monotonic rule against the job's
   **current** state `result`:
   - compute the intended `new_result`; if it would not move the job forward (same
     or lower stage, or current is terminal Rejected/Withdrawn), it is a
     **no-change**: no sheet write, but its id goes into `processed`.
   - `Rejected` and `Withdrawn` always apply (over any non-terminal stage).
   - If the current state says `result: null` for an applied job, treat it as
     `Applied` (rank 0).
9. **Write updates** (only for changed jobs):
   - Prepare `data/state/scratch/email_updates.json`:
     ```json
     [{"key":"li:...","message_id":"...","thread_id":"...","mail_date":"...",
       "from":"...","subject":"...","classification":"rejected|acknowledged|assessment|interview|offer|action_needed|...",
       "result":"Rejected","evidence":"short quote from the mail"}]
     ```
   - For each update, write the new value to the sheet cell `Sheet1!C<sheet_row>`
     with `modify_sheet_values` (`values: [[result]]`, `value_input_option:
     "USER_ENTERED"`). If a job has no `sheet_row`, skip it and report it.
   - Then run `python scripts/jobber.py email-apply --file data/state/scratch/email_updates.json`.
     If the command skips an item (monotonic guard), write the old result back to
     that sheet cell and report it. (Never pass `--force` unless the user explicitly
     asked to override a rule.)
10. If there are ambiguous or unmatched mails, present them to the user (mail
    subject/from/date + why + candidate rows) and ask how to handle them. When the
    user answers, apply the updates exactly as in step 9.

## D. Advance the cursor

11. When every candidate was processed, ignored, or answered:
    `python scripts/jobber.py email-cursor-set --until "<run_started_at>" --processed "<comma-separated ids of ALL new messages from step 5>"`.
12. If unresolved ambiguous/unmatched mails remain because they need the user's
    answer, do NOT advance the time cursor: instead run
    `email-cursor-set --until "<old last_checked_at>" --processed "<ids of messages that were fully handled>"`.
    (The unresolved mails are then revisited on the next run.) Say so in the report.

## E. Report

13. Final chat message: output the **email_update report** using template **3** in
    `output-formats.md` — exactly those headings, table columns, order and cursor
    line. Fill counts from this run; show `_None_` for empty sections. No raw mail
    bodies, no extra sections.
