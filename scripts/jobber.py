#!/usr/bin/env python3
"""jobber state helper CLI.

Single source of truth for local state transitions. The agent (via the
linkedin_finder / email_update playbooks) calls these commands after doing the
LinkedIn / Gmail / Google Sheets I/O through the MCP tools.

State files (all under data/state/):
  jobs.json               every job ever seen + status + history
  pending_shortlist.json  last shortlist awaiting the user's pick
  email_cursor.json       Gmail scan cursor + processed message ids
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
STATE_DIR = DATA_DIR / "state"
JOBS_FILE = STATE_DIR / "jobs.json"
PENDING_FILE = STATE_DIR / "pending_shortlist.json"
CURSOR_FILE = STATE_DIR / "email_cursor.json"
SCRATCH_DIR = STATE_DIR / "scratch"

IST = timezone(timedelta(hours=5, minutes=30))

PIPELINE_STATUSES = {"filtered_out", "shortlisted", "applied", "skipped_by_user"}
DISMISSABLE_STATUSES = {"applied", "skipped_by_user", "filtered_out"}
TERMINAL_RESULTS = {"Rejected", "Withdrawn"}
# Stage ordering for monotonic Result updates from mail.
RESULT_RANK = {
    "Applied": 0,
    "No Reply": 0.5,
    "Acknowledged": 1,
    "Action Needed": 1.5,
    "Assessment/OA": 2,
    "Interview": 3,
    "Offer": 4,
}
KNOWN_RESULTS = set(RESULT_RANK) | TERMINAL_RESULTS

# Words dropped when normalising company names for duplicate detection.
COMPANY_NOISE = {
    "inc", "incorporated", "ltd", "limited", "pvt", "private", "llc", "llp",
    "corp", "corporation", "co", "company", "plc", "group", "holdings",
    "technologies", "technology", "tech", "labs", "lab", "solutions",
    "systems", "software", "global", "india", "the",
}

GENERIC_ATS_DOMAINS = {
    "greenhouse", "lever", "myworkdayjobs", "workday", "ashbyhq", "icims",
    "oraclecloud", "smartrecruiters", "successfactors", "taleo", "brassring",
    "jobvite", "workable", "rippling", "eightfold", "phenompeople",
    "linkedin", "gmail", "google", "microsoft", "amazonaws", "sendgrid",
    "mailgun", "zohorecruit", "bamboohr", "dover", "gem", "wellfound",
}

TITLE_STOPWORDS = {
    "software", "engineer", "engineering", "developer", "development", "sde",
    "full", "stack", "fullstack", "backend", "frontend", "back", "front", "end",
    "i", "ii", "iii", "1", "2", "3", "jr", "junior", "senior", "associate",
    "entry", "level", "intern", "internship", "graduate", "new", "grad", "role",
    "position", "the", "of", "and", "a", "an", "at", "for", "in", "on", "to",
    "with", "remote", "hybrid", "onsite", "india", "bangalore", "bengaluru",
}


# --------------------------------------------------------------------------- #
# small utilities
# --------------------------------------------------------------------------- #

def now_ist() -> datetime:
    return datetime.now(IST)


def iso_now() -> str:
    return now_ist().isoformat(timespec="seconds")


def today_ist() -> str:
    return now_ist().strftime("%Y-%m-%d")


def die(msg: str, code: int = 1) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    raise SystemExit(code)


def load_json(path: Path, default):
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    tmp.replace(path)


def print_json(data) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    print(json.dumps(data, indent=2, ensure_ascii=False))


def load_state() -> dict:
    state = load_json(JOBS_FILE, {"version": 1, "jobs": {}, "runs": []})
    state.setdefault("version", 1)
    state.setdefault("jobs", {})
    state.setdefault("runs", [])
    return state


def save_state(state: dict) -> None:
    save_json(JOBS_FILE, state)


def load_items(file: str):
    """Load a JSON file; '-' reads stdin."""
    if file == "-":
        return json.load(sys.stdin)
    p = Path(file)
    if not p.is_absolute():
        p = Path.cwd() / p
    if not p.exists():
        p = ROOT / file
    if not p.exists():
        die(f"input file not found: {file}")
    with p.open("r", encoding="utf-8-sig") as f:
        return json.load(f)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:48] or "unknown"


def tokens(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (s or "").lower())


def norm_company(s: str) -> str:
    toks = [t for t in tokens(s) if t not in COMPANY_NOISE]
    return " ".join(toks) or " ".join(tokens(s))


def norm_title(s: str) -> str:
    return " ".join(tokens(s))


def title_similarity(a: str, b: str) -> float:
    na, nb = norm_title(a), norm_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return SequenceMatcher(None, na, nb).ratio()


def norm_url(u: str) -> str:
    if not u:
        return ""
    u = u.strip()
    try:
        p = urlparse(u if "://" in u else "https://" + u)
    except Exception:
        return ""
    host = p.netloc.lower()
    for prefix in ("www.", "m.", "in.", "uk."):
        if host.startswith(prefix) and host.count(".") >= 2:
            host = host[len(prefix):]
            break
    path = p.path.lower().rstrip("/")
    # unwrap LinkedIn redirect links: /safety/go/?url=...
    if "linkedin.com" in host and "safety/go" in path:
        q = parse_qs(p.query).get("url")
        if q:
            return norm_url(unquote(q[0]))
    return host + path


def linkedin_view_url(job_id: str) -> str:
    return f"https://www.linkedin.com/jobs/view/{job_id}/" if job_id else ""


def add_history(job: dict, status: str, note: str = "", at: str | None = None) -> None:
    job.setdefault("status_history", []).append(
        {"status": status, "at": at or iso_now(), "note": note or ""}
    )


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #

def cmd_init(_args) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    if not JOBS_FILE.exists():
        save_state({"version": 1, "jobs": {}, "runs": []})
    if not CURSOR_FILE.exists():
        save_json(CURSOR_FILE, {"last_checked_at": None, "processed_ids": []})
    print_json({"ok": True, "state_dir": str(STATE_DIR)})


def find_duplicates(state: dict, company: str, title: str, linkedin_job_id: str = "",
                    url: str = "", exclude_key: str | None = None) -> list[dict]:
    matches = []
    nc = norm_company(company)
    urls = {u for u in (norm_url(url), norm_url(linkedin_view_url(linkedin_job_id))) if u}
    for key, job in state["jobs"].items():
        if key == exclude_key:
            continue
        reasons = []
        if linkedin_job_id and job.get("linkedin_job_id") == linkedin_job_id:
            reasons.append("linkedin_job_id")
        existing_urls = {u for u in (norm_url(job.get("apply_url", "")),
                                      norm_url(job.get("linkedin_url", ""))) if u}
        if urls & existing_urls:
            reasons.append("url")
        if company and title and nc and norm_company(job.get("company", "")) == nc:
            sim = title_similarity(title, job.get("title", ""))
            if sim >= 0.87:
                reasons.append(f"company+title({sim:.2f})")
        if reasons:
            matches.append({
                "key": key,
                "company": job.get("company"),
                "title": job.get("title"),
                "status": job.get("status"),
                "result": job.get("result"),
                "legacy": bool(job.get("legacy")),
                "sheet_row": job.get("sheet_row"),
                "reasons": reasons,
            })
    return matches


def cmd_check_dup(args) -> None:
    state = load_state()
    matches = find_duplicates(state, args.company, args.title,
                              args.linkedin_id or "", args.url or "", args.exclude_key)
    print_json({"duplicate": bool(matches), "matches": matches})


def cmd_new_ids(args) -> None:
    """Print which linkedin job ids are NOT already tracked."""
    state = load_state()
    ids = [i.strip() for i in re.split(r"[,\s]+", args.ids) if i.strip()]
    known = {j.get("linkedin_job_id") for j in state["jobs"].values() if j.get("linkedin_job_id")}
    new = [i for i in ids if i not in known]
    print_json({"new": new, "known": [i for i in ids if i in known]})
    if args.out:
        save_json(SCRATCH_DIR / args.out, new)


def cmd_filter_new(args) -> None:
    """Split fetched career-page jobs into new (untracked) vs already tracked."""
    state = load_state()
    data = load_items(args.file)
    jobs = []

    def add_job(j):
        if isinstance(j, dict):
            jobs.append(j)

    if isinstance(data, dict) and isinstance(data.get("sites"), dict):
        for slug, s in data["sites"].items():
            if isinstance(s, dict) and s.get("ok", True) is not False:
                for j in s.get("jobs", []) or []:
                    add_job(j)
    elif isinstance(data, dict):
        for j in data.get("jobs") or data.get("items") or []:
            add_job(j)
    elif isinstance(data, list):
        for j in data:
            add_job(j)

    new_jobs, tracked = [], []
    by_site = {}
    by_reason = {}
    for j in jobs:
        site = (j.get("site") or "").strip()
        jid = str(j.get("job_id") or j.get("source_job_id") or "").strip()
        key = f"cp:{site}:{jid}" if site and jid else None
        reason = None
        match_key = None
        if key and key in state["jobs"]:
            reason, match_key = "key", key
        else:
            dup = find_duplicates(state, (j.get("company") or "").strip(), (j.get("title") or "").strip(),
                                  "", j.get("apply_url") or "")
            if dup:
                reason, match_key = "duplicate:" + dup[0]["reasons"][0].split("(")[0], dup[0]["key"]
        if reason:
            tracked.append({"site": site, "job_id": jid, "title": j.get("title"), "why": reason, "match": match_key})
            by_reason[reason] = by_reason.get(reason, 0) + 1
            continue
        new_jobs.append(j)
        by_site[site] = by_site.get(site, 0) + 1

    out_path = args.out or str(SCRATCH_DIR / "career_untracked.json")
    out_file = Path(out_path)
    if not out_file.is_absolute():
        out_file = ROOT / out_file
    save_json(out_file, new_jobs)

    summary = {"input": len(jobs), "new": len(new_jobs), "tracked": len(tracked),
               "by_site": by_site, "tracked_reasons": by_reason, "new_file": str(out_file)}
    if args.print_new:
        summary["jobs"] = [{
            "site": j.get("site"), "job_id": j.get("job_id"), "company": j.get("company"),
            "title": j.get("title"), "location": j.get("location"),
            "workplace_type": j.get("workplace_type"), "employment_type": j.get("employment_type"),
            "posted_date": j.get("posted_date"),
            "has_description": bool(j.get("description_text")),
        } for j in new_jobs]
    print_json(summary)


def cmd_import_legacy(args) -> None:
    state = load_state()
    items = load_items(args.file)
    added = updated = 0
    today = today_ist()
    for it in items:
        row = int(it["sheet_row"])
        key = f"legacy:r{row}"
        result = (it.get("result") or "").strip() or None
        job = state["jobs"].get(key)
        if job is None:
            job = {
                "key": key,
                "origin": "legacy_sheet",
                "legacy": True,
                "linkedin_job_id": None,
                "company": (it.get("company") or "").strip(),
                "title": (it.get("role") or it.get("title") or "").strip(),
                "location": None,
                "workplace_type": None,
                "employment_type": None,
                "experience_text": None,
                "salary": None,
                "posted_date": None,
                "apply_url": (it.get("url") or "").strip() or None,
                "linkedin_url": None,
                "description_excerpt": None,
                "match_score": None,
                "concerns": None,
                "source": "legacy_sheet",
                "first_seen": today,
                "run_id": None,
                "status": "applied",
                "reason": None,
                "result": result,
                "applied_on": None,
                "sheet_row": row,
                "dismissed": True,
                "status_history": [{"status": "applied", "at": iso_now(),
                                    "note": f"imported from legacy sheet row {row}"}],
                "email_updates": [],
            }
            state["jobs"][key] = job
            added += 1
        else:
            # legacy rows: keep state in sync with the sheet's Result value
            changed = False
            for field, val in (("company", (it.get("company") or "").strip()),
                               ("title", (it.get("role") or it.get("title") or "").strip())):
                if val and job.get(field) != val:
                    job[field] = val
                    changed = True
            url = (it.get("url") or "").strip() or None
            if url and job.get("apply_url") != url:
                job["apply_url"] = url
                changed = True
            if result is not None and job.get("result") != result:
                job["result"] = result
                changed = True
                add_history(job, f"result:{result}", "synced from legacy sheet row")
            updated += int(changed)
    save_state(state)
    print_json({"added": added, "updated": updated, "total_jobs": len(state["jobs"])})


def cmd_new_run(args) -> None:
    state = load_state()
    today = today_ist()
    runs_today = [r for r in state["runs"] if str(r.get("run_id", "")).startswith(today)]
    run_id = f"{today}-{len(runs_today) + 1:02d}"
    state["runs"].append({"run_id": run_id, "source": args.source, "started_at": iso_now(),
                          "keywords": args.keywords or ""})
    save_state(state)
    print_json({"run_id": run_id})


def cmd_record(args) -> None:
    state = load_state()
    items = load_items(args.file)
    if isinstance(items, dict):
        items = items.get("jobs") or items.get("items") or []
    recorded, skipped = [], []
    for it in items:
        lid = str(it.get("linkedin_job_id") or "").strip() or None
        site = (it.get("site") or "").strip() or None
        source_job_id = str(it.get("source_job_id") or it.get("job_id") or "").strip() or None
        if site and source_job_id:
            key = f"cp:{site}:{source_job_id}"
        elif lid:
            key = f"li:{lid}"
        else:
            key = None
        if key and key in state["jobs"]:
            skipped.append({"key": key, "why": "already exists"})
            continue
        status = it.get("status")
        if status not in {"shortlisted", "filtered_out"}:
            die(f"record: status must be shortlisted or filtered_out, got {status!r}")
        company = (it.get("company") or "").strip()
        title = (it.get("title") or "").strip()
        if not company or not title:
            die("record: every item needs company and title")
        if key is None:
            digest = hashlib.sha1(f"{company}|{title}|{it.get('location','')}".encode()).hexdigest()[:8]
            key = f"manual:{slug(company)}:{slug(title)}:{digest}"
        is_career = bool(site and source_job_id)
        job = {
            "key": key,
            "origin": "careers_finder" if is_career else "linkedin_finder",
            "legacy": False,
            "linkedin_job_id": lid,
            "site": site,
            "source_job_id": source_job_id,
            "company": company,
            "title": title,
            "location": it.get("location"),
            "workplace_type": it.get("workplace_type"),
            "employment_type": it.get("employment_type"),
            "experience_text": it.get("experience_text"),
            "salary": it.get("salary"),
            "salary_lpa": it.get("salary_lpa"),
            "salary_source": it.get("salary_source"),
            "salary_notes": it.get("salary_notes"),
            "posted_date": it.get("posted_date"),
            "apply_url": it.get("apply_url"),
            "linkedin_url": it.get("linkedin_url") or linkedin_view_url(lid) if lid else it.get("linkedin_url"),
            "description_excerpt": it.get("description_excerpt"),
            "match_score": it.get("match_score"),
            "concerns": it.get("concerns"),
            "source": "career_page" if is_career else "linkedin_finder",
            "first_seen": today_ist(),
            "run_id": it.get("run_id") or args.run_id,
            "status": status,
            "reason": it.get("reason") if status == "filtered_out" else None,
            "result": None,
            "applied_on": None,
            "sheet_row": None,
            "dismissed": False,
            "status_history": [{"status": status, "at": iso_now(),
                                "note": (it.get("reason") or it.get("concerns") or "")}],
            "email_updates": [],
        }
        state["jobs"][key] = job
        recorded.append({"key": key, "status": status, "company": company, "title": title})
    save_state(state)
    print_json({"recorded": len(recorded), "skipped": skipped, "jobs": recorded})


def cmd_add_manual(args) -> None:
    """Record jobs the user applied to on their own (found outside jobber)."""
    state = load_state()
    items = load_items(args.file)
    if isinstance(items, dict):
        items = items.get("items") or items.get("jobs") or []
    out = []
    for it in items:
        company = (it.get("company") or "").strip()
        title = (it.get("title") or "").strip()
        url = (it.get("url") or it.get("apply_url") or "").strip()
        date = it.get("applied_on") or today_ist()
        if not company or not title or not url:
            die("add-manual: every item needs company, title and url")
        dup = find_duplicates(state, company, title, "", url)
        if dup:
            die(f"add-manual: {company} / {title} matches existing job(s): "
                f"{[d['key'] for d in dup]}")
        digest = hashlib.sha1(f"{company}|{title}|{url}".encode()).hexdigest()[:8]
        key = f"manual:{slug(company)}:{slug(title)}:{digest}"
        job = {
            "key": key, "origin": "manual_user", "legacy": False,
            "linkedin_job_id": None, "company": company, "title": title,
            "location": it.get("location"), "workplace_type": None,
            "employment_type": None, "experience_text": None, "salary": None,
            "salary_lpa": it.get("salary_lpa"), "salary_source": None,
            "salary_notes": None, "posted_date": None, "apply_url": url,
            "linkedin_url": None, "description_excerpt": None, "match_score": None,
            "concerns": "found by user", "source": "user_found",
            "first_seen": today_ist(), "run_id": None, "status": "applied",
            "reason": None, "result": "Applied", "applied_on": date,
            "sheet_row": None, "dismissed": True,
            "status_history": [{"status": "applied", "at": iso_now(),
                                "note": "applied independently; added by user"}],
            "email_updates": [],
        }
        state["jobs"][key] = job
        out.append({"key": key, "company": company, "title": title, "url": url,
                    "link": url, "applied_on": date, "sheet_result": "Applied"})
    save_state(state)
    print_json({"added": out})


def cmd_shortlist(args) -> None:
    state = load_state()
    data = load_items(args.file)
    run_id = data.get("run_id")
    raw_items = data.get("items") or []
    if not raw_items:
        die("shortlist: items is empty")
    items = []
    seen_n, seen_key = set(), set()
    for it in raw_items:
        n = int(it["n"])
        key = it["key"]
        if n in seen_n or key in seen_key:
            die(f"shortlist: duplicate n or key ({n}, {key})")
        seen_n.add(n)
        seen_key.add(key)
        job = state["jobs"].get(key)
        if not job:
            die(f"shortlist: unknown key {key}")
        items.append({
            "n": n,
            "key": key,
            "linkedin_job_id": job.get("linkedin_job_id"),
            "company": job.get("company"),
            "title": job.get("title"),
            "location": job.get("location"),
            "posted_date": job.get("posted_date"),
            "experience_text": job.get("experience_text"),
            "salary": job.get("salary"),
            "salary_lpa": job.get("salary_lpa"),
            "salary_source": job.get("salary_source"),
            "salary_notes": job.get("salary_notes"),
            "apply_url": job.get("apply_url"),
            "linkedin_url": job.get("linkedin_url"),
            "match_score": job.get("match_score"),
            "concerns": job.get("concerns"),
        })
    prev = load_json(PENDING_FILE, None)
    replaced = bool(prev and prev.get("items") and not prev.get("resolved"))
    pending = {"run_id": run_id, "created_at": iso_now(), "resolved": False, "items": items}
    save_json(PENDING_FILE, pending)
    print_json({"saved": len(items), "replaced_unresolved": replaced, "run_id": run_id})


def cmd_pending(_args) -> None:
    pending = load_json(PENDING_FILE, None)
    if not pending or not pending.get("items") or pending.get("resolved"):
        print_json({"pending": None})
        return
    print_json(pending)


def _parse_nums(spec: str | None) -> list[int]:
    if not spec:
        return []
    out = []
    for part in re.split(r"[,\s]+", spec.strip()):
        if not part:
            continue
        if not part.isdigit():
            die(f"not a shortlist number: {part!r}")
        out.append(int(part))
    return out


def cmd_decide(args) -> None:
    pending = load_json(PENDING_FILE, None)
    if not pending or not pending.get("items") or pending.get("resolved"):
        die("no pending shortlist to decide on")
    by_n = {it["n"]: it for it in pending["items"]}
    applied = _parse_nums(args.applied)
    skipped = _parse_nums(args.skipped)
    if args.skip_rest:
        applied_set, skipped_set = set(applied), set(skipped)
        for n in by_n:
            if n not in applied_set and n not in skipped_set:
                skipped.append(n)
    overlap = set(applied) & set(skipped)
    if overlap:
        die(f"numbers in both applied and skipped: {sorted(overlap)}")
    bad = [n for n in applied + skipped if n not in by_n]
    if bad:
        die(f"numbers not in pending shortlist: {sorted(bad)}")
    uncovered = [n for n in by_n if n not in set(applied) | set(skipped)]
    if uncovered:
        die(f"uncovered shortlist numbers: {sorted(uncovered)} (decide them or pass --skip-rest)")
    date = args.date or today_ist()
    state = load_state()
    out_applied, out_skipped = [], []
    for n in sorted(applied):
        it = by_n[n]
        job = state["jobs"][it["key"]]
        job["status"] = "applied"
        job["applied_on"] = date
        job["result"] = "Applied"
        job["decision_n"] = n
        add_history(job, "applied", f"user chose apply (shortlist #{n})")
        out_applied.append({
            "key": job["key"], "n": n, "company": job["company"], "title": job["title"],
            "apply_url": job.get("apply_url"), "linkedin_url": job.get("linkedin_url"),
            "link": job.get("apply_url") or job.get("linkedin_url"),
            "salary_lpa": job.get("salary_lpa"),
            "applied_on": date, "sheet_result": "Applied", "linkedin_job_id": job.get("linkedin_job_id"),
        })
    for n in sorted(skipped):
        it = by_n[n]
        job = state["jobs"][it["key"]]
        job["status"] = "skipped_by_user"
        job["decision_n"] = n
        add_history(job, "skipped_by_user", f"user chose not to apply (shortlist #{n})")
        out_skipped.append({"key": job["key"], "n": n, "company": job["company"],
                            "title": job["title"], "linkedin_job_id": job.get("linkedin_job_id")})
    save_state(state)
    pending["resolved"] = True
    pending["resolved_at"] = iso_now()
    pending["decision"] = {"applied": sorted(applied), "skipped": sorted(skipped), "date": date}
    save_json(PENDING_FILE, pending)
    save_json(STATE_DIR / "last_decision.json",
              {"run_id": pending.get("run_id"), "decided_at": iso_now(), "date": date,
               "applied": out_applied, "skipped": out_skipped})
    print_json({"applied": out_applied, "skipped": out_skipped})


def cmd_mark_sheet(args) -> None:
    state = load_state()
    items = load_items(args.file) if args.file else [{"key": args.key, "sheet_row": args.row}]
    done = []
    for it in items:
        key = it["key"]
        job = state["jobs"].get(key)
        if not job:
            die(f"mark-sheet: unknown key {key}")
        job["sheet_row"] = int(it["sheet_row"])
        add_history(job, "sheet_row", f"appended to sheet row {job['sheet_row']}")
        done.append({"key": key, "sheet_row": job["sheet_row"], "company": job["company"]})
    save_state(state)
    print_json({"updated": done})


def cmd_set_status(args) -> None:
    state = load_state()
    job = state["jobs"].get(args.key)
    if not job:
        die(f"unknown key {args.key}")
    if args.status not in PIPELINE_STATUSES:
        die(f"status must be one of {sorted(PIPELINE_STATUSES)}")
    job["status"] = args.status
    if args.status == "applied" and args.date:
        job["applied_on"] = args.date
    if args.reason:
        job["reason"] = args.reason
    add_history(job, args.status, args.note or args.reason or "manual update")
    save_state(state)
    print_json({"key": args.key, "status": job["status"], "result": job.get("result"),
                "reason": job.get("reason"), "applied_on": job.get("applied_on"),
                "sheet_row": job.get("sheet_row")})


def cmd_set_salary(args) -> None:
    state = load_state()
    job = state["jobs"].get(args.key)
    if not job:
        die(f"unknown key {args.key}")
    old = job.get("salary_lpa")
    job["salary_lpa"] = args.lpa
    if args.source is not None:
        job["salary_source"] = args.source
    if args.notes is not None:
        job["salary_notes"] = args.notes
    add_history(job, "salary", f"salary estimate {old} -> {args.lpa} LPA ({args.source or 'no source'})")
    save_state(state)
    print_json({"key": args.key, "old_salary_lpa": old, "salary_lpa": job["salary_lpa"],
                "salary_source": job.get("salary_source"), "salary_notes": job.get("salary_notes")})


def cmd_set_result(args) -> None:
    state = load_state()
    job = state["jobs"].get(args.key)
    if not job:
        die(f"unknown key {args.key}")
    old = job.get("result")
    job["result"] = args.result
    if args.sheet_row:
        job["sheet_row"] = int(args.sheet_row)
    if args.applied_on:
        job["applied_on"] = args.applied_on
    add_history(job, f"result:{args.result}", args.note or f"manual update (was {old})")
    save_state(state)
    print_json({"key": args.key, "old_result": old, "result": job["result"],
                "sheet_row": job.get("sheet_row")})


def cmd_list(args) -> None:
    state = load_state()
    rows = []
    for key, job in state["jobs"].items():
        if args.status and job.get("status") != args.status:
            continue
        if args.result and (job.get("result") or "") != args.result:
            continue
        if args.legacy is True and not job.get("legacy"):
            continue
        if args.legacy is False and job.get("legacy"):
            continue
        if args.run_id and job.get("run_id") != args.run_id:
            continue
        if args.search:
            hay = f"{job.get('company','')} {job.get('title','')} {key}".lower()
            if args.search.lower() not in hay:
                continue
        rows.append(job)
    if args.json:
        print_json(rows)
        return
    if not rows:
        print("(no matching jobs)")
        return
    print(f"{'key':<34} {'status':<16} {'result':<14} {'sheet':<6} {'company':<22} title")
    for j in rows:
        print(f"{j['key']:<34} {str(j.get('status')):<16} {str(j.get('result') or '-'):<14} "
              f"{str(j.get('sheet_row') or '-'):<6} {str(j.get('company'))[:22]:<22} {j.get('title')}")


def cmd_show(args) -> None:
    state = load_state()
    job = state["jobs"].get(args.key)
    if not job:
        die(f"unknown key {args.key}")
    print_json(job)


def cmd_dismiss_queue(_args) -> None:
    state = load_state()
    queue = []
    for key, job in state["jobs"].items():
        if job.get("legacy"):
            continue
        if job.get("dismissed"):
            continue
        if job.get("status") not in DISMISSABLE_STATUSES:
            continue
        if not job.get("linkedin_job_id"):
            continue
        queue.append({"key": key, "job_id": job["linkedin_job_id"],
                      "company": job.get("company"), "title": job.get("title"),
                      "status": job.get("status")})
    print_json({"queue": queue, "count": len(queue)})


def cmd_mark_dismissed(args) -> None:
    state = load_state()
    done = []
    for key in args.keys:
        job = state["jobs"].get(key)
        if not job:
            die(f"unknown key {key}")
        job["dismissed"] = True
        add_history(job, "dismissed", args.note or "dismissed on LinkedIn")
        done.append(key)
    save_state(state)
    print_json({"dismissed": done})


def cmd_email_cursor(_args) -> None:
    cur = load_json(CURSOR_FILE, {"last_checked_at": None, "processed_ids": []})
    print_json(cur)


def cmd_email_cursor_baseline(_args) -> None:
    cur = load_json(CURSOR_FILE, {"last_checked_at": None, "processed_ids": []})
    if cur.get("last_checked_at"):
        print_json({"cursor": cur, "initialised": False})
        return
    state = load_state()
    dates = [j.get("applied_on") for j in state["jobs"].values()
             if j.get("status") == "applied" and not j.get("legacy") and j.get("applied_on")]
    if dates:
        d = min(dates)
        base = datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=IST)
        how = f"start of earliest applied date ({d})"
    else:
        base = now_ist()
        how = "now (no applied jobs yet)"
    cur["last_checked_at"] = base.isoformat(timespec="seconds")
    save_json(CURSOR_FILE, cur)
    print_json({"cursor": cur, "initialised": True, "baseline": cur["last_checked_at"], "why": how})


def cmd_email_cursor_set(args) -> None:
    cur = load_json(CURSOR_FILE, {"last_checked_at": None, "processed_ids": []})
    if not args.until:
        die("--until is required")
    cur["last_checked_at"] = args.until
    ids = [i.strip() for i in re.split(r"[,\s]+", args.processed or "") if i.strip()]
    existing = cur.get("processed_ids") or []
    seen = set(existing)
    for i in ids:
        if i not in seen:
            existing.append(i)
            seen.add(i)
    cur["processed_ids"] = existing[-5000:]
    save_json(CURSOR_FILE, cur)
    print_json({"last_checked_at": cur["last_checked_at"], "added_processed": len(ids),
                "processed_total": len(cur["processed_ids"])})


def cmd_match_mail(args) -> None:
    state = load_state()
    body = ""
    if args.body_file:
        p = Path(args.body_file)
        if not p.is_absolute():
            p = ROOT / p
        body = p.read_text(encoding="utf-8", errors="replace")
    text = " ".join(filter(None, [args.mail_from, args.subject, args.snippet, body])).lower()
    frm = (args.mail_from or "").lower()
    domain = ""
    m = re.search(r"@([a-z0-9.-]+)", frm)
    if m:
        parts = [p for p in m.group(1).split(".") if p]
        domain = parts[-2] if len(parts) >= 2 else parts[0]
    candidates = []
    for key, job in state["jobs"].items():
        if job.get("status") != "applied":
            continue
        score = 0.0
        company_signal = 0.0
        nc = norm_company(job.get("company", ""))
        if nc and nc in re.sub(r"[^a-z0-9]+", " ", text):
            company_signal += 10
        else:
            ctoks = [t for t in nc.split() if len(t) >= 3]
            if ctoks:
                hit = sum(1 for t in ctoks if re.search(rf"\b{re.escape(t)}\b", text))
                company_signal += 6 * hit / len(ctoks)
        if domain and domain not in GENERIC_ATS_DOMAINS:
            if domain in nc.replace(" ", "") or any(t == domain for t in nc.split()):
                company_signal += 4
        score += company_signal
        nt = norm_title(job.get("title", ""))
        if nt and nt in " ".join(tokens(text)):
            score += 5
        else:
            ttoks = [t for t in tokens(job.get("title", ""))
                     if t not in TITLE_STOPWORDS and len(t) >= 2]
            if ttoks:
                hit = sum(1 for t in ttoks if re.search(rf"\b{re.escape(t)}\b", text))
                score += 4 * hit / len(ttoks)
        if company_signal > 0 and score >= 4:
            candidates.append({
                "key": key, "score": round(score, 2),
                "company": job.get("company"), "title": job.get("title"),
                "result": job.get("result"), "sheet_row": job.get("sheet_row"),
                "legacy": bool(job.get("legacy")), "applied_on": job.get("applied_on"),
                "linkedin_job_id": job.get("linkedin_job_id"),
            })
    candidates.sort(key=lambda c: (-c["score"], c["key"]))
    print_json({"sender_domain": domain, "candidates": candidates[:8]})


def cmd_email_apply(args) -> None:
    state = load_state()
    items = load_items(args.file)
    if isinstance(items, dict):
        items = items.get("updates") or items.get("items") or []
    applied, skipped = [], []
    for it in items:
        key = it.get("key")
        job = state["jobs"].get(key)
        if not job:
            die(f"email-apply: unknown key {key}")
        if job.get("status") != "applied":
            skipped.append({"key": key, "why": f"job status is {job.get('status')}, not applied"})
            continue
        new = it.get("result")
        old = job.get("result")
        if not new:
            skipped.append({"key": key, "why": "no result given"})
            continue
        if new == old:
            skipped.append({"key": key, "why": "result unchanged"})
            continue
        # monotonic guard
        blocked = None
        if not args.force:
            if old in TERMINAL_RESULTS:
                blocked = f"current result {old!r} is terminal"
            elif old in RESULT_RANK and new in RESULT_RANK and RESULT_RANK[new] < RESULT_RANK[old]:
                blocked = f"would downgrade {old!r} -> {new!r}"
        if blocked:
            skipped.append({"key": key, "why": blocked + " (use --force to override)"})
            continue
        job["result"] = new
        record = {
            "message_id": it.get("message_id"),
            "thread_id": it.get("thread_id"),
            "mail_date": it.get("mail_date"),
            "from": it.get("from"),
            "subject": it.get("subject"),
            "classification": it.get("classification"),
            "old_result": old,
            "new_result": new,
            "evidence": it.get("evidence"),
            "recorded_at": iso_now(),
        }
        job.setdefault("email_updates", []).append(record)
        add_history(job, f"result:{new}",
                    f"mail {it.get('message_id')} ({it.get('classification')}): {old} -> {new}")
        applied.append({"key": key, "company": job.get("company"), "title": job.get("title"),
                        "old_result": old, "new_result": new, "sheet_row": job.get("sheet_row")})
    save_state(state)
    print_json({"applied": applied, "skipped": skipped})


# --------------------------------------------------------------------------- #
# argument parsing
# --------------------------------------------------------------------------- #

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="jobber", description="jobber state helper")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init").set_defaults(func=cmd_init)

    sp = sub.add_parser("check-dup", help="check whether a job is already tracked")
    sp.add_argument("--company", required=True)
    sp.add_argument("--title", required=True)
    sp.add_argument("--linkedin-id", dest="linkedin_id")
    sp.add_argument("--url")
    sp.add_argument("--exclude-key")
    sp.set_defaults(func=cmd_check_dup)

    sp = sub.add_parser("new-ids", help="which linkedin ids are not tracked yet")
    sp.add_argument("ids")
    sp.add_argument("--out", help="also save the list to data/state/scratch/<out>")
    sp.set_defaults(func=cmd_new_ids)

    sp = sub.add_parser("filter-new", help="split fetched career-page jobs into new vs already tracked")
    sp.add_argument("--file", required=True)
    sp.add_argument("--out", help="where to save the untracked jobs (default data/state/scratch/career_untracked.json)")
    sp.add_argument("--print-new", action="store_true", help="include compact metadata for every new job")
    sp.set_defaults(func=cmd_filter_new)

    sp = sub.add_parser("import-legacy", help="import/sync legacy sheet rows")
    sp.add_argument("--file", required=True)
    sp.set_defaults(func=cmd_import_legacy)

    sp = sub.add_parser("new-run")
    sp.add_argument("--source", default="linkedin_finder")
    sp.add_argument("--keywords", default="")
    sp.set_defaults(func=cmd_new_run)

    sp = sub.add_parser("record", help="record evaluated jobs (shortlisted / filtered_out)")
    sp.add_argument("--file", required=True)
    sp.add_argument("--run-id", dest="run_id")
    sp.set_defaults(func=cmd_record)

    sp = sub.add_parser("add-manual", help="record a job the user applied to on their own")
    sp.add_argument("--file", required=True)
    sp.set_defaults(func=cmd_add_manual)

    sp = sub.add_parser("shortlist", help="save pending shortlist")
    sp.add_argument("--file", required=True)
    sp.set_defaults(func=cmd_shortlist)

    sub.add_parser("pending", help="show pending shortlist").set_defaults(func=cmd_pending)

    sp = sub.add_parser("decide", help="apply user's pick from pending shortlist")
    sp.add_argument("--applied", help="comma list of shortlist numbers to apply")
    sp.add_argument("--skipped", help="comma list of shortlist numbers to skip")
    sp.add_argument("--skip-rest", action="store_true", help="skip every unmentioned number")
    sp.add_argument("--date", help="applied date YYYY-MM-DD (default today IST)")
    sp.set_defaults(func=cmd_decide)

    sp = sub.add_parser("mark-sheet", help="store sheet row for a job")
    sp.add_argument("--file")
    sp.add_argument("--key")
    sp.add_argument("--row", type=int)
    sp.set_defaults(func=cmd_mark_sheet)

    sp = sub.add_parser("set-status")
    sp.add_argument("key")
    sp.add_argument("status")
    sp.add_argument("--note")
    sp.add_argument("--reason", help="reason (used with filtered_out)")
    sp.add_argument("--date", help="applied date YYYY-MM-DD (only with status applied)")
    sp.set_defaults(func=cmd_set_status)

    sp = sub.add_parser("set-salary", help="store salary estimate (LPA) for a job")
    sp.add_argument("key")
    sp.add_argument("--lpa", type=float, required=True)
    sp.add_argument("--source")
    sp.add_argument("--notes")
    sp.set_defaults(func=cmd_set_salary)

    sp = sub.add_parser("set-result", help="manually set a job's result/status")
    sp.add_argument("key")
    sp.add_argument("result")
    sp.add_argument("--note")
    sp.add_argument("--sheet-row", type=int)
    sp.add_argument("--applied-on")
    sp.set_defaults(func=cmd_set_result)

    sp = sub.add_parser("list")
    sp.add_argument("--status")
    sp.add_argument("--result")
    sp.add_argument("--legacy", action="store_true", default=None)
    sp.add_argument("--no-legacy", dest="legacy", action="store_false")
    sp.add_argument("--run-id", dest="run_id")
    sp.add_argument("--search")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=cmd_list)

    sp = sub.add_parser("show")
    sp.add_argument("key")
    sp.set_defaults(func=cmd_show)

    sub.add_parser("dismiss-queue", help="jobs to dismiss on LinkedIn").set_defaults(func=cmd_dismiss_queue)

    sp = sub.add_parser("mark-dismissed")
    sp.add_argument("keys", nargs="+")
    sp.add_argument("--note")
    sp.set_defaults(func=cmd_mark_dismissed)

    sub.add_parser("email-cursor", help="show gmail cursor").set_defaults(func=cmd_email_cursor)
    sub.add_parser("email-cursor-baseline",
                   help="initialise cursor if unset").set_defaults(func=cmd_email_cursor_baseline)

    sp = sub.add_parser("email-cursor-set")
    sp.add_argument("--until", required=True, help="ISO timestamp for new last_checked_at")
    sp.add_argument("--processed", help="comma list of processed gmail message ids")
    sp.set_defaults(func=cmd_email_cursor_set)

    sp = sub.add_parser("match-mail", help="rank applied jobs that a mail could refer to")
    sp.add_argument("--from", dest="mail_from")
    sp.add_argument("--subject")
    sp.add_argument("--snippet")
    sp.add_argument("--body-file")
    sp.set_defaults(func=cmd_match_mail)

    sp = sub.add_parser("email-apply", help="record classified mail updates")
    sp.add_argument("--file", required=True)
    sp.add_argument("--force", action="store_true", help="allow downgrade overrides")
    sp.set_defaults(func=cmd_email_apply)

    return p


def main(argv=None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
