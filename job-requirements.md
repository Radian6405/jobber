# Job Requirements — edit freely

> Read fresh on every `linkedin_finder` run. Change any value here and the next
> run follows it; no code changes needed. Keep the bullet format so the agent
> can read each setting unambiguously.

_Last edited: 2026-12-24_

## About me

- Experience: **0 years** (fresher)
- Education: **Bachelor's degree only** — reject any posting that requires a **Master's or PhD** degree (`Master's required`, `MS/PhD`, `PhD degree`, `advanced degree required`, etc.). Master's/PhD listed only as *preferred* is not a disqualifier.
- Target start: immediate
- Based in: India

## What I want

- **Search keywords** (each one is run as a separate LinkedIn keyword search):
  - `software developer`
  - `software engineer`
  - `SDE`
  - `full stack developer`
  - `backend developer`
  - `data engineer`
  - `machine learning engineer`
  - `AI engineer`
  - `graduate software engineer`
  - `entry level software engineer`
- **Locations**: India (any city; on-site, hybrid, or remote within India)
- **Employment type**: full-time only
- **Posting recency**: `past_week`
  - For a one-off backlog run, change to `past_month` (or `past_24_hours` for a quick top-up).
- **Max pages per keyword**: `10` (total; fetched in rounds of `2` pages per tool call — keep this ≤ 2, 1 page ≈ 10 s)
- **Max new jobs to evaluate per run**: `60` (safety budget so a run always finishes; newest postings across all keywords are covered first. Raise/lower freely.)
- **Max retries per failed/timed-out tool call**: `1` (with a smaller scope, then skip and note it)
- **Sort by**: `date` (newest first)
- **LinkedIn filters to send**: `job_type=full_time`, `experience_level=entry,associate`, `location=India`
  - If LinkedIn's redesigned search drops classic filters, fall back to putting
    `India` in the keyword text and filtering locations from job details.

## Career pages (`careers_finder`)

- **Recency**: no recency limit — any currently open posting on a registered career page is
  eligible, even if it is older than a week or has no posted date. (`recency: none`)
- **Max new career-page jobs to evaluate per run**: `100`
  - Round-robin across registered sites, newest first; triage rejects (title, seniority,
    employment type, location) are cheap and do not count toward this budget; budget
    leftovers are picked up on the next run.
- **Same rules apply**: the same title keywords, exclusions, experience rule, salary rule
  (15 LPA) and fit-score guidance below are used unchanged. On career pages the fetched
  posting text *is* the employer posting, so the "verify missing years on the employer
  posting" step is automatically satisfied when a description is available.
- **Triage prefilter** (before spending detail fetches / budget): drop postings whose
  title is clearly out of scope (senior/lead/principal/staff/manager/architect, intern,
  contract/part-time, non-software roles) or whose location is clearly not India. Record
  those as `filtered_out` with a short reason.

## Experience rule (most important filter)

I am a fresher (0 YOE) aiming at roles that ask for around 1 year. A posting is
**eligible** when a fresher/1-year candidate can apply:

- **Accept** if the required experience is: fresher, entry level, new grad,
  graduate, `0-1`, `0-2`, `1`, `1+`, `1-2`, "up to 2 years", "6 months to 2 years",
  or no experience requirement stated.
- **Accept with ⚠ concern flag** if "2+ years" is only preferred / "a plus" /
  "good to have", while the mandatory requirement is ≤1 year.
- **Reject** if the minimum required experience is 2+ years: `2+ years`,
  `2-4 years`, `2-6`, `minimum 2 years`, `at least 2 years`, `3+ years`, etc.
  Rule of thumb: **minimum required years ≤ 1 → eligible; minimum required ≥ 2 → reject.**
- **Reject** by title unless the description explicitly says freshers welcome:
  any `Senior`, `Sr.`, `Lead`, `Principal`, `Staff`, `Staff Engineer`,
  `Engineering Manager`, `Director`, `Architect`, `SDE II/III`, `SDE-2/3`,
  "2+ years" in the title.
- **Reject** internships, co-ops, apprenticeships, part-time, contract,
  temporary, freelance, and "intern → full-time conversion" roles.
- If a job says "1+ years" with no upper bound and otherwise fits, accept and
  flag the experience wording as a minor concern.
- **Always verify missing years on the employer's posting:** LinkedIn descriptions are
  often incomplete. When the years requirement is not stated (or is vague), open the
  employer's apply link (via `webfetch`) or search the exact role on the company
  careers site and check its experience requirements **before** shortlisting. If the
  employer posting requires 2+ years → reject with reason
  `experience: employer posting requires N+ years`.

## Salary rule (hard filter)

- **Minimum salary: `15` LPA** (total CTC, INR per annum). Only shortlist jobs whose expected salary is **above 15 LPA** (`> 15.0`).
- Where the number comes from, in priority order:
  1. Salary stated in the LinkedIn posting / JD → use it as-is.
  2. Market data for the **same company + role + location + 0–2 yrs band** from popular sites:
     AmbitionBox, Glassdoor India, Levels.fyi, 6figr, Naukri salary pages, LinkedIn Salary, Indeed India.
     Use `websearch` (e.g. `"<company>" "<role>" salary India AmbitionBox Glassdoor`); at most 2 searches
     per job (one search can cover two roles at the same company).
  3. If sources give a range, use the **typical value** (median / most-reported figure; else the range
     midpoint) as `salary_lpa` — never the top of the range. Put the full range in `salary_notes`.
     If the range straddles 15 LPA, the typical value decides; show the range in `salary_notes`.
  4. If there is no reliable data (tiny startup, staffing agency, no matching role):
     - known high-paying company + standard SWE/ML role → you may estimate from the closest comparable
       role at that company and say so in `salary_notes`;
     - otherwise **not verified** → `filtered_out`, reason `salary: not verified (>15 LPA)`.
- Reject if `salary_lpa <= 15` → `filtered_out`, reason `salary: ~<X> LPA (< 15 LPA)`.
- Store `salary_lpa` (number, LPA), `salary_source` (site name + URL), `salary_notes` (range / quote / why).
- Salary research is bounded: 1–2 web searches per job, retry once on failure, then treat as not verified.

## Hard exclusions (always reject, record reason)

- Not full-time (internship / contract / temporary / part-time)
- Not in India (including "remote - worldwide/global/US only" that excludes India)
- Requires 2+ years (see above)
- Requires a Master's or PhD degree (Bachelor's degree only; preferred MS/PhD is fine)
- Seniority level above entry/associate (senior, lead, staff, principal, manager, architect, director)
- Non-software roles: QA/QC/test engineer, DevOps/SRE/cloud/platform/support/IT support,
  network/systems admin, sales/marketing/customer success, business analyst, data entry
- Experience/pay structured as commission-only or unpaid
- Posting older than the recency window

## Ranking / shortlist priority (higher = shown first)

1. Title matches software developer / software engineer / SDE / full-stack / backend
   (+ data/ML/AI engineer as equal-tier targets)
2. Experience wording says fresher / 0-1 / 0-2 / 1-2 / new grad / graduate
3. Skills in the JD overlap with modern software development (any of: Python, Java,
   JavaScript/TypeScript, C++, Go, Node, React, SQL, Git, REST APIs, data structures,
   algorithms, cloud basics)
4. Product companies > service/consulting/staffing firms
5. Salary disclosed (and reasonable for a fresher) > undisclosed
6. Freshly posted and Easy Apply are small tie-breakers only — never a reason to
   drop a better-fitting job
7. Fewer red flags: vague JD, staffing agency, "unlimited experience" wording,
   2+ years preferred, bond/service agreement, unpaid training

## Fit score guidance (0-100, store in state)

- Start at 70 for a role that passes every hard filter.
- +10 title is an exact target keyword match (e.g. "Software Engineer I", "SDE-1", "Full Stack Developer")
- +8 experience explicitly fresher / 0-1 / 0-2 / 1-2 / new grad
- +7 strong stack overlap with the skills listed above
- +5 product company with a real engineering team / known brand
- -10 2+ years "preferred" wording
- -10 vague JD or staffing agency
- -5 unclear location (India not clearly stated but likely)
- Cap 0-100. Only jobs scoring high enough after hard filters get shortlisted —
  shortlist every job that **passes the hard filters**; the score just orders them.

## Output preferences

- Shortlist size per run: no cap — show every new job that passes the hard filters.
- Keep the chat table concise: `# | Company | Role | Location | Posted | Exp asked | Salary | Score | Apply | Concerns`.
- Also show a compact "filtered out" summary (counts by reason + the title/company/reason
  for each, grouped) so I can spot a bad filter.
- Never show a job that is already in local state or the sheet (in any status).
