# Output formats (mandatory)

Every workflow run must end with its output in **exactly** these formats
(headings, table columns, order). Fill every section; if a section has nothing
in it, keep the heading and show `_None_`. Extra commentary goes only in the
short "Notes" line if truly needed.

Format index — every workflow has a fixed template and must always use it:

| Workflow | Template |
| --- | --- |
| `linkedin_finder` | **1** (shortlist message) and **2** (decision confirmation), header uses `linkedin_finder` |
| `careers_finder` | **1** (shortlist message) and **2** (decision confirmation), header uses `careers_finder` |
| `email_update` | **3** (email update report) |
| `add_career_page` | **4** (site verification report) |
| `commit_updates` | **5** (git commit report) |

Templates 1 & 2 are shared by both finders — identical structure, only the
workflow name in the `##` header differs. Never output a workflow result in any
other format and never skip a section.

---

## 1. `linkedin_finder` / `careers_finder` — shortlist message

Shown after evaluating a run, before the user picks. Always use all four sections.
`<workflow>` is `linkedin_finder` or `careers_finder` (same format for both).

```markdown
## <workflow> — run <run_id>

**Summary:** <E> new jobs evaluated · **<S> shortlisted** · <F> filtered out
**Notes:** <optional — only when the run was partial: skipped keyword/page due to timeout, evaluation budget reached, failed detail fetches>

### Shortlist

| # | Company | Role | Location | Posted | Exp asked | Salary | Score | Apply | Concerns |
|---|---------|------|----------|--------|-----------|--------|-------|-------|----------|
| 1 | Acme Corp | Software Engineer I | Bengaluru, India | 2026-12-22 | 0-1 yrs | ~18 LPA | 86 | [Apply](https://...) | — |

### Filtered out

| Reason | Count | Jobs |
|--------|-------|------|
| experience: requires 2+ years | 3 | Beta Ltd — Senior Software Engineer; ... |
| not India | 1 | Gamma — Software Engineer (Remote - US) |

> Reply with what to apply to and what to skip, e.g. `applying 1,3; skip 2,4` or `all`.
```

Rules:
- `#` is a sequential number starting at 1, ordered by `Score` descending.
- `Posted` is `YYYY-MM-DD` (or the "posted N days ago" text if the date is unknown).
- `Exp asked` is the short requirement phrase from the JD (e.g. `0-1 yrs`, `1-2 yrs`, `fresher`, `not stated`).
- `Salary` is the researched estimate in LPA, e.g. `~18 LPA` (use the JD figure if stated, e.g. `20 LPA (JD)`). Only jobs above the minimum in `job-requirements.md` appear in the shortlist.
- `Apply` is a markdown link using the external apply URL if available, else the LinkedIn job URL.
- `Concerns` is one short phrase, or `—` when clean.
- If nothing was shortlisted, keep the `### Shortlist` heading and put
  `_No new jobs passed the filters._` right under it (still show the shortlist table header? no — the sentence only).
- Filtered-out rows are grouped by reason category (strip the specific numbers into
  the `Jobs` column where helpful, e.g. reason `experience: requires 2+ years`, jobs list them).
  Salary rejections use categories `salary: below 15 LPA` and `salary: not verified`.
- Never list job descriptions, long quotes, or raw tool output here.
- `**Notes:**` line: include it only when something was skipped or a budget was
  hit (e.g. `Notes: evaluation budget (60) reached — pages after round 2 not scanned; keyword "SDE" skipped after 2 timeouts`).
  For `careers_finder` mention sites fetched/skipped, triage counts and budget here
  (e.g. `Notes: 3 sites fetched (2 ok, 1 failed: acme — timeout); 100-job budget reached, 34 left for next run`).
  Omit the line on a complete run.
- No jobs at all (nothing new to evaluate):

```markdown
## <workflow> — run <run_id>

**Summary:** 0 new jobs evaluated · 0 shortlisted · 0 filtered out

No new postings since the last run (all <N> fetched jobs already tracked).
```

---

## 2. `linkedin_finder` / `careers_finder` — decision confirmation

Shown after the user replies with their picks and the sheet (+ LinkedIn dismissals,
when the jobs came from LinkedIn) are updated. `<workflow>` is `linkedin_finder`
or `careers_finder`.

```markdown
## <workflow> — decision recorded

**Applied (<K>):**

| Sheet row | Company | Role | Applied on | Link |
|-----------|---------|------|------------|------|
| 42 | Acme Corp | Software Engineer I | 2026-12-24 | [link](https://...) |

**Skipped (<M>):** Beta Ltd — Senior Software Engineer; Gamma — Data Engineer

**LinkedIn dismiss:** <D> dismissed · <X> failed
```

Rules:
- If `K = 0`: keep the heading, put `_None_` and drop the table.
- If `M = 0`: `**Skipped (0):** _None_`.
- `LinkedIn dismiss` line: counts from this decision (applied + skipped + filtered-out from the run). If failures > 0:
  - 10 or fewer failures → one bullet per failed job:
    `- Failed: <Company> — <Role> (<job_id>): <short error>`.
  - more than 10 failures (e.g. the dismiss tool itself is erroring) → one summary bullet:
    `- Failed: <N> queued jobs — <short common error>` (they stay queued for the next run).
- Do not add other sections.

---

## 3. `email_update` — report

```markdown
## email_update — <YYYY-MM-DD>

**Summary:** scanned <S> new mails · <C> opened · **<U> updated** · <N> no-change · <O> out of scope · <A> unresolved

### Updates

| Mail date | Sender | Company | Role (row) | Classification | Result |
|-----------|--------|---------|------------|----------------|--------|
| 2026-12-24 | no-reply@acme.com | Acme Corp | Software Engineer I (42) | rejected | Applied → Rejected |

### Needs your call

| Mail date | From | Subject | Why unresolved | Candidates |
|-----------|------|---------|----------------|------------|
| 2026-12-24 | hr@rippling.com | Next steps | ambiguous | Rippling — Software Engineer-1 (row 25); Rippling — Software Engineer I - FullStack (row 41) |

_Cursor advanced to <ISO timestamp>. _
```

Rules:
- Header date = today IST (`YYYY-MM-DD`).
- `Sender` = plain email address extracted from the `From` header.
- `Role (row)` = sheet `Role` + `(sheet row number)`; for legacy rows include the row number too.
- `Classification` is one of: `acknowledged`, `action_needed`, `assessment`, `interview`, `offer`, `rejected`, `withdrawn`.
- `Result` = `Old → New` (exact `Result` values).
- If `U = 0`: keep `### Updates` and put `_No status changes._`.
- If `A = 0`: keep `### Needs your call` and put `_None_`.
- Last line (italic): `_Cursor advanced to <last_checked_at>._` or
  `_Cursor NOT advanced (unresolved items above will be rechecked next run)._`
- Nothing new at all:

```markdown
## email_update — <YYYY-MM-DD>

**Summary:** scanned 0 new mails · 0 opened · **0 updated** · 0 no-change · 0 out of scope · 0 unresolved

### Updates
_No status changes._

### Needs your call
_None_

_Cursor advanced to <last_checked_at>._
```

No other sections, no raw mail bodies.

---

## 4. `add_career_page` — site verification report

Shown after the agent has tried to fetch and register a career page.

```markdown
## add_career_page — <Company Name> (`<slug>`)

**Status:** registered | updated | not supported
**Careers URL:** <url>
**Platform / fetch:** `<platform>` — <one-line method: endpoint(s) used>
**Jobs found:** <N>

### Sample postings

| # | Title | Location | Posted | Apply |
|---|-------|----------|--------|-------|
| 1 | Software Engineer | Bengaluru, India | 2026-12-20 | [link](https://...) |

### Fields available
- title: yes · location: yes · apply URL: yes · description: yes · posted date: yes · employment type: no · salary: no

**Limitations:** <quirks / missing fields / why unsupported, or "None">

_Saved to `data/career_pages.json` as `<slug>`; `data/career-pages.md` regenerated._
```

Rules:
- `Status: updated` when the site already existed and was re-verified/replaced.
- When `not supported`: `Platform / fetch` = `n/a — <what was tried>`, `Jobs found: 0`,
  keep `### Sample postings` with `_None_`, put the reason + suggested alternate URL
  in `**Limitations:**`, and end with `_Not saved._`.
- `Posted` is `YYYY-MM-DD` or the site's text (or `—` if unavailable).
- Sample postings: up to 3; Apply is a markdown link.
- `Fields available` is a single line listing which fields the fetch returns.
- No other sections.

---

## 5. `commit_updates` — git commit report

Shown after the agent has committed & pushed pending changes across the public
`jobber` repo and/or the private `jobber-data` repo (or found none).

```markdown
## commit_updates — <YYYY-MM-DD>

**Status:** committed (<N> commit(s): <P> public · <D> data) | nothing to commit

### Commits

| # | Repo | Commit | Message | Files |
|---|------|--------|---------|-------|
| 1 | `jobber` | `<short hash>` | docs: update workflows, requirements and output formats | AGENTS.md, README.md |
| 2 | `jobber-data` | `<short hash>` | chore: data snapshot | state/jobs.json, state/pending_shortlist.json |

### Skipped / ignored

_None_

_Pushed to origin: jobber (main), jobber-data (main)._

_Working trees clean._
```

Rules:
- One row per commit made this run, in commit order. `Repo` is `jobber` (public) or `jobber-data` (private). `Commit` is the short hash. `Files` lists committed file names (comma-separated; trim to first 6 + `…` if long).
- `Status` counts: `P` = public commits, `D` = data commits, `N = P + D`.
- When nothing was committed in either repo: `**Status:** nothing to commit`, `### Commits` = `_None_`, `### Skipped / ignored` = `_None_`, last line `_Working trees clean. Nothing pushed._`
- `### Skipped / ignored` lists files intentionally left uncommitted (secret-looking, scratch, unrelated) with a short reason, or `_None_`.
- Push line: `_Pushed to origin: jobber (main), jobber-data (main)._` listing only repos that were pushed this run; if a push failed add e.g. ` (jobber-data push failed: <short error> — commit kept locally)`; if nothing was pushed write `_Nothing pushed._`
- Last line: `_Working trees clean._` when both `git status --short` and `git -C data status --short` are empty; otherwise `_Uncommitted changes remain: <short reason>._`
- No other sections.
