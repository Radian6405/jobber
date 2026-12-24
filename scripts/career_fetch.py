#!/usr/bin/env python3
"""Career-page registry + fetch engine for jobber.

Registry: data/career_pages.json (source of truth) + data/career-pages.md
(generated view). Each registered site has a `platform` and `config`; built-in
adapters cover the common ATS platforms and simple JSON/HTML pages, and
`custom` loads `data/sites/<slug>.py` exposing `fetch_jobs(site)` (and optionally
`fetch_detail(site, job)`).

Normalized job:
  {site, company, job_id, title, location, workplace_type, employment_type,
   posted_date, apply_url, description_text, salary_text, detail_ref}

Commands:
  list [--json]
  register --file <json>          upsert one or more site entries, regenerate md
  fetch (--all | --site SLUG) [--out FILE]
  details --site SLUG --ids "id1,id2" [--file FILE]
  render-md
"""

from __future__ import annotations

import argparse
import html
import importlib.util
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
REGISTRY_FILE = DATA_DIR / "career_pages.json"
MD_FILE = DATA_DIR / "career-pages.md"
SCRATCH = DATA_DIR / "state" / "scratch"
DEFAULT_JOBS_FILE = SCRATCH / "career_jobs.json"
IST = timezone(timedelta(hours=5, minutes=30))

PLATFORMS = {"greenhouse", "lever", "ashby", "workday", "smartrecruiters",
             "json_api", "html_links", "custom"}
UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "*/*",
}
TIMEOUT = 25


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #

def die(msg: str, code: int = 1) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    raise SystemExit(code)


def now_iso() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


def today_ist() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d")


def load_json(path: Path, default=None):
    if not Path(path).exists():
        return default
    with Path(path).open("r", encoding="utf-8-sig") as f:
        return json.load(f)


def save_json(path: Path, data) -> None:
    path = Path(path)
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


def resolve_path(p: str) -> Path:
    path = Path(p)
    return path if path.is_absolute() else ROOT / path


def load_items(file: str):
    p = resolve_path(file)
    if not p.exists():
        die(f"file not found: {file}")
    with p.open("r", encoding="utf-8-sig") as f:
        return json.load(f)


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-") or "site"


def dig(obj, path: str, default=None):
    """Dot-path lookup: 'a.b.0.c'."""
    if not path:
        return obj
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return default
        if cur is None:
            return default
    return cur


def html_to_text(s) -> str:
    if not s:
        return ""
    s = str(s)
    s = html.unescape(s)
    s = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</(p|div|li|h[1-6]|tr|section|article|ul|ol)>", "\n", s)
    s = re.sub(r"(?i)<li[^>]*>", "- ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def http_request(method: str, url: str, **kw) -> requests.Response:
    headers = dict(UA)
    headers.update(kw.pop("headers", None) or {})
    kw.setdefault("timeout", TIMEOUT)
    r = requests.request(method, url, headers=headers, **kw)
    r.raise_for_status()
    return r


def norm_job(site: dict, **fields) -> dict:
    slug = site["slug"]
    out = {
        "site": slug,
        "company": fields.get("company") or site.get("name") or slug,
        "job_id": str(fields.get("job_id") or "").strip() or None,
        "title": (fields.get("title") or "").strip() or None,
        "location": fields.get("location") or None,
        "workplace_type": fields.get("workplace_type") or None,
        "employment_type": fields.get("employment_type") or None,
        "posted_date": fields.get("posted_date") or None,
        "apply_url": fields.get("apply_url") or None,
        "description_text": fields.get("description_text") or None,
        "salary_text": fields.get("salary_text") or None,
        "detail_ref": fields.get("detail_ref") or None,
    }
    if not out["job_id"] and out["apply_url"]:
        out["job_id"] = re.sub(r"[^A-Za-z0-9_-]+", "-", out["apply_url"].rstrip("/").split("/")[-1])[:80]
    return out


# --------------------------------------------------------------------------- #
# registry
# --------------------------------------------------------------------------- #

def load_registry() -> dict:
    reg = load_json(REGISTRY_FILE, {"version": 1, "sites": {}})
    reg.setdefault("version", 1)
    reg.setdefault("sites", {})
    return reg


def save_registry(reg: dict) -> None:
    save_json(REGISTRY_FILE, reg)


def render_md(reg: dict) -> None:
    sites = reg.get("sites", {})
    active = sum(1 for s in sites.values() if s.get("active", True))
    lines = [
        "# Career pages — registered sites",
        "",
        "_Auto-generated from `data/career_pages.json` by `scripts/career_fetch.py`. "
        "Do not edit by hand — add sites with the `add_career_page` workflow._",
        "",
        f"**{len(sites)} registered · {active} active** · updated {today_ist()}",
        "",
    ]
    if not sites:
        lines.append("_No sites registered yet._")
        lines.append("")
    for slug, s in sites.items():
        lines.append(f"## {s.get('name', slug)} (`{slug}`)")
        lines.append("")
        lines.append(f"- **Careers URL:** {s.get('careers_url', '')}")
        instr = s.get("instructions") or ""
        lines.append(f"- **Platform / fetch:** `{s.get('platform', '')}`" + (f" — {instr}" if instr else ""))
        if s.get("config"):
            lines.append(f"- **Config:** `{json.dumps(s.get('config'), ensure_ascii=False)}`")
        lines.append(
            f"- **Status:** {'active' if s.get('active', True) else 'inactive'} · "
            f"added {s.get('added_on', '?')} · last verified {s.get('last_verified', '?')} · "
            f"jobs at last check: {s.get('job_count', '?')}"
        )
        if s.get("notes"):
            lines.append(f"- **Notes:** {s.get('notes')}")
        lines.append("")
    MD_FILE.write_text("\n".join(lines), encoding="utf-8")


# --------------------------------------------------------------------------- #
# built-in adapters: fetch_jobs(site) -> list[dict]
# --------------------------------------------------------------------------- #

def fetch_greenhouse(site: dict) -> list[dict]:
    cfg = site.get("config") or {}
    token = cfg.get("board_token")
    if not token:
        raise ValueError("greenhouse config needs board_token")
    region = (cfg.get("region") or "us").lower()
    host = "boards-api.eu.greenhouse.io" if region == "eu" else "boards-api.greenhouse.io"
    r = http_request("GET", f"https://{host}/v1/boards/{token}/jobs?content=true",
                     headers={"Accept": "application/json"})
    data = r.json()
    jobs = []
    for j in data.get("jobs", []) or []:
        loc = (j.get("location") or {}).get("name")
        emp = None
        for m in j.get("metadata") or []:
            if isinstance(m, dict) and str(m.get("name", "")).lower() in ("employment type", "employment_type"):
                val = m.get("value")
                emp = ", ".join(val) if isinstance(val, list) else val
        posted = (j.get("first_published") or j.get("updated_at") or "")
        posted = posted[:10] if posted else None
        salary = None
        for pr in j.get("pay_input_ranges") or []:
            if isinstance(pr, dict):
                salary = f"{pr.get('min_cents', '')} - {pr.get('max_cents', '')} {pr.get('currency_type', '')} ({pr.get('interval', '')})".strip()
                break
        jobs.append({
            "job_id": str(j.get("id")),
            "title": j.get("title"),
            "location": loc,
            "workplace_type": "Remote" if loc and "remote" in loc.lower() else None,
            "employment_type": emp,
            "posted_date": posted,
            "apply_url": j.get("absolute_url"),
            "description_text": html_to_text(j.get("content")),
            "salary_text": salary,
        })
    return jobs


def fetch_lever(site: dict) -> list[dict]:
    cfg = site.get("config") or {}
    token = cfg.get("company") or cfg.get("board_token")
    if not token:
        raise ValueError("lever config needs company (board token)")
    r = http_request("GET", f"https://api.lever.co/v0/postings/{token}?mode=json",
                     headers={"Accept": "application/json"})
    jobs = []
    for j in r.json() or []:
        cats = j.get("categories") or {}
        loc = cats.get("location") or ", ".join(j.get("allLocations") or []) or None
        desc_parts = [j.get("descriptionPlain") or ""]
        for lst in j.get("lists") or []:
            desc_parts.append(f"{lst.get('text') or ''}\n{html_to_text(lst.get('content') or '')}")
        desc_parts.append(j.get("additionalPlain") or "")
        created = j.get("createdAt")
        posted = None
        if created:
            try:
                posted = datetime.fromtimestamp(created / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
            except Exception:
                posted = None
        salary = None
        sr = j.get("salaryRange")
        if isinstance(sr, dict):
            salary = f"{sr.get('min')} - {sr.get('max')} {sr.get('currency', '')} {sr.get('interval', '')}".strip()
        jobs.append({
            "job_id": str(j.get("id")),
            "title": j.get("text"),
            "location": loc,
            "workplace_type": j.get("workplaceType"),
            "employment_type": cats.get("commitment"),
            "posted_date": posted,
            "apply_url": j.get("hostedUrl") or j.get("applyUrl"),
            "description_text": "\n".join(p for p in desc_parts if p).strip(),
            "salary_text": salary,
        })
    return jobs


def fetch_ashby(site: dict) -> list[dict]:
    cfg = site.get("config") or {}
    name = cfg.get("board_name") or cfg.get("organization") or cfg.get("job_board_name")
    if not name:
        raise ValueError("ashby config needs board_name")
    r = http_request("GET", f"https://api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true",
                     headers={"Accept": "application/json"})
    jobs = []
    for j in r.json().get("jobs", []) or []:
        loc = j.get("location")
        sec = [s.get("location") if isinstance(s, dict) else str(s) for s in j.get("secondaryLocations") or []]
        sec = [s for s in sec if s]
        if sec:
            loc = f"{loc}; {', '.join(sec)}" if loc else ", ".join(sec)
        work = j.get("workplaceType") or ("Remote" if j.get("isRemote") else None)
        comp = j.get("compensation") or {}
        salary = comp.get("compensationTierSummary")
        if not salary:
            tiers = comp.get("compensationTierSummaries") or []
            if isinstance(tiers, list) and tiers:
                salary = "; ".join(str(t.get("summary") or t.get("compensationTierSummary") or "") for t in tiers if isinstance(t, dict))
        desc = j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml") or "")
        posted = (j.get("publishedAt") or j.get("publishedDate") or "")
        posted = posted[:10] if posted else None
        jobs.append({
            "job_id": str(j.get("id")),
            "title": j.get("title"),
            "location": loc,
            "workplace_type": work,
            "employment_type": j.get("employmentType"),
            "posted_date": posted,
            "apply_url": j.get("applyUrl") or j.get("jobUrl"),
            "description_text": desc,
            "salary_text": salary,
        })
    return jobs


def _workday_base(site: dict) -> tuple[str, str, str, str]:
    cfg = site.get("config") or {}
    host = cfg.get("host")
    tenant = cfg.get("tenant")
    wsite = cfg.get("site")
    locale = cfg.get("locale") or "en-US"
    if not host or not tenant or not wsite:
        raise ValueError("workday config needs host, tenant and site")
    base_path = cfg.get("base_path") or f"/{locale}/{wsite}"
    return host, tenant, wsite, base_path


def fetch_workday(site: dict) -> list[dict]:
    cfg = site.get("config") or {}
    host, tenant, wsite, base_path = _workday_base(site)
    list_url = f"https://{host}/wday/cxs/{tenant}/{wsite}/jobs"
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    max_postings = int(cfg.get("max_postings") or 1000)
    limit = 20
    offset = 0
    total = None
    out = []
    while offset < max_postings:
        body = {"appliedFacets": cfg.get("applied_facets") or {}, "limit": limit, "offset": offset,
                "searchText": cfg.get("search_text") or ""}
        r = http_request("POST", list_url, headers=headers, json=body)
        data = r.json()
        total = data.get("total", 0) if total is None else total
        postings = data.get("jobPostings") or []
        if not postings:
            break
        for p in postings:
            ext = p.get("externalPath") or ""
            seg = ext.rstrip("/").split("/")[-1] if ext else ""
            posted = p.get("postedOn")
            out.append({
                "job_id": seg or None,
                "title": p.get("title"),
                "location": p.get("locationsText"),
                "workplace_type": None,
                "employment_type": None,
                "posted_date": posted,
                "apply_url": f"https://{host}{base_path}{ext}" if ext else None,
                "description_text": None,
                "detail_ref": ext or None,
            })
        offset += len(postings)
        if total is not None and offset >= total:
            break
    return out


def _workday_detail(site: dict, job: dict) -> dict:
    host, tenant, wsite, _ = _workday_base(site)
    ext = job.get("detail_ref")
    if not ext:
        raise ValueError("workday job has no detail_ref")
    url = f"https://{host}/wday/cxs/{tenant}/{wsite}{ext}"
    r = http_request("GET", url, headers={"Accept": "application/json"})
    info = r.json().get("jobPostingInfo") or r.json()
    upd = {"description_text": html_to_text(info.get("jobDescription") or "")}
    if info.get("location"):
        upd["location"] = info["location"]
    if info.get("timeType"):
        upd["employment_type"] = info["timeType"]
    if info.get("startDate"):
        upd["posted_date"] = str(info["startDate"])[:10]
    if info.get("externalUrl"):
        upd["apply_url"] = info["externalUrl"]
    if info.get("remoteType"):
        upd["workplace_type"] = info["remoteType"]
    return upd


def fetch_smartrecruiters(site: dict) -> list[dict]:
    cfg = site.get("config") or {}
    cid = cfg.get("company_id")
    if not cid:
        raise ValueError("smartrecruiters config needs company_id")
    limit = 100
    offset = 0
    out = []
    public_base = (cfg.get("public_url_base") or f"https://jobs.smartrecruiters.com/{cid}").rstrip("/")
    while True:
        r = http_request("GET", f"https://api.smartrecruiters.com/v1/companies/{cid}/postings?limit={limit}&offset={offset}",
                         headers={"Accept": "application/json"})
        data = r.json()
        content = data.get("content") or []
        if not content:
            break
        for p in content:
            loc = p.get("location") or {}
            loc_bits = [loc.get("city"), loc.get("region"), loc.get("country")]
            loc_str = ", ".join(b for b in loc_bits if b) or None
            if loc.get("remote"):
                loc_str = f"{loc_str} (Remote)" if loc_str else "Remote"
            released = p.get("releasedDate") or ""
            out.append({
                "job_id": str(p.get("id")),
                "title": p.get("name"),
                "location": loc_str,
                "workplace_type": "Remote" if loc.get("remote") else None,
                "employment_type": None,
                "posted_date": released[:10] if released else None,
                "apply_url": f"{public_base}/{p.get('id')}",
                "description_text": None,
                "detail_ref": str(p.get("id")),
            })
        offset += len(content)
        total = data.get("totalFound")
        if (total is not None and offset >= total) or len(content) < limit:
            break
    return out


def _smartrecruiters_detail(site: dict, job: dict) -> dict:
    cid = (site.get("config") or {}).get("company_id")
    if not cid:
        raise ValueError("smartrecruiters config needs company_id")
    r = http_request("GET", f"https://api.smartrecruiters.com/v1/companies/{cid}/postings/{job['job_id']}",
                     headers={"Accept": "application/json"})
    d = r.json()
    sections = (d.get("jobAd") or {}).get("sections") or {}
    parts = []
    for key in ("companyDescription", "jobDescription", "qualifications", "additionalInformation"):
        sec = sections.get(key)
        if isinstance(sec, dict) and sec.get("text"):
            parts.append(html_to_text(sec.get("text")))
    upd = {"description_text": "\n\n".join(p for p in parts if p)}
    emp = (d.get("typeOfEmployment") or {}).get("label")
    if emp:
        upd["employment_type"] = emp
    loc = d.get("location") or {}
    bits = [loc.get("city"), loc.get("region"), loc.get("country")]
    loc_str = ", ".join(b for b in bits if b)
    if loc.get("remote"):
        loc_str = f"{loc_str} (Remote)" if loc_str else "Remote"
        upd["workplace_type"] = "Remote"
    if loc_str:
        upd["location"] = loc_str
    rel = d.get("releasedDate") or ""
    if rel:
        upd["posted_date"] = rel[:10]
    if d.get("applyUrl"):
        upd["apply_url"] = d.get("applyUrl")
    return upd


def fetch_json_api(site: dict) -> list[dict]:
    cfg = site.get("config") or {}
    url = cfg.get("url")
    if not url:
        raise ValueError("json_api config needs url")
    method = (cfg.get("method") or "GET").upper()
    fields = cfg.get("fields") or {}
    if not fields.get("title") or not fields.get("url"):
        raise ValueError("json_api config needs fields.title and fields.url")
    items_path = cfg.get("items_path") or ""
    pag = cfg.get("pagination") or {}
    max_pages = int(pag.get("max_pages") or 1)
    size = int(pag.get("size") or 50)
    param = pag.get("param") or "offset"
    size_param = pag.get("size_param") or "limit"
    offset = int(pag.get("start") or 0)
    out = []
    for _ in range(max(1, max_pages)):
        params = dict(cfg.get("params") or {})
        if pag:
            params[param] = offset
            params[size_param] = size
        if method == "POST":
            body = dict(cfg.get("body") or {})
            if pag and param not in body:
                body[param] = offset
                body[size_param] = size
            r = http_request("POST", url, params=params or None, json=body, headers={"Accept": "application/json"})
        else:
            r = http_request("GET", url, params=params or None, headers={"Accept": "application/json"})
        data = r.json()
        items = dig(data, items_path) if items_path else data
        if not isinstance(items, list) or not items:
            break
        for it in items:
            def fv(name):
                p = fields.get(name)
                return dig(it, p) if p else None
            desc = fv("description")
            if isinstance(desc, str) and "<" in desc:
                desc = html_to_text(desc)
            out.append({
                "job_id": fv("id") or fv("url"),
                "title": fv("title"),
                "location": fv("location"),
                "workplace_type": fv("workplace_type"),
                "employment_type": fv("employment_type"),
                "posted_date": fv("posted_date"),
                "apply_url": fv("url"),
                "description_text": desc,
                "salary_text": fv("salary"),
            })
        if not pag or len(items) < size:
            break
        offset += len(items)
        total = dig(data, pag.get("total_path")) if pag.get("total_path") else None
        if isinstance(total, (int, float)) and offset >= total:
            break
    return out


def fetch_html_links(site: dict) -> list[dict]:
    cfg = site.get("config") or {}
    url = cfg.get("url")
    if not url:
        raise ValueError("html_links config needs url")
    link_re = cfg.get("link_regex")
    if not link_re:
        raise ValueError("html_links config needs link_regex")
    max_jobs = int(cfg.get("max_jobs") or 60)
    r = http_request("GET", url)
    page = r.text
    hrefs = re.findall(r'''href\s*=\s*["']([^"']+)["']''', page, flags=re.I)
    links = []
    seen = set()
    for h in hrefs:
        if not h or h.startswith(("mailto:", "javascript:", "#", "tel:")):
            continue
        absu = h if h.startswith("http") else requests.compat.urljoin(url, h)
        absu = absu.split("#")[0]
        if not re.search(link_re, absu):
            continue
        if absu in seen or absu.rstrip("/") == url.rstrip("/"):
            continue
        seen.add(absu)
        links.append(absu)
        if len(links) >= max_jobs:
            break
    out = []
    for absu in links:
        seg = [s for s in absu.split("?")[0].split("/") if s]
        job_fallback = seg[-1] if seg else absu
        title = job_fallback.replace("-", " ").replace("_", " ")
        desc = None
        loc = None
        try:
            d = http_request("GET", absu)
            dtext = d.text
            m = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", dtext)
            if m:
                title = html_to_text(m.group(1)) or title
            else:
                m = re.search(r"(?is)<title[^>]*>(.*?)</title>", dtext)
                if m:
                    title = html_to_text(m.group(1)) or title
            desc = html_to_text(dtext)
            if cfg.get("location_regex"):
                ml = re.search(cfg["location_regex"], dtext)
                if ml:
                    loc = (ml.group(1) if ml.groups() else ml.group(0)).strip()
            if cfg.get("job_id_regex"):
                mi = re.search(cfg["job_id_regex"], absu)
                if mi:
                    job_fallback = mi.group(1) if mi.groups() else mi.group(0)
        except Exception:
            pass
        out.append({
            "job_id": job_fallback[:120],
            "title": title,
            "location": loc,
            "apply_url": absu,
            "description_text": desc,
        })
    return out


def _load_custom_module(site: dict):
    cfg = site.get("config") or {}
    rel = cfg.get("module") or f"data/sites/{site['slug']}.py"
    p = resolve_path(rel)
    if not p.exists():
        raise ValueError(f"custom adapter module not found: {rel}")
    spec = importlib.util.spec_from_file_location(f"jobber_site_{site['slug'].replace('-', '_')}", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fetch_custom(site: dict) -> list[dict]:
    mod = _load_custom_module(site)
    if not hasattr(mod, "fetch_jobs"):
        raise ValueError("custom adapter must define fetch_jobs(site)")
    return mod.fetch_jobs(site) or []


def detail_custom(site: dict, job: dict) -> dict:
    mod = _load_custom_module(site)
    if hasattr(mod, "fetch_detail"):
        return mod.fetch_detail(site, job) or {}
    return {}


ADAPTERS = {
    "greenhouse": fetch_greenhouse,
    "lever": fetch_lever,
    "ashby": fetch_ashby,
    "workday": fetch_workday,
    "smartrecruiters": fetch_smartrecruiters,
    "json_api": fetch_json_api,
    "html_links": fetch_html_links,
    "custom": fetch_custom,
}

DETAIL_FETCHERS = {
    "workday": _workday_detail,
    "smartrecruiters": _smartrecruiters_detail,
    "custom": detail_custom,
}


def fetch_site(site: dict, retries: int = 1) -> list[dict]:
    adapter = ADAPTERS.get(site.get("platform"))
    if not adapter:
        raise ValueError(f"unknown platform: {site.get('platform')!r}")
    last = None
    for _ in range(retries + 1):
        try:
            raw = adapter(site) or []
            jobs = []
            for j in raw:
                if not isinstance(j, dict):
                    continue
                nj = norm_job(site, **j)
                if nj["title"] and (nj["apply_url"] or nj["job_id"]):
                    jobs.append(nj)
            return jobs
        except Exception as e:  # noqa: BLE001
            last = e
    raise RuntimeError(f"{type(last).__name__}: {last}") from last


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #

def cmd_list(args) -> None:
    reg = load_registry()
    sites = reg.get("sites", {})
    if args.json:
        print_json(sites)
        return
    if not sites:
        print("(no career pages registered)")
        return
    print(f"{'slug':<22} {'active':<7} {'platform':<17} {'jobs':<5} {'verified':<11} name")
    for slug, s in sites.items():
        print(f"{slug:<22} {str(bool(s.get('active', True))):<7} {str(s.get('platform'))[:16]:<17} "
              f"{str(s.get('job_count', '?')):<5} {str(s.get('last_verified', '?')):<11} {s.get('name')}")


def cmd_register(args) -> None:
    reg = load_registry()
    data = load_items(args.file)
    if isinstance(data, dict) and "sites" in data:
        entries = list((data.get("sites") or {}).values()) if isinstance(data.get("sites"), dict) else list(data.get("sites") or [])
    elif isinstance(data, dict) and "slug" not in data and isinstance(data.get("sites"), list):
        entries = data["sites"]
    elif isinstance(data, list):
        entries = data
    else:
        entries = [data]
    saved = []
    for e in entries:
        if not isinstance(e, dict):
            die("register: each entry must be an object")
        slug = (e.get("slug") or "").strip().lower() or slugify(e.get("name") or e.get("careers_url") or "")
        slug = slugify(slug)
        name = (e.get("name") or "").strip()
        careers_url = (e.get("careers_url") or "").strip()
        platform = (e.get("platform") or "").strip()
        if not name or not careers_url:
            die("register: name and careers_url are required")
        if platform not in PLATFORMS:
            die(f"register: platform must be one of {sorted(PLATFORMS)}")
        existing = reg["sites"].get(slug)
        entry = {
            "slug": slug,
            "name": name,
            "careers_url": careers_url,
            "platform": platform,
            "config": e.get("config") or {},
            "instructions": e.get("instructions") or "",
            "notes": e.get("notes"),
            "active": bool(e.get("active", True)),
            "added_on": e.get("added_on") or (existing or {}).get("added_on") or today_ist(),
            "last_verified": e.get("last_verified") or today_ist(),
            "job_count": e.get("job_count") if e.get("job_count") is not None else (existing or {}).get("job_count"),
        }
        reg["sites"][slug] = entry
        saved.append({"slug": slug, "action": "updated" if existing else "added", "platform": platform,
                      "name": name, "careers_url": careers_url})
    save_registry(reg)
    render_md(reg)
    print_json({"registered": saved, "total_sites": len(reg["sites"]), "md": str(MD_FILE)})


def cmd_render_md(_args) -> None:
    reg = load_registry()
    render_md(reg)
    print_json({"md": str(MD_FILE), "sites": len(reg.get("sites", {}))})


def cmd_fetch(args) -> None:
    reg = load_registry()
    sites = reg.get("sites", {})
    if not sites:
        die("no career pages registered — run add_career_page first")
    if args.site:
        if args.site not in sites:
            die(f"unknown site slug: {args.site}")
        targets = [(args.site, sites[args.site])]
    else:
        targets = [(slug, s) for slug, s in sites.items() if s.get("active", True)]
        if not targets:
            die("no active sites in registry")

    result = {"fetched_at": now_iso(), "sites": {}}
    summary_sites = []
    changed = False
    for slug, site in targets:
        entry = {"name": site.get("name"), "careers_url": site.get("careers_url"),
                 "ok": False, "count": 0, "error": None, "jobs": []}
        try:
            jobs = fetch_site(site)
            entry["ok"] = True
            entry["count"] = len(jobs)
            entry["jobs"] = jobs
            site["last_verified"] = today_ist()
            site["job_count"] = len(jobs)
            changed = True
            sample = [{"title": j.get("title"), "location": j.get("location"),
                       "posted_date": j.get("posted_date"),
                       "has_description": bool(j.get("description_text"))} for j in jobs[:2]]
        except Exception as e:  # noqa: BLE001
            entry["error"] = str(e)[:400]
            sample = []
        result["sites"][slug] = entry
        summary_sites.append({"slug": slug, "name": site.get("name"), "ok": entry["ok"],
                              "count": entry["count"], "error": entry["error"], "sample": sample})

    out_file = resolve_path(args.out) if args.out else DEFAULT_JOBS_FILE
    save_json(out_file, result)
    if changed:
        save_registry(reg)
        render_md(reg)
    print_json({
        "fetched_at": result["fetched_at"],
        "out_file": str(out_file),
        "total_jobs": sum(s["count"] for s in summary_sites if s["ok"]),
        "sites": summary_sites,
    })


def cmd_details(args) -> None:
    reg = load_registry()
    sites = reg.get("sites", {})
    slug = args.site
    if slug not in sites:
        die(f"unknown site slug: {slug}")
    site = sites[slug]
    file = resolve_path(args.file) if args.file else DEFAULT_JOBS_FILE
    data = load_json(file, None)
    if not data or slug not in (data.get("sites") or {}):
        die(f"no fetched jobs for {slug} in {file} — run fetch first")
    ids = [i.strip() for i in re.split(r"[,\s]+", args.ids or "") if i.strip()]
    idset = set(ids)
    fetcher = DETAIL_FETCHERS.get(site.get("platform"))
    jobs = data["sites"][slug].get("jobs") or []
    results = []
    changed = False
    for j in jobs:
        if str(j.get("job_id")) not in idset:
            continue
        if not fetcher:
            results.append({"job_id": j.get("job_id"), "ok": True, "note": "platform includes details at fetch time"})
            continue
        try:
            upd = fetcher(site, j) or {}
            j.update({k: v for k, v in upd.items() if v is not None})
            changed = True
            results.append({"job_id": j.get("job_id"), "ok": True,
                            "has_description": bool(j.get("description_text"))})
        except Exception as e:  # noqa: BLE001
            results.append({"job_id": j.get("job_id"), "ok": False, "error": str(e)[:250]})
    missing = [i for i in ids if i not in {str(j.get("job_id")) for j in jobs}]
    if changed:
        save_json(file, data)
    print_json({"site": slug, "requested": len(ids), "updated": results, "unknown_ids": missing})


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="career_fetch", description="jobber career-page fetch engine")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("list", help="list registered sites")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=cmd_list)

    sp = sub.add_parser("register", help="upsert site entry/entries from a JSON file")
    sp.add_argument("--file", required=True)
    sp.set_defaults(func=cmd_register)

    sub.add_parser("render-md", help="regenerate data/career-pages.md from the registry").set_defaults(func=cmd_render_md)

    sp = sub.add_parser("fetch", help="fetch jobs from registered sites")
    g = sp.add_mutually_exclusive_group(required=True)
    g.add_argument("--all", action="store_true")
    g.add_argument("--site")
    sp.add_argument("--out", help="output jobs file (default data/state/scratch/career_jobs.json)")
    sp.set_defaults(func=cmd_fetch)

    sp = sub.add_parser("details", help="lazy-fetch descriptions for selected jobs of a site")
    sp.add_argument("--site", required=True)
    sp.add_argument("--ids", required=True)
    sp.add_argument("--file", help="jobs file (default data/state/scratch/career_jobs.json)")
    sp.set_defaults(func=cmd_details)

    return p


def main(argv=None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
