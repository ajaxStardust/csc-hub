# `csc-hub` — Zero-Manual-Entry Portfolio Dashboard for CSC

**`csc-hub`** is a standalone, zero-dependency companion tool for [**Contract-Style Comments (CSC)**](https://github.com/ajaxStardust/contract-style-comments) and [**`csc-mcp`**](https://github.com/ajaxStardust/csc-mcp).

Every Kanban board fails the same way: someone has to keep updating the cards by hand. If your repositories already keep `CONTRACT.md`, `FUTURE.md`, and `DELTALOG.md`, **`csc-hub`** scans them deterministically (zero LLM tokens, zero background RAM) and builds a single static HTML dashboard with:

- **Collapsible Roadmap Cards** — starts collapsed (`3 open · 3 recent` + last updated date) so scanning dozens of repos stays fast.
- **Bottom-to-Top Recency** — reads `MERGED` rows from `DELTALOG.md` (with `FUTURE.md` fallback) newest-first so completed lists never get stuck on old milestones.
- **SHA-256 Lock Badges** — shows `🔒 CSC` / `⚠ CSC` / `CSC` automatically when `csc-mcp` is installed (or pure stdlib `.csc-locks.json` detection when it isn't).
- **Grid + Table Views, Stack Filter Pills, Live Search, Dark/Light Theme** — all in a single self-contained HTML file.

---

## Quick Start

```bash
# Run directly with Python 3.10+ (zero third-party packages required)
python3 csc_hub.py --root ~/projects --output ~/projects/hub.html

# Optional: serve the generated dashboard locally
python3 csc_hub.py --root ~/projects --output ~/projects/hub.html --serve --port 8105

# Optional: only scan folders matching a glob pattern, with live HTTP probing
python3 csc_hub.py --root /www/wwwroot --match "*.lan" --exclude "default.lan" --probe
```

### Install as a CLI (`pipx` / `pip`)

```bash
pip install -e .
csc-hub --root ~/projects --output ./index.html
```

---

## CLI Options

| Flag | Default | Purpose |
|---|---|---|
| `--root DIR` | `.` | Parent directory containing project repositories |
| `--output FILE` | `<root>/csc-hub.html` | Output static HTML file path (written atomically) |
| `--match GLOB` | `*` | Only include directories matching glob (e.g. `*.lan`) |
| `--exclude NAME` | *(repeatable)* | Skip directory names (e.g. `--exclude node_modules`) |
| `--only-csc` | `false` | Show only directories that contain a CSC contract (`contract/CONTRACT.md` or root `CONTRACT.md`) |
| `--max-open N` | `3` | Maximum open priority items per card |
| `--max-recent N` | `3` | Maximum recently completed items per card |
| `--probe` | `false` | Probe `https://<dir>` / `http://<dir>` reachability (useful for local `*.lan` vhosts) |
| `--config FILE` | *(none)* | Optional JSON file with `descriptions` and `ports` overrides |
| `--title TEXT` | `CSC Hub — <root>` | Custom page title |
| `--serve` | `false` | Serve the generated file via Python's built-in HTTP server |
| `--port N` | `8105` | Port for `--serve` |

### Optional `csc-hub.json`

```json
{
  "title": "My Engineering Hub",
  "descriptions": {
    "billing-api": "Payments & webhook microservice"
  },
  "ports": {
    "billing-api": "8101"
  }
}
```

### Auto-Refresh via Cron (Every 15 Minutes)

```cron
*/15 * * * * /usr/bin/python3 /path/to/csc-hub/csc_hub.py --root /path/to/repos --output /path/to/webroot/index.html >/dev/null 2>&1
```

---

## Related Projects

- **[`contract-style-comments`](https://github.com/ajaxStardust/contract-style-comments)** — The Markdown governance methodology (`CONTRACT.md`, `WHY.md`, `QUICKSTART.md`, `FUTURE.md`, `DELTALOG.md`).
- **[`csc-mcp`](https://github.com/ajaxStardust/csc-mcp)** — The MCP server for locked specs, SHA-256 verification, and scoped worker context.

---

## License

GPL-3.0-or-later
