# Result vocabulary — edit freely

The `Result` column in the tracking sheet uses **exactly** these values.
`Applied` is only for rows we add; legacy rows use `No Reply` or `Rejected`.

| Result | Meaning | Typical mail signals | Stage rank |
| --- | --- | --- | --- |
| `Applied` | Just applied through jobber; no mail processed yet. Initial value for every new row. | (none yet) | 0 |
| `No Reply` | Legacy rows only: applied earlier, still awaiting any response. | (none yet) | 0.5 |
| `Acknowledged` | Application received / thanks for applying / auto-confirmation. No action needed. | "application received", "thanks for applying", "we have received your application", "application submitted" | 1 |
| `Action Needed` | Recruiter asked me to do something (send documents, confirm interest/availability, fill a form) and hasn't scheduled an interview yet. | "please share", "confirm your interest", "complete this form", "availability", "resume update", "we need additional details" | 1.5 |
| `Assessment/OA` | Online assessment, coding test, aptitude test, HackerRank / Codility / HackerEarth / HireVue / Mettl link. | "assessment", "online test", "coding challenge", "OA", "HackerRank", "Codility", "test link", "complete the assessment within N days" | 2 |
| `Interview` | Recruiter screen, technical interview, hiring manager, panel, scheduling a call. | "schedule your interview", "interview invitation", "technical round", "recruiter call", "slots", "hiring manager would like to speak" | 3 |
| `Offer` | Job offer / selection. | "offer letter", "pleased to offer", "selected", "congratulations", "employment offer" | 4 |
| `Rejected` | Not moving forward / position filled / no longer under consideration. Terminal. | "regret to inform", "not moving forward", "decided not to progress", "other candidates", "position has been filled", "no longer under consideration", "application was unsuccessful" | terminal |
| `Withdrawn` | I withdrew or declined. Terminal. | (manual only) | terminal |

## Classification rules

1. Ignore non-application mails: job alerts, newsletters, LinkedIn "jobs for you",
   marketing, recruiter cold outreach about *other* roles, profile views, course
   promotions. Do not let them change anything.
2. A mail changes `Result` only if it is about **my application** to a job we
   track as `applied` (new or legacy).
3. **Monotonic**: a new result may only move a job forward along stage rank
   (`Applied` → `Acknowledged` → `Assessment/OA` → `Interview` → `Offer`).
   `Rejected` and `Withdrawn` always win (from any stage). `Action Needed` can be
   followed by any later stage mail (assessment/interview/rejection); it is
   replaced when that arrives.
4. Never downgrade: a late duplicate acknowledgement must not overwrite
   `Assessment/OA`, `Interview`, `Offer`, or `Rejected`.
5. If one mail mentions several roles at the same company, update only the role
   the mail clearly refers to. If that's ambiguous, do not guess — list it as
   ambiguous and ask me.
6. If a mail is clearly about my application but no tracked row fits (unknown
   company/role), do not add or edit anything — report it to me.
7. `Withdrawn` is manual only (I tell you); never inferred from mail unless the
   mail explicitly says my withdrawal was processed.
8. Write values exactly as in the table (`Assessment/OA` keeps the slash, no
   extra spaces, correct capitalisation).

## Adding a new status

The sheet's `Result` column is a Google Sheets Table dropdown — a value not in
that dropdown is rejected with "Input must be an item on the specified list".
So when adding a row to the table above:

1. Add the row with the value in backticks (e.g. `` `Offer` ``) and a matching
   `STYLES` colour entry / rank if needed.
2. Run `python scripts/sheet_admin.py sync-statuses` — it rebuilds the dropdown
   directly from this file.
3. Tell the coding agent to update `RESULT_RANK` / `TERMINAL_RESULTS` in
   `scripts/jobber.py` to match. Until then the script accepts unknown result
   strings (monotonic guard is skipped for them).

## Sheet write rules

- New rows from `linkedin_finder`: `Company | Role | Applied | <link> | <YYYY-MM-DD>`.
- `email_update` only ever writes **column C (`Result`)** of an existing row.
- Legacy rows (`legacy_first_row`..`legacy_last_row` in `data/config.json`): only
  their `Result` cell may change (via `email_update`); nothing else is ever touched.
- Never clear or rewrite a row that was already written; never insert rows
  between existing ones — append after the last row of the table.
