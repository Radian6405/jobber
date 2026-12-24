#!/usr/bin/env python3
"""Sheet-level admin for the jobber tracking spreadsheet.

The tracking sheet is a Google Sheets *Table* (`Table1`, range Sheet1!A1:E50).
Its `Result` column is a DROPDOWN column, so every allowed value must exist in
the table's column rule. This script keeps that dropdown, the table range and
the sheet values in sync with `statuses.md` and with jobber's appends.

Uses the same OAuth credentials file as the google-workspace MCP server.

Commands:
  sync-statuses   rebuild the Result dropdown values from statuses.md
  ensure-rows N   grow the table range so 1-based row N is inside it
  trim-results    trim leading/trailing spaces on Result cells (e.g. " Rejected")
  fix [--needed N]  trim-results + sync-statuses + ensure-rows N
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT / "data" / "config.json"
if not CONFIG_FILE.exists():
    print(f"ERROR: config not found: {CONFIG_FILE} (copy data.example/config.json to data/config.json)",
          file=sys.stderr)
    raise SystemExit(1)
_CFG = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
for _k in ("spreadsheet_id", "credentials_path"):
    if not _CFG.get(_k) or str(_CFG.get(_k)).startswith(("YOUR_", "you@")):
        print(f"ERROR: data/config.json needs a real {_k}", file=sys.stderr)
        raise SystemExit(1)
CREDS_PATH = Path(os.path.expanduser(_CFG["credentials_path"]))
SID = _CFG["spreadsheet_id"]
SHEET_TITLE = _CFG.get("sheet_tab") or "Sheet1"
RESULT_COL = 2  # 0-based column index in the table (C)
STATUSES_MD = ROOT / "statuses.md"

# Dropdown chip colours (bg, fg) keyed by Result value; existing ones preserved.
STYLES = {
    "Applied": ((0.815, 0.886, 0.976), (0.102, 0.310, 0.678)),
    "No Reply": ((0.9019608, 0.9019608, 0.9019608), (0.23921569, 0.23921569, 0.23921569)),
    "Acknowledged": ((0.878, 0.922, 0.996), (0.067, 0.349, 0.722)),
    "Action Needed": ((0.996, 0.937, 0.765), (0.690, 0.376, 0.0)),
    "Assessment/OA": ((0.949, 0.878, 0.996), (0.431, 0.145, 0.647)),
    "Interview": ((0.83137256, 0.92941177, 0.7372549), (0.06666667, 0.4509804, 0.29411766)),
    "Offer": ((0.808, 0.918, 0.839), (0.051, 0.396, 0.176)),
    "Rejected": ((1.0, 0.8117647, 0.7882353), (0.69411767, 0.007843138, 0.007843138)),
    "Withdrawn": ((0.878, 0.878, 0.878), (0.380, 0.380, 0.380)),
}
DEFAULT_STYLE = ((0.95, 0.95, 0.95), (0.2, 0.2, 0.2))


def die(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    raise SystemExit(1)


def get_token() -> str:
    if not CREDS_PATH.exists():
        die(f"credentials file not found: {CREDS_PATH}")
    creds = json.loads(CREDS_PATH.read_text(encoding="utf-8"))
    r = requests.post(creds["token_uri"], data={
        "client_id": creds["client_id"],
        "client_secret": creds["client_secret"],
        "refresh_token": creds["refresh_token"],
        "grant_type": "refresh_token",
    }, timeout=30)
    if r.status_code != 200:
        die(f"oauth refresh failed: {r.status_code} {r.text[:200]}")
    creds["token"] = r.json()["access_token"]
    CREDS_PATH.write_text(json.dumps(creds), encoding="utf-8")
    return creds["token"]


def api(method: str, path: str, token: str, **kw):
    headers = {"Authorization": f"Bearer {token}"}
    r = requests.request(method, f"https://sheets.googleapis.com/v4/spreadsheets/{SID}{path}",
                         headers=headers, timeout=60, **kw)
    if r.status_code >= 300:
        die(f"{method} {path} -> {r.status_code}: {r.text[:500]}")
    return r.json() if r.text else {}


def get_table(token: str) -> tuple[dict, dict]:
    js = api("GET", "?includeGridData=true&fields=sheets(properties,tables)", token)
    for sh in js.get("sheets", []):
        if sh["properties"]["title"] == SHEET_TITLE and sh.get("tables"):
            return sh["properties"], sh["tables"][0]
    die("no table found in Sheet1")


def parse_statuses() -> list[str]:
    if not STATUSES_MD.exists():
        die("statuses.md not found")
    out = []
    for line in STATUSES_MD.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\|\s*`([^`]+)`\s*\|", line)
        if m and m.group(1) not in out:
            out.append(m.group(1))
    if not out:
        die("no statuses parsed from statuses.md")
    return out


def style_value(value: str) -> dict:
    bg, fg = STYLES.get(value, DEFAULT_STYLE)
    return {
        "userEnteredValue": value,
        "dropdownStyle": {
            "backgroundColorStyle": {"rgbColor": {"red": bg[0], "green": bg[1], "blue": bg[2]}},
            "foregroundColorStyle": {"rgbColor": {"red": fg[0], "green": fg[1], "blue": fg[2]}},
        },
    }


def build_rule(statuses: list[str]) -> dict:
    return {
        "condition": {
            "type": "ONE_OF_LIST",
            "values": [style_value(s) for s in statuses],
        },
    }


def cmd_sync_statuses(token: str) -> None:
    statuses = parse_statuses()
    _, table = get_table(token)
    cols = table.get("columnProperties", [])
    result_col = next((c for c in cols if c.get("columnIndex") == RESULT_COL), None)
    if result_col is None:
        die("Result column not found in table")
    before = [v["userEnteredValue"] for v in result_col.get("dataValidationRule", {}).get("condition", {}).get("values", [])]
    result_col["columnType"] = "DROPDOWN"
    result_col["dataValidationRule"] = build_rule(statuses)
    api("POST", ":batchUpdate", token, json={"requests": [{
        "updateTable": {"table": {"tableId": table["tableId"], "columnProperties": cols},
                        "fields": "columnProperties"}
    }]})
    print(json.dumps({"dropdown_before": before, "dropdown_after": statuses}))


def cmd_ensure_rows(token: str, needed: int) -> None:
    _, table = get_table(token)
    rng = table["range"]
    if rng["endRowIndex"] >= needed:
        print(json.dumps({"table_range": rng, "changed": False}))
        return
    new_rng = dict(rng)
    new_rng["endRowIndex"] = needed
    api("POST", ":batchUpdate", token, json={"requests": [{
        "updateTable": {"table": {"tableId": table["tableId"], "range": new_rng}, "fields": "range"}
    }]})
    print(json.dumps({"old_end_row": rng["endRowIndex"], "new_end_row": needed, "changed": True}))


def cmd_trim_results(token: str) -> None:
    _, table = get_table(token)
    end_row = table["range"]["endRowIndex"]  # 1-based last row of table
    js = api("GET", f"/values/{SHEET_TITLE}!A2:C{end_row}?valueRenderOption=FORMATTED_VALUE", token)
    rows = js.get("values", [])
    changed = []
    for i, row in enumerate(rows):
        if len(row) < 3:
            continue
        val = row[2]
        trimmed = str(val).strip()
        if trimmed != val:
            changed.append({"row": i + 2, "old": val, "new": trimmed})
    if not changed:
        print(json.dumps({"trimmed": 0}))
        return
    data = [{"range": f"{SHEET_TITLE}!C{c['row']}", "values": [[c["new"]]]} for c in changed]
    api("POST", "/values:batchUpdate", token, json={"valueInputOption": "USER_ENTERED", "data": data})
    print(json.dumps({"trimmed": len(changed), "cells": changed}))


def main() -> None:
    ap = argparse.ArgumentParser(prog="sheet_admin")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sync-statuses")
    sp = sub.add_parser("ensure-rows")
    sp.add_argument("--needed", type=int, required=True, help="last 1-based sheet row that must be inside the table")
    sub.add_parser("trim-results")
    sp = sub.add_parser("fix")
    sp.add_argument("--needed", type=int, default=0)
    args = ap.parse_args()
    token = get_token()
    if args.cmd == "sync-statuses":
        cmd_sync_statuses(token)
    elif args.cmd == "ensure-rows":
        cmd_ensure_rows(token, args.needed)
    elif args.cmd == "trim-results":
        cmd_trim_results(token)
    elif args.cmd == "fix":
        cmd_trim_results(token)
        cmd_sync_statuses(token)
        if args.needed:
            cmd_ensure_rows(token, args.needed)


if __name__ == "__main__":
    main()
