#!/usr/bin/env python3
"""csc-hub: Zero-manual-entry portfolio dashboard generated from CSC contracts.

Scans a parent directory for project repositories, detects stack & Contract-Style
Comments (CSC) governance files (`contract/CONTRACT.md` or root `CONTRACT.md`),
reads top open priorities from `FUTURE.md` and newest merged items bottom-to-top
from `DELTALOG.md` / `FUTURE.md`, optionally verifies SHA-256 locks via `csc-mcp`
(with stdlib `.csc-locks.json` fallback), and writes a self-contained static HTML
dashboard with Grid/Table views, stack filter pills, search, and dark/light themes.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import html
import http.client
import http.server
import json
import os
import re
import ssl
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

HUB_MARKER = "csc-hub-dashboard"


def read_text_safe(path: Path, max_bytes: int = 262144) -> str:
    try:
        with path.open("rb") as f:
            return f.read(max_bytes).decode("utf-8", errors="replace")
    except OSError:
        return ""


def read_json_safe(path: Path) -> Optional[dict]:
    if not path.is_file():
        return None
    try:
        data = json.loads(read_text_safe(path))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def detect_stack(site_dir: Path) -> Tuple[str, str]:
    """Return (display_stack, category_key) for a project directory."""
    if (site_dir / "artisan").is_file():
        return "Laravel", "php"
    if (site_dir / "wp-config.php").is_file() or (site_dir / "wp-load.php").is_file():
        return "WordPress", "cms"
    if (site_dir / "manage.py").is_file():
        return "Django", "python"
    if (site_dir / "pyproject.toml").is_file() or (site_dir / "requirements.txt").is_file() or (site_dir / "api" / "app" / "main.py").is_file():
        req_text = read_text_safe(site_dir / "requirements.txt", 8192).lower()
        py_text = read_text_safe(site_dir / "pyproject.toml", 8192).lower()
        blob = req_text + "\n" + py_text
        if "fastapi" in blob or (site_dir / "api" / "app" / "main.py").is_file():
            return "FastAPI", "python"
        if "flask" in blob:
            return "Flask", "python"
        return "Python", "python"
    if (site_dir / "package.json").is_file():
        pkg = read_json_safe(site_dir / "package.json") or {}
        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})} if isinstance(pkg, dict) else {}
        if "next" in deps:
            return "Next.js", "node"
        if "react" in deps:
            return "React", "node"
        if "expo" in deps:
            return "Expo", "node"
        return "Node.js", "node"
    if (site_dir / "composer.json").is_file():
        return "PHP", "php"
    if (site_dir / "index.html").is_file():
        return "Static HTML", "static"
    return "Project", "static"


def derive_description(name: str, site_dir: Path, overrides: Dict[str, str]) -> str:
    """Return description from config override, README first line, or CONTRACT.md purpose."""
    if name in overrides:
        return overrides[name]
    for cand in (site_dir / "README.md", site_dir / "readme.md"):
        if cand.is_file():
            for line in read_text_safe(cand, 4096).splitlines():
                st = line.strip().lstrip("#").strip()
                if st and not st.startswith(("![", "[![", "---", "```", ">", "<")):
                    st = re.sub(r"[`*_]", "", st)
                    if len(st) > 6:
                        return st[:110] + ("…" if len(st) > 110 else "")
    return f"Local repository: {name}"


def probe_http(host: str, use_https: bool) -> Optional[int]:
    try:
        if use_https:
            ctx = ssl._create_unverified_context()
            conn = http.client.HTTPSConnection(host, timeout=1.5, context=ctx)
        else:
            conn = http.client.HTTPConnection(host, timeout=1.5)
        conn.request("HEAD", "/")
        resp = conn.getresponse()
        conn.close()
        return resp.status
    except Exception:
        return None


def probe_site(host: str) -> Tuple[str, Optional[int], str, str]:
    for use_https in (True, False):
        code = probe_http(host, use_https)
        if code is not None:
            scheme = "https" if use_https else "http"
            kind = "live" if 200 <= code < 400 else "warn"
            label = "Live" if kind == "live" else f"HTTP {code}"
            return f"{scheme}://{host}", code, kind, label
    return f"https://{host}", None, "muted", "Offline"


def _load_csc_core() -> Tuple[Any, Any]:
    """Optional upgrade: use csc_mcp.core if installed."""
    try:
        from csc_mcp.core import resolve_csc_repo, verify_locks
        return resolve_csc_repo, verify_locks
    except Exception:
        return None, None


def _verify_locks_stdlib(gov_dir: Path) -> Tuple[str, str]:
    """Verify .csc-locks.json using pure stdlib SHA-256 hashing."""
    locks_file = gov_dir / ".csc-locks.json"
    if not locks_file.is_file():
        return "unlocked", "CSC contract present (not locked)"
    data = read_json_safe(locks_file)
    if not data or not isinstance(data.get("hashes"), dict):
        return "drift", "CSC lockfile invalid"
    verified = 0
    mismatches = 0
    for rel, expected in data["hashes"].items():
        fp = gov_dir / rel
        if not fp.is_file():
            mismatches += 1
            continue
        actual = hashlib.sha256(fp.read_bytes()).hexdigest()
        if actual == expected:
            verified += 1
        else:
            mismatches += 1
    if mismatches == 0 and verified > 0:
        return "locked", f"CSC locked ({verified} verified)"
    return "drift", f"CSC lock drift ({mismatches} mismatch{'es' if mismatches != 1 else ''})"


def _render_md_inline(raw: str, max_len: int = 128) -> str:
    s = raw.strip()
    s = re.sub(r"~~([^~]+)~~", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > max_len:
        cut = s[: max_len - 1].rsplit(" ", 1)[0]
        s = (cut if len(cut) > 40 else s[: max_len - 1]).rstrip(" ,;:-(") + "…"
    escaped = html.escape(s)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    return escaped


def _parse_deltalog_recent(deltalog_path: Path, limit: int) -> List[str]:
    if not deltalog_path.is_file() or limit <= 0:
        return []
    merged: List[str] = []
    for line in read_text_safe(deltalog_path).splitlines():
        st = line.strip()
        if not st.startswith("|"):
            continue
        parts = [c.strip() for c in st.strip("|").split("|")]
        if len(parts) < 4:
            continue
        delta_id, change, _rationale, status = parts[0], parts[1], parts[2], parts[3]
        if not re.search(r"DELTA-\d+", delta_id, re.I):
            continue
        if "MERGED" not in status.upper():
            continue
        clean_id = delta_id.replace("`", "").strip()
        merged.append(f"`{clean_id}` {change}")
    merged.reverse()
    return merged[:limit]


def _parse_future_md(future_path: Path, max_active: int, max_done: int) -> Tuple[List[str], List[str]]:
    if not future_path.is_file():
        return [], []
    skip_sections = {"purpose", "operating rule", "last reviewed", "last reviewed & trigger"}
    section = ""
    active: List[str] = []
    completed: List[str] = []

    for line in read_text_safe(future_path).splitlines():
        h2 = re.match(r"^##\s+(.*)", line.strip())
        if h2:
            section = h2.group(1).strip().lower()
            continue
        if any(sk in section for sk in skip_sections):
            continue
        if len(line) - len(line.lstrip(" ")) >= 2:
            continue
        st = line.strip()
        m_item = re.match(r"^(?:\d+\.|\*|\-)\s+(.*)", st)
        m_h3 = re.match(r"^###\s+(.*)", st)
        if m_item:
            item = m_item.group(1).strip()
        elif m_h3 and not re.match(r"^(?:purpose|summary|notes|context|status)\b", m_h3.group(1).strip(), re.I):
            item = m_h3.group(1).strip()
        else:
            continue
        if not item or re.match(
            r"^(?:\*\*)?(?:Status|Evidence|SIGNATURE|LAST REVIEWED|LAST UPDATED|REVIEW TRIGGER|WRITTEN FOR|Governance (?:correction|note))\b",
            item,
            re.I,
        ):
            continue
        upper = item.upper()
        is_done = (
            "~~" in item
            or "COMPLETED" in upper
            or "VERIFIED LIVE" in upper
            or re.match(r"^\[x\]\s+", item, re.I) is not None
            or "STATUS: DONE" in upper
            or "(DONE" in upper
        )
        if is_done:
            completed.append(item)
        else:
            active.append(item)

    completed.reverse()
    dated_active = [a for a in active if re.search(r"\b20\d{2}-(?:1[0-2]|0[1-9])\b", a)]
    if len(active) > 10 and dated_active:
        ordered_active = list(reversed(dated_active)) + [a for a in active if a not in dated_active]
    else:
        ordered_active = active
    return ordered_active[:max_active], completed[:max_done]


def collect_csc_roadmap(site_dir: Path, csc_funcs: Tuple[Any, Any], max_open: int, max_recent: int) -> dict:
    resolve_fn, verify_fn = csc_funcs
    gov_dir: Optional[Path] = None
    lock_state = "none"
    lock_title = ""

    if resolve_fn is not None:
        try:
            repo = resolve_fn(site_dir)
            gov_dir = repo.gov_dir
            v = verify_fn(repo)
            if v.get("locked") and v.get("ok"):
                lock_state = "locked"
                lock_title = f"CSC locked ({len(v.get('verified', []))} verified)"
            elif v.get("locked"):
                lock_state = "drift"
                lock_title = "CSC lock drift detected"
            else:
                lock_state = "unlocked"
                lock_title = "CSC contract present (not locked)"
        except Exception:
            gov_dir = None

    if gov_dir is None:
        if (site_dir / "contract" / "CONTRACT.md").is_file():
            gov_dir = site_dir / "contract"
        elif (site_dir / "CONTRACT.md").is_file():
            gov_dir = site_dir
        if gov_dir is not None:
            lock_state, lock_title = _verify_locks_stdlib(gov_dir)

    if gov_dir is None:
        return {"has_csc": False, "lock_state": "none", "lock_title": "", "updated": "", "active": [], "completed": [], "plain_text": ""}

    future_path = gov_dir / "FUTURE.md"
    deltalog_path = gov_dir / "DELTALOG.md"
    active_raw, future_done_raw = _parse_future_md(future_path, max_open, max_recent)
    delta_done_raw = _parse_deltalog_recent(deltalog_path, max_recent)
    completed_raw = delta_done_raw if delta_done_raw else future_done_raw

    mtimes = [p.stat().st_mtime for p in (future_path, deltalog_path) if p.is_file()]
    updated = datetime.fromtimestamp(max(mtimes)).strftime("%Y-%m-%d") if mtimes else ""

    return {
        "has_csc": True,
        "lock_state": lock_state,
        "lock_title": lock_title,
        "updated": updated,
        "active": [_render_md_inline(x) for x in active_raw],
        "completed": [_render_md_inline(x) for x in completed_raw],
        "plain_text": " ".join(active_raw + completed_raw),
    }


def collect_projects(
    root: Path,
    match_glob: str,
    excludes: List[str],
    only_csc: bool,
    do_probe: bool,
    max_open: int,
    max_recent: int,
    config: dict,
) -> List[dict]:
    csc_funcs = _load_csc_core()
    desc_map = config.get("descriptions", {}) if isinstance(config.get("descriptions"), dict) else {}
    port_map = config.get("ports", {}) if isinstance(config.get("ports"), dict) else {}
    exclude_set = set(excludes)

    dirs = sorted(
        d
        for d in os.listdir(root)
        if not d.startswith(".")
        and d not in exclude_set
        and fnmatch.fnmatch(d, match_glob)
        and (root / d).is_dir()
    )

    items: List[dict] = []
    for name in dirs:
        sdir = root / name
        roadmap = collect_csc_roadmap(sdir, csc_funcs, max_open, max_recent)
        if only_csc and not roadmap["has_csc"]:
            continue
        stack, category = detect_stack(sdir)
        port = str(port_map.get(name, ""))
        if do_probe:
            primary_url, status_code, status_kind, status_label = probe_site(name)
        else:
            primary_url, status_code, status_kind, status_label = (f"http://{name}", None, "muted", "Local")
        desc = derive_description(name, sdir, desc_map)
        items.append(
            {
                "name": name,
                "stack": stack,
                "category": category,
                "port": port,
                "primary_url": primary_url,
                "status_code": status_code,
                "status_kind": status_kind,
                "status_label": status_label,
                "description": desc,
                "roadmap": roadmap,
            }
        )
    return items


def render_html(projects: List[dict], title: str, root: Path, scanned_at: str) -> str:
    total = len(projects)
    csc_count = sum(1 for p in projects if p["roadmap"]["has_csc"])
    locked_count = sum(1 for p in projects if p["roadmap"]["lock_state"] == "locked")
    drift_count = sum(1 for p in projects if p["roadmap"]["lock_state"] == "drift")

    cat_defs = [
        ("all", "All", total),
        ("python", "Python", sum(1 for p in projects if p["category"] == "python")),
        ("php", "PHP", sum(1 for p in projects if p["category"] == "php")),
        ("cms", "CMS", sum(1 for p in projects if p["category"] == "cms")),
        ("node", "Node / JS", sum(1 for p in projects if p["category"] == "node")),
        ("static", "Static", sum(1 for p in projects if p["category"] == "static")),
    ]
    pills_html = "\n        ".join(
        f'<button type="button" class="pill{" is-active" if k == "all" else ""}" data-filter="{k}">'
        f'<span>{html.escape(lbl)}</span><span class="pill-count">{cnt}</span></button>'
        for k, lbl, cnt in cat_defs
        if k == "all" or cnt > 0
    )

    cards_parts: List[str] = []
    rows_parts: List[str] = []
    for p in projects:
        rm = p["roadmap"]
        name_e = html.escape(p["name"])
        stack_e = html.escape(p["stack"])
        cat_e = html.escape(p["category"])
        port_e = html.escape(p["port"])
        desc_e = html.escape(p["description"])
        url_e = html.escape(p["primary_url"])
        skind_e = html.escape(p["status_kind"])
        slabel_e = html.escape(p["status_label"])
        search_blob = html.escape(
            f"{p['name']} {p['stack']} {p['port']} {p['description']} {rm['plain_text']}".lower()
        )
        port_badge = f'<span class="badge badge-port">:{port_e}</span>' if port_e else ""

        ls = rm["lock_state"]
        lt = html.escape(rm["lock_title"])
        if ls == "locked":
            csc_badge = f'<span class="badge badge-csc-locked" title="{lt}">🔒 CSC</span>'
        elif ls == "drift":
            csc_badge = f'<span class="badge badge-csc-drift" title="{lt}">⚠ CSC</span>'
        elif ls == "unlocked":
            csc_badge = f'<span class="badge badge-csc-open" title="{lt}">CSC</span>'
        else:
            csc_badge = ""

        roadmap_html = ""
        if rm["has_csc"] and (rm["active"] or rm["completed"]):
            act_lis = "".join(f"<li>{x}</li>" for x in rm["active"]) or '<li class="rm-empty">No open items</li>'
            done_lis = "".join(f"<li>{x}</li>" for x in rm["completed"]) or '<li class="rm-empty">No completed items</li>'
            upd_e = html.escape(rm["updated"])
            roadmap_html = (
                f'\n        <details class="card-roadmap">'
                f'\n          <summary class="rm-summary">'
                f'<span>📋 Roadmap · {len(rm["active"])} open · {len(rm["completed"])} recent</span>'
                f'<span class="rm-date">{upd_e}</span>'
                f'</summary>'
                f'\n          <div class="rm-body">'
                f'\n            <div><div class="rm-head rm-head-open">🎯 Priorities</div><ul class="rm-list">{act_lis}</ul></div>'
                f'\n            <div><div class="rm-head rm-head-done">✓ Recently Completed</div><ul class="rm-list rm-list-done">{done_lis}</ul></div>'
                f'\n          </div>'
                f'\n        </details>'
            )

        cards_parts.append(
            f"""      <article class="card" data-cat="{cat_e}" data-csc="{ls}" data-search="{search_blob}">
        <div class="card-top">
          <div class="site-head">
            <span class="status-dot status-{skind_e}" title="{slabel_e}"></span>
            <a class="site-link" href="{url_e}">{name_e}</a>
          </div>
          <a class="mini-link" href="{url_e}" target="_blank" rel="noopener noreferrer">↗</a>
        </div>
        <p class="card-desc">{desc_e}</p>
        <div class="card-meta">
          <span class="badge badge-cat badge-cat-{cat_e}">{stack_e}</span>
          {port_badge}
          {csc_badge}
          <span class="status-text status-text-{skind_e}">{slabel_e}</span>
        </div>{roadmap_html}
      </article>"""
        )

        rows_parts.append(
            f"""          <tr data-cat="{cat_e}" data-csc="{ls}" data-search="{search_blob}">
            <td><a class="site-link" href="{url_e}">{name_e}</a></td>
            <td><span class="badge badge-cat badge-cat-{cat_e}">{stack_e}</span></td>
            <td class="mono">{":" + port_e if port_e else "—"}</td>
            <td>{csc_badge or '<span class="muted">—</span>'}</td>
            <td class="muted">{html.escape(rm["updated"] or "—")}</td>
            <td class="muted">{desc_e}</td>
          </tr>"""
        )

    title_e = html.escape(title)
    root_e = html.escape(str(root))
    scanned_e = html.escape(scanned_at)
    cards_html = "\n".join(cards_parts)
    rows_html = "\n".join(rows_parts)

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="{HUB_MARKER}" content="0.1.0">
  <title>{title_e}</title>
  <style>
    :root {{
      --bg: #0b1020; --surface: #12192e; --surface-hover: #17203a; --surface-alt: #0f1528;
      --border: #232f4e; --border-strong: #33446e; --text: #e6ecf7; --text-muted: #94a3b8;
      --accent: #38bdf8; --live: #4ade80; --live-bg: rgba(74,222,128,0.14);
      --warn: #fbbf24; --warn-bg: rgba(251,191,36,0.14); --muted-dot: #64748b;
      --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      --sans: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    }}
    html[data-theme="light"] {{
      --bg: #f1f5f9; --surface: #ffffff; --surface-hover: #f8fafc; --surface-alt: #f1f5f9;
      --border: #cbd5e1; --border-strong: #94a3b8; --text: #0f172a; --text-muted: #475569;
      --accent: #0284c7; --live: #15803d; --live-bg: #dcfce7;
      --warn: #b45309; --warn-bg: #fef3c7; --muted-dot: #94a3b8;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: var(--sans); background: var(--bg); color: var(--text); line-height: 1.45; }}
    .wrap {{ max-width: 1320px; margin: 0 auto; padding: 1.25rem 1.25rem 2.5rem; }}
    header {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 1rem; margin-bottom: 1rem; }}
    h1 {{ margin: 0; font-size: 1.3rem; }}
    .sub {{ font-size: 0.8rem; color: var(--text-muted); font-family: var(--mono); }}
    .stats {{ display: flex; flex-wrap: wrap; gap: 0.5rem; }}
    .stat {{ background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 0.35rem 0.65rem; font-size: 0.78rem; font-family: var(--mono); }}
    .toolbar {{ display: flex; flex-wrap: wrap; align-items: center; gap: 0.6rem; margin-bottom: 1rem; }}
    .search {{ flex: 1; min-width: 220px; background: var(--surface); color: var(--text); border: 1px solid var(--border); border-radius: 8px; padding: 0.5rem 0.75rem; font-size: 0.88rem; }}
    .pills {{ display: flex; flex-wrap: wrap; gap: 0.35rem; }}
    .pill, .btn {{ cursor: pointer; background: var(--surface); color: var(--text-muted); border: 1px solid var(--border); border-radius: 999px; padding: 0.3rem 0.7rem; font-size: 0.78rem; font-weight: 600; display: inline-flex; align-items: center; gap: 0.35rem; }}
    .pill.is-active, .btn.is-active {{ border-color: var(--accent); color: var(--accent); }}
    .pill-count {{ font-family: var(--mono); font-size: 0.72rem; opacity: 0.8; }}
    .grid-view {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(310px, 1fr)); gap: 0.85rem; align-items: start; }}
    .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 11px; padding: 0.9rem 1rem; display: flex; flex-direction: column; gap: 0.5rem; }}
    .card:hover {{ background: var(--surface-hover); border-color: var(--border-strong); }}
    .card-top {{ display: flex; align-items: center; justify-content: space-between; gap: 0.5rem; }}
    .site-head {{ display: flex; align-items: center; gap: 0.45rem; min-width: 0; }}
    .site-link {{ font-family: var(--mono); font-size: 0.9rem; font-weight: 650; color: var(--text); text-decoration: none; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
    .site-link:hover {{ color: var(--accent); text-decoration: underline; }}
    .mini-link {{ font-family: var(--mono); font-size: 0.72rem; color: var(--text-muted); text-decoration: none; border: 1px solid var(--border); border-radius: 5px; padding: 0.1rem 0.35rem; }}
    .card-desc {{ margin: 0; font-size: 0.82rem; color: var(--text-muted); }}
    .card-meta {{ display: flex; flex-wrap: wrap; align-items: center; gap: 0.35rem; margin-top: auto; }}
    .badge {{ display: inline-flex; align-items: center; font-size: 0.7rem; font-weight: 650; border-radius: 6px; padding: 0.14rem 0.45rem; }}
    .badge-cat-python {{ background: rgba(56,189,248,0.14); color: #38bdf8; }}
    .badge-cat-php {{ background: rgba(167,139,250,0.16); color: #a78bfa; }}
    .badge-cat-cms {{ background: rgba(244,114,182,0.15); color: #f472b6; }}
    .badge-cat-node {{ background: rgba(74,222,128,0.15); color: #4ade80; }}
    .badge-cat-static {{ background: rgba(148,163,184,0.18); color: #cbd5e1; }}
    .badge-port {{ font-family: var(--mono); background: var(--surface-alt); border: 1px solid var(--border); color: var(--text); }}
    .badge-csc-locked {{ background: var(--live-bg); color: var(--live); border: 1px solid rgba(74,222,128,0.3); }}
    .badge-csc-drift {{ background: var(--warn-bg); color: var(--warn); border: 1px solid rgba(251,191,36,0.35); }}
    .badge-csc-open {{ background: rgba(148,163,184,0.12); color: var(--text-muted); border: 1px solid var(--border); }}
    .status-dot {{ width: 9px; height: 9px; border-radius: 50%; flex-shrink: 0; display: inline-block; }}
    .status-live {{ background: var(--live); }}
    .status-warn {{ background: var(--warn); }}
    .status-muted {{ background: var(--muted-dot); }}
    .status-text {{ margin-left: auto; font-family: var(--mono); font-size: 0.7rem; color: var(--text-muted); }}
    .status-text-live {{ color: var(--live); }}
    .status-text-warn {{ color: var(--warn); }}
    .card-roadmap {{ margin-top: 0.35rem; border-top: 1px solid var(--border); padding-top: 0.45rem; font-size: 0.78rem; }}
    .rm-summary {{ display: flex; align-items: center; justify-content: space-between; cursor: pointer; color: var(--text-muted); font-weight: 600; list-style: none; user-select: none; }}
    .rm-summary::-webkit-details-marker {{ display: none; }}
    .rm-summary:hover {{ color: var(--accent); }}
    .rm-date {{ font-family: var(--mono); font-size: 0.7rem; opacity: 0.8; }}
    .rm-body {{ display: grid; gap: 0.6rem; margin-top: 0.5rem; padding-top: 0.45rem; border-top: 1px dashed var(--border); }}
    .rm-head {{ font-size: 0.7rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; margin-bottom: 0.25rem; }}
    .rm-head-open {{ color: var(--accent); }}
    .rm-head-done {{ color: var(--live); }}
    .rm-list {{ margin: 0; padding-left: 1rem; display: flex; flex-direction: column; gap: 0.25rem; line-height: 1.35; }}
    .rm-list-done {{ color: var(--text-muted); }}
    .rm-list code {{ font-family: var(--mono); font-size: 0.7rem; background: var(--surface-alt); border: 1px solid var(--border); border-radius: 4px; padding: 0 0.25rem; }}
    .rm-empty {{ list-style: none; margin-left: -1rem; opacity: 0.65; font-style: italic; }}
    .table-wrap {{ background: var(--surface); border: 1px solid var(--border); border-radius: 11px; overflow-x: auto; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.84rem; }}
    th, td {{ text-align: left; padding: 0.55rem 0.8rem; border-bottom: 1px solid var(--border); }}
    th {{ font-size: 0.72rem; text-transform: uppercase; color: var(--text-muted); background: var(--surface-alt); }}
    .mono {{ font-family: var(--mono); }}
    .muted {{ color: var(--text-muted); }}
    .hidden {{ display: none !important; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>{title_e}</h1>
        <div class="sub">{root_e} · scanned {scanned_e}</div>
      </div>
      <div class="stats">
        <span class="stat">{total} repos</span>
        <span class="stat">{csc_count} CSC</span>
        <span class="stat" style="color:var(--live)">🔒 {locked_count} locked</span>
        <span class="stat" style="color:var(--warn)">⚠ {drift_count} drift</span>
      </div>
    </header>
    <div class="toolbar">
      <input id="search" class="search" type="search" placeholder="Search repos, stacks, or roadmap tasks…">
      <div class="pills">
        {pills_html}
      </div>
      <button type="button" class="btn is-active" id="btn-grid">Grid</button>
      <button type="button" class="btn" id="btn-table">Table</button>
      <button type="button" class="btn" id="btn-theme">Theme</button>
    </div>
    <section id="grid" class="grid-view">
{cards_html}
    </section>
    <section id="table" class="table-wrap hidden">
      <table>
        <thead><tr><th>Repo</th><th>Stack</th><th>Port</th><th>CSC</th><th>Updated</th><th>Description</th></tr></thead>
        <tbody>
{rows_html}
        </tbody>
      </table>
    </section>
  </div>
  <script>
    (function () {{
      var cat = 'all', q = '';
      var cards = document.querySelectorAll('#grid .card');
      var rows = document.querySelectorAll('#table tbody tr');
      function apply() {{
        var ql = q.trim().toLowerCase();
        [cards, rows].forEach(function (list) {{
          list.forEach(function (el) {{
            var ok = (cat === 'all' || el.dataset.cat === cat) && (!ql || el.dataset.search.indexOf(ql) !== -1);
            el.classList.toggle('hidden', !ok);
          }});
        }});
      }}
      document.querySelectorAll('.pill').forEach(function (btn) {{
        btn.addEventListener('click', function () {{
          cat = btn.dataset.filter;
          document.querySelectorAll('.pill').forEach(function (b) {{ b.classList.toggle('is-active', b === btn); }});
          apply();
        }});
      }});
      document.getElementById('search').addEventListener('input', function (e) {{ q = e.target.value || ''; apply(); }});
      document.getElementById('btn-grid').addEventListener('click', function () {{
        document.getElementById('grid').classList.remove('hidden');
        document.getElementById('table').classList.add('hidden');
        this.classList.add('is-active');
        document.getElementById('btn-table').classList.remove('is-active');
      }});
      document.getElementById('btn-table').addEventListener('click', function () {{
        document.getElementById('table').classList.remove('hidden');
        document.getElementById('grid').classList.add('hidden');
        this.classList.add('is-active');
        document.getElementById('btn-grid').classList.remove('is-active');
      }});
      document.getElementById('btn-theme').addEventListener('click', function () {{
        var cur = document.documentElement.getAttribute('data-theme') === 'light' ? 'dark' : 'light';
        document.documentElement.setAttribute('data-theme', cur);
      }});
    }})();
  </script>
</body>
</html>
"""


def write_atomic(output_path: Path, content: str) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".csc_hub_", suffix=".tmp", dir=str(output_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.chmod(tmp_name, 0o664)
        os.replace(tmp_name, output_path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a zero-manual-entry static CSC portfolio dashboard.")
    parser.add_argument("--root", default=".", help="Parent directory containing repositories")
    parser.add_argument("--output", default="", help="Output HTML file (default: <root>/csc-hub.html)")
    parser.add_argument("--match", default="*", help="Only scan directories matching glob (e.g. '*.lan')")
    parser.add_argument("--exclude", action="append", default=[], help="Skip directory name (repeatable)")
    parser.add_argument("--only-csc", action="store_true", help="Include only directories with a CSC contract")
    parser.add_argument("--max-open", type=int, default=3, help="Max open priorities per card (default: 3)")
    parser.add_argument("--max-recent", type=int, default=3, help="Max recent completed items per card (default: 3)")
    parser.add_argument("--probe", action="store_true", help="Probe local HTTP/HTTPS reachability")
    parser.add_argument("--config", default="", help="Optional JSON file with descriptions/ports/title")
    parser.add_argument("--title", default="", help="Custom dashboard title")
    parser.add_argument("--serve", action="store_true", help="Serve the generated dashboard over HTTP")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host for --serve (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8105, help="Port for --serve (default: 8105)")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    output = Path(args.output).resolve() if args.output else (root / "csc-hub.html")
    config = read_json_safe(Path(args.config).resolve()) if args.config else {}
    config = config or {}
    title = args.title or config.get("title") or f"CSC Hub — {root}"

    projects = collect_projects(
        root=root,
        match_glob=args.match,
        excludes=args.exclude,
        only_csc=args.only_csc,
        do_probe=args.probe,
        max_open=args.max_open,
        max_recent=args.max_recent,
        config=config,
    )
    scanned_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    write_atomic(output, render_html(projects, title, root, scanned_at))

    csc_n = sum(1 for p in projects if p["roadmap"]["has_csc"])
    lock_n = sum(1 for p in projects if p["roadmap"]["lock_state"] == "locked")
    drift_n = sum(1 for p in projects if p["roadmap"]["lock_state"] == "drift")
    print(f"Wrote {output} ({len(projects)} repos, {csc_n} CSC, {lock_n} locked, {drift_n} drift)")

    if args.serve:
        serve_dir = str(output.parent)
        serve_file = output.name

        class Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *h_args, **h_kwargs):
                super().__init__(*h_args, directory=serve_dir, **h_kwargs)

            def do_GET(self):
                if self.path in ("/", ""):
                    self.path = f"/{serve_file}"
                return super().do_GET()

        print(f"Serving {output} at http://{args.host}:{args.port}/")
        http.server.ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
