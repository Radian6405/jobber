---
description: Add a company career page to data/career_pages.json - discover how its jobs can be fetched, verify, register, and regenerate data/career-pages.md
---

You are running the **add_career_page** workflow for the jobber project in
`D:\Coding\jobber`. Read `AGENTS.md` and `output-formats.md` (template 4) first.

The user gives one or more career-page URLs (e.g. `/add_career_page https://…`).
For each URL: figure out how the page is structured and how to fetch its job
postings, verify the fetch works, and record the site with its fetch instructions
in `data/career_pages.json` (which regenerates `data/career-pages.md`).

This workflow does **not** touch the Google Sheet, `data/state/jobs.json`, or the
shortlist. Only `data/career_pages.json`, `data/career-pages.md`, optional
`data/sites/<slug>.py`, and scratch files change.

## Probing discipline (never hang)

- Use `webfetch` for reading pages the user gave you; use short Python probes via
  `shell` for HTML inspection and API calls (`requests` is installed; `bs4` is
  not — use regex/`html.parser`/JSON).
- Every probe must be bounded: one URL, small output, timeout ≤ 25 s. Never loop
  over unbounded pagination while probing (max 2 pages / 40 items for a probe).
- After 2 failed attempts at the same thing, stop trying that route and move to
  the next strategy (or declare it unsupported). No unbounded retries.
- Never print secrets; no logins, no cookies, no captcha solving.

## Steps (per URL)

1. **Normalise the URL**: strip `#fragment` and tracking params (`utm_*`, `gh_src`,
  `source`, etc.); resolve short redirects by following up to 5 redirects.
2. **Duplicate check**: `python scripts/career_fetch.py list --json`. If the same
   site already exists (same normalised `careers_url`, or same platform + board
   token/slug), treat this as **re-verification**: update that entry (status
   `updated`), do not create a duplicate.
3. **Identify the structure**. Fetch the page (`webfetch` / `requests.get`) and
   check the URL + HTML for known platforms, then probe their public API with
   `scripts/career_fetch.py`'s adapters:
   | Platform | Typical URL / signature | `config` |
   |---|---|---|
   | `greenhouse` | `boards.greenhouse.io/<token>`, `job-boards.greenhouse.io/<token>`, `job-boards.eu.greenhouse.io/<token>` (region `eu`), embedded `boards-api.greenhouse.io` | `{"board_token": "<token>", "region": "us"\|"eu"}` |
   | `lever` | `jobs.lever.co/<token>`, `api.lever.co/v0/postings/<token>` | `{"company": "<token>"}` |
   | `ashby` | `jobs.ashbyhq.com/<token>`, `api.ashbyhq.com/posting-api/job-board/<token>` | `{"board_name": "<token>"}` |
   | `workday` | `<tenant>.wdN.myworkdayjobs.com/<locale>/<site>` (also `/wday/cxs/…`), "Sign in" Workday URLs | `{"host": "<tenant>.wdN.myworkdayjobs.com", "tenant": "<tenant>", "site": "<site>", "locale": "<locale>"}` |
   | `smartrecruiters` | `jobs.smartrecruiters.com/<company>`, `careers.smartrecruiters.com/<id>` | `{"company_id": "<id>"}` |
   - Token tips: greenhouse board token = first path segment or `for=<token>` / script URL
     (`boards-api.greenhouse.io/v1/boards/<token>/`); lever token = first path
     segment; ashby = first path segment; workday tenant = subdomain before `.wd…`,
     site = segment after the locale (e.g. `target.wd5.myworkdayjobs.com/en-US/targetcareers`
     → host `target.wd5.myworkdayjobs.com`, tenant `target`, site `targetcareers`,
     locale `en-US`); smartrecruiters id = first path segment or embedded company id.
   - Probe a candidate site object directly:
     ```python
     import sys, json; sys.path.insert(0, "scripts"); import career_fetch as cf
     site = {"slug": "acme", "name": "Acme", "platform": "greenhouse", "config": {...}}
     jobs = cf.fetch_site(site)
     print(len(jobs)); print(json.dumps(jobs[:1], indent=1)[:1500])
     ```
     (keep probe output small — only counts + first job, truncated).
   - If it is not a known platform, inspect the HTML/JS for embedded JSON
     (`__NEXT_DATA__`, `application/ld+json` JobPosting, initial state), inline API
     endpoints, sitemap/RSS, or plain job links. Prefer the generic `json_api`
     adapter (`url`, `method`, `items_path`, `fields` mapping, optional `pagination`)
     or `html_links` (`url`, `link_regex`, optional `location_regex`, `job_id_regex`,
     `max_jobs`) when they fit. If neither fits, write a small adapter at
     `data/sites/<slug>.py` exposing `fetch_jobs(site)` (and `fetch_detail(site, job)`
     if descriptions need a second request), returning dicts with the fields
     `job_id, title, location, workplace_type, employment_type, posted_date,
     apply_url, description_text, salary_text` (`cf.http_request(method, url, **kw)`
     is available). Test it with `cf.fetch_site(site)`.
   - **Unfetchable** (JS-only SPA with no discoverable API, login wall, captcha):
     do 1–2 `websearch` queries to find the company's real ATS board (e.g.
     `"<company>" careers software engineer greenhouse OR lever OR ashby OR workday`
     or `site:jobs.ashbyhq.com "<company>"`). If found, use that URL as `careers_url`
     (note the substitution) and restart step 3. Otherwise stop and report
     **not supported** (template 4 "not supported" variant).
4. **Verify end-to-end**:
   - `fetch_site` returns ≥ 1 job with `title` + `apply_url` + `job_id`.
   - Record which fields are populated across the sample: title, location, apply
     URL, description, posted date, employment type, salary.
   - For detail-only platforms (`workday`, `smartrecruiters`) or a custom adapter
     with `fetch_detail`, fetch the detail for one job and confirm
     `description_text` is non-empty (e.g. call the adapter's detail function or
     run `python scripts/career_fetch.py details` after a test fetch).
   - Do not register a site whose fetch errors or returns zero jobs.
5. **Register** the site:
   - Write `data/state/scratch/site.json`:
     ```json
     {"slug": "acme", "name": "Acme Corp", "careers_url": "https://...",
      "platform": "greenhouse", "config": {...},
      "instructions": "GET https://boards-api.../jobs?content=true; jobs[] -> id/title/location.name/absolute_url/content; no pagination",
      "notes": "quirks, missing fields, detail-fetch behaviour, alternate URLs",
      "job_count": 12, "active": true}
     ```
     `notes` and `instructions` are the site-specific instructions future runs
     rely on — be concrete (endpoints, method, pagination, field mapping, detail
     step, rate limits, missing fields). `company` values used in job records come
     from `name`.
   - Run `python scripts/career_fetch.py register --file data/state/scratch/site.json`.
   - Run `python scripts/career_fetch.py fetch --site <slug>` once to verify the
     registered configuration works end-to-end (expect `ok: true` and a count
     matching the probe). `register` and `fetch` regenerate `data/career-pages.md`.
6. **Report** in chat using template **4** in `output-formats.md` exactly (status,
   careers URL, platform/fetch, jobs found, sample postings, fields available,
   limitations, saved line). Status is `registered`, `updated`, or `not supported`.
