# `csc-hub` — Zero-Manual-Entry Portfolio Dashboard for CSC

![Contract-Style Comments CSC Project Hub](https://github.com/user-attachments/assets/dc2beaec-fd30-4238-a068-9e1ac1a8dd6b)
> ▶️ **[Introduction to CSC Hub](https://youtu.be/uXUHFbFSIvA)**


**`csc-hub`** is a standalone, zero-dependency companion tool for [**Contract-Style Comments (CSC)**](https://github.com/ajaxStardust/contract-style-comments) and [**`csc-mcp`**](https://github.com/ajaxStardust/csc-mcp).

Instead of updating Kanban cards by hand, **`csc-hub`** scans your existing repository directory for `CONTRACT.md`, `FUTURE.md`, `DELTALOG.md`, and `.csc-locks.json` files and generates a single self-contained HTML dashboard — deterministically, with zero LLM tokens and no database.

## What It Shows

- **Collapsible Roadmap Cards** — each repo starts collapsed (`3 open · 3 recent` + last updated date) so scanning dozens of projects stays fast.
- **Newest-First Recency** — reads `MERGED` rows from `DELTALOG.md` bottom-to-top (with `FUTURE.md` fallback) so recent completions stay visible.
- **Lock Status Badges** — shows `🔒 CSC` / `⚠ CSC` / `CSC` using `csc-mcp` when installed, or pure stdlib `.csc-locks.json` verification otherwise.
- **Grid & Table Views, Stack Filter Pills, Live Search, Dark/Light Theme** — all bundled into one static HTML file.

---

## Quick Start

Pick whichever runtime you already have — **Docker Compose**, **Podman**, or plain **Python 3.10+**.

### 1. Docker Compose (Recommended for Containers)

Requires Docker and the Compose plugin (`docker compose`). On Debian/Ubuntu:

```bash
sudo apt update && sudo apt install -y docker.io docker-compose-v2
```

Then build and start the dashboard:

```bash
git clone https://github.com/ajaxStardust/csc-hub.git
cd csc-hub
CSC_HUB_REPOS=/path/to/your/repos docker compose up -d --build
```

- By default it scans `/www/wwwroot` (read-only) and writes output to `./out/index.html`.
- Override paths with `CSC_HUB_REPOS` and `CSC_HUB_OUT` environment variables (or edit `docker-compose.yml`).
- It binds to `127.0.0.1:8105` by default so your repo paths and roadmaps stay private.

### 2. Podman (Daemonless Alternative to Docker)

If you prefer not to run the Docker daemon, **Podman** works as a drop-in replacement using the exact same `Dockerfile` and `docker-compose.yml`:

```bash
# Install on Debian/Ubuntu (or Fedora/RHEL via dnf)
sudo apt update && sudo apt install -y podman podman-compose

# Run with Compose
CSC_HUB_REPOS=/path/to/your/repos podman-compose up -d --build

# Or without Compose
podman build -t csc-hub .
podman run -d --name csc-hub \
  -p 127.0.0.1:8105:8105 \
  -v /path/to/your/repos:/repos:ro \
  -v ./out:/out \
  csc-hub
```

*(On SELinux hosts such as Fedora/RHEL, append `,Z` to the volume mounts: `:/repos:ro,Z` and `:/out:Z`.)*

### 3. Direct Python 3.10+ (Zero Dependencies)

No container runtime or `pip install` needed — `csc_hub.py` uses only the Python standard library:

```bash
# Generate a static HTML file
python3 csc_hub.py --root ~/projects --output ~/projects/csc-hub.html

# Generate and serve locally
python3 csc_hub.py --root ~/projects --serve --port 8105

# Serve on your LAN interface (replace with your server IP in the browser)
python3 csc_hub.py --root /www/wwwroot --serve --host 0.0.0.0 --port 8105
```

### Install as a CLI (`pip` / `pipx`)

```bash
pip install -e .
csc-hub --root ~/projects --output ./index.html
```

---

## Viewing a Remote Server Securely (SSH Tunnel)

Because the container binds to `127.0.0.1:8105` on the server, forward it to your desktop over SSH instead of exposing it publicly:

```bash
ssh -N -L 8105:127.0.0.1:8105 user@your-server
```

- `-L 8105:127.0.0.1:8105` forwards port `8105` on the server to port `8105` on your desktop.
- `-N` keeps the tunnel open without opening a remote shell.
- Open `http://127.0.0.1:8105/` in your desktop browser while the command stays running.

If you expose it through a reverse proxy, put it behind authentication since it lists repository names, paths, and roadmap notes.

### Apache Reverse Proxy

Enable `proxy` and `proxy_http` (`sudo a2enmod proxy proxy_http`), then add to your VirtualHost:

```apache
ProxyPreserveHost On
ProxyPass / http://127.0.0.1:8105/
ProxyPassReverse / http://127.0.0.1:8105/

# Recommended: basic auth gate
<Location />
    AuthType Basic
    AuthName "CSC Hub"
    AuthUserFile /etc/apache2/.htpasswd
    Require valid-user
</Location>
```

### aaPanel (Nginx / Apache)

1. In **aaPanel → Website**, add a site for your subdomain (e.g. `hub.example.com`) and issue Let's Encrypt SSL.
2. Open the site's **Reverse proxy** tab → **Add reverse proxy**.
3. Set **Target URL** to `http://127.0.0.1:8105` and **Sent Domain** to `$host`, then save.
4. Enable **Password Access** (under the site's settings) to keep the dashboard private.

*(Since `csc-hub` is a single static HTML generator with no database, it can also be served directly as a plain static file by Apache/nginx without `--serve` or a proxy — just point `--output` at your webroot and refresh on a cron.)*

---

## CLI Options

| Flag | Default | Purpose |
|---|---|---|
| `--root DIR` | `.` | Parent directory containing project repositories |
| `--output FILE` | `<root>/csc-hub.html` | Output static HTML file path (written atomically) |
| `--match GLOB` | `*` | Only include directories matching glob (e.g. `*.lan`) |
| `--exclude NAME` | *(repeatable)* | Skip directory names (e.g. `--exclude node_modules`) |
| `--only-csc` | `false` | Show only directories with a CSC contract (`contract/CONTRACT.md` or root `CONTRACT.md`) |
| `--max-open N` | `3` | Maximum open priority items per card |
| `--max-recent N` | `3` | Maximum recently completed items per card |
| `--probe` | `false` | Probe `https://<dir>` / `http://<dir>` reachability (useful for local `*.lan` vhosts) |
| `--config FILE` | *(none)* | Optional JSON file with `title`, `descriptions`, and `ports` overrides |
| `--title TEXT` | `CSC Hub — <root>` | Custom page title |
| `--serve` | `false` | Serve the generated file via Python's built-in HTTP server |
| `--host IP` | `127.0.0.1` | Bind address for `--serve` (use `0.0.0.0` for LAN access) |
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

## Shoutout

Thanks to the folks over at **HelioHost** — I couldn't be happier since switching over. Laid-back community, genuinely helpful, and nobody talks down to you.

---

## License

GPL-3.0-or-later — see [LICENSE](LICENSE).
