# zdWiki: tagged images, HTTPS and remote MCP

The deployment uses one API writer, one web container and Caddy. Markdown/raw
sources/proposals live in the `knowledge` volume; SQLite in `index` is disposable.
Images contain application code and schemas, **not your knowledge or credentials**.
The initial vault is empty. Import data explicitly; changing an image never seeds
or overwrites the vault. Only the gateway publishes ports.

## 1. Prepare credentials

From the extracted deployment bundle's root (Python 3.10+):

```sh
python deploy/manage_tokens.py --name owner --role admin --kind human
python deploy/manage_tokens.py --name codex --role write
python deploy/manage_tokens.py --name reader --role read
```

Each command writes a private `deploy/secrets/NAME.token`. The server reads only
`tokens.json` containing SHA-256 hashes. Never commit or publish this directory.
Use a different token for each client. `--rotate` replaces that identity's token;
removing a record revokes it. Requests reread the file so changes take effect
without restart. Run token-management commands serially. Back up credentials
privately. On Linux, keep `.token` files mode 0600; the server needs read access
to `tokens.json` and directory traversal (the generator sets 0644/0755).

Create `deploy/secrets/gemini_api_key` (empty if no Gemini key). If nonempty, use
mode 0600 and ownership UID 10001 so the API container can read it. The server
container runs as UID 10001; web runs as Node's non-root user.

Roles: `read` can retrieve/search/ask; `write` can ingest/compile and record loops;
`admin` additionally approves/rejects proposals, deletes objects and rebuilds the
index. Human tokens can sign in to the web UI. Agent tokens cannot impersonate
human reflection. The optional LLM-backed `ask` can incur provider costs even for
read tokens. This is personal Bearer-token authentication, **not an OAuth server**.

## 2. Configure and start

Download the `zdwiki-deployment` artifact from a successful tag workflow and
extract it. No source checkout is required on the destination server.

```sh
cp deploy/.env.example deploy/.env
# Edit deploy/.env, choose matching API_IMAGE/WEB_IMAGE from image-digests.txt.
docker compose --env-file deploy/.env -f deploy/compose.deploy.yml config --quiet
docker compose --env-file deploy/.env -f deploy/compose.deploy.yml pull
docker compose --env-file deploy/.env -f deploy/compose.deploy.yml up -d --wait
```

For private GHCR packages, first `docker login ghcr.io` using a token with
`read:packages`; use `--password-stdin` and do not put that credential in Compose.

Domain example: `SITE_ADDRESS=wiki.example.com`,
`PUBLIC_URL=https://wiki.example.com`, `ALLOWED_HOSTS=wiki.example.com`,
`COOKIE_SECURE=true`. Point DNS to the server and permit TCP 80/443 so Caddy can
obtain a public certificate. LAN/VPN example: `SITE_ADDRESS=http://:80`,
`PUBLIC_URL=http://192.168.1.10`, `ALLOWED_HOSTS=192.168.1.10`,
`COOKIE_SECURE=false`. For a nonstandard host port, include it in PUBLIC_URL;
ALLOWED_HOSTS contains hostnames/IPs without ports. Do not send tokens across
untrusted networks using plain HTTP. HTTPS by IP requires a certificate trusted
by clients and appropriate proxy configuration; do not disable TLS verification.

Open `/auth/login` and paste a **human** token to sign in. The browser uses an
HttpOnly, SameSite=Strict cookie (8 hours); production cookies require HTTPS.
In authenticated mode REST requires a Bearer token or that cookie. MCP always requires a Bearer token.
The UI and API use the same origin; images do not encode your domain.

### Optional login-free Web on a trusted network (v1.1.1)

Production defaults to `ZDWIKI_WEB_ACCESS_MODE=authenticated`. To grant everyone
who can reach this service full administrator access to the Web and its REST API,
set `ZDWIKI_WEB_ACCESS_MODE=full` in deploy/.env and recreate the API. Keep
`ZDWIKI_AUTH_REQUIRED=true`, `ZDWIKI_LOCAL_WEB_ACCESS=false` and the existing
tokens file. Older Compose files must also pass the new variable under
`services.api.environment`:

```yaml
      ZDWIKI_WEB_ACCESS_MODE: ${ZDWIKI_WEB_ACCESS_MODE:-authenticated}
```

Use the exact browser origin including the port for PUBLIC_URL. Open the root
URL directly. In full mode /auth/login redirects to the dashboard, anonymous
web actions share the human admin identity web-full, and explicit Bearer tokens
retain their own permissions. Both /mcp and /mcp/ still require a valid Bearer
token. To restore login set the mode back to authenticated and recreate the API.

Limit access at the network boundary. Anyone who can reach the Web API can
read, modify or delete data and invoke billable providers. Origin checks are
browser safeguards, not authentication. Require independent access control
before forwarding this service through an external reverse proxy. Plain HTTP
does not encrypt agent tokens. Use HTTPS for untrusted links.

## 3. MCP clients

Endpoint: `https://wiki.example.com/mcp` (also accepts `/mcp/`). Transport:
stateless Streamable HTTP using the official Python SDK 1.30.0, retained for
Python 3.10 compatibility. Existing stdio commands remain supported.

Codex configuration (set the environment variable in the process launching Codex):

```toml
[mcp_servers.zdwiki]
url = "https://wiki.example.com/mcp"
bearer_token_env_var = "ZDWIKI_MCP_TOKEN"
enabled = true
startup_timeout_sec = 30
tool_timeout_sec = 60
```

Claude Code `.mcp.json`:

```json
{"mcpServers":{"zdwiki":{"type":"http","url":"https://wiki.example.com/mcp","headers":{"Authorization":"Bearer ${ZDWIKI_MCP_TOKEN}"}}}}
```

Antigravity local `mcp_config.json` (replace the placeholder in your private config):

```json
{"mcpServers":{"zdwiki":{"serverUrl":"https://wiki.example.com/mcp","headers":{"Authorization":"Bearer YOUR_PRIVATE_TOKEN"}}}}
```

Other clients must support Streamable HTTP plus a custom Authorization header.
There is no OAuth discovery/login endpoint or legacy HTTP+SSE adapter. Native
client versions should be verified in your environment; the smoke test exercises
the official SDK handshake, discovery and tools at both URL spellings. Remote
tools reject client-selected filesystem project paths. Credentials, Host and
Origin are checked on every request. `/health` and `/ready` return minimal public
status. Readiness follows index rebuild and MCP manager startup.

## 4. GitHub build and release

Push a version tag such as `v1.1.1`. CI runs backend tests, knowledge lint,
frontend tests/build and real container/SDK smoke tests. It uploads the **tested
images** between jobs, then publishes to:

- `ghcr.io/<lowercase-owner>/zdwiki-api:v1.1.1`
- `ghcr.io/<lowercase-owner>/zdwiki-web:v1.1.1`

Both also receive `sha-<full-git-sha>` tags. The deployment artifact records their
digests. The workflow uses GITHUB_TOKEN with package-write permission only in the
publish job. Enable Actions/package publishing in repository settings; set GHCR
visibility as needed. Branch/PR builds do not publish stable versions. The current
release job builds Linux amd64; ARM64 needs its own build and runtime checks.
Publish a new version instead of retagging an old release. No automatic deployment
or changes to the destination server occur when pushing.

## 5. Backup, import, upgrade and rollback

Use Python 3.10+ from the extracted bundle root. The vault archive includes **all
files** under knowledge, including raw sources, proposals and indexes. SQLite,
usage telemetry, Compose configuration and credentials are outside this archive.
Back up the matching deployment bundle, image digests, deploy/.env, and secrets
separately in an encrypted store. The ZIP is **not encrypted**. Use restricted
storage, an encrypted off-host copy and an independently trusted SHA-256 record.
Only restore trusted archives. The manifest detects corruption, not malicious replacement.

For the initial move from the development machine, stop all writers including
stdio agents. Use a destination outside the vault on a filesystem with hard links
(e.g. local NTFS or ext4). Transfer the archive over SSH and compare the printed SHA-256.

```sh
python3 deploy/vault.py backup backups/initial.zdwiki.zip --directory knowledge
python3 deploy/vault.py verify backups/initial.zdwiki.zip
```

For a new server, prepare credentials and pull images as above. Restore **before**
the first API startup. This also works on a separate project for a restore drill.
Use an unused project name and start only its API during a drill to avoid port conflicts.

```sh
python3 deploy/vault.py restore backups/initial.zdwiki.zip --project zdwiki
docker compose -p zdwiki --env-file deploy/.env -f deploy/compose.deploy.yml up -d --wait
```

Restore verifies the archive before writing, refuses a running API or nonempty
destination, and reads back every restored file. The one-off API container writes
as UID 10001, so no recursive ownership change is needed. Allow enough /tmp tmpfs
space for the compressed archive. If interrupted, leave the partial volume offline
and retry in a fresh project. Never use down -v on a production project.
To recover locally use `restore ARCHIVE --directory EMPTY_DIRECTORY`.

For periodic backups of a **running** production project, pause other writers.
Use one maintenance job at a time. The script stops the API, streams a snapshot,
then brings the API back even if archiving fails. Schedule downtime for reindexing.
The output path must be new. Verify exit status and alert on failures.

```sh
umask 077
cd /opt/zdwiki
python3 deploy/vault.py backup "backups/$(date -u +%Y%m%dT%H%M%SZ).zdwiki.zip" --project zdwiki
```

Test restore into another project regularly. Verify /ready, web login, sample
searches, MCP and expected object counts. A successful archive check alone
does not prove that a new deployment can load the vault.

Before upgrade: save current image digests and backup data. Change both image
references, pull, then `up -d --wait`. Verify `/ready`, web login and MCP. Roll back
both images to the saved digests. If a release changes canonical schema
incompatibly, restore its pre-upgrade backup into a fresh volume as well; image
rollback alone is insufficient. This release adds token configuration and does
not rewrite existing knowledge on startup.

## Local development and verification

Local Python: install `apps/api/requirements.lock.txt`, set `ZDWIKI_TOKENS_FILE`
to the absolute hash-file path and `ZDWIKI_AUTH_REQUIRED=true`, then start the API
normally. For HTTP human-token login on loopback, set `ZDWIKI_COOKIE_SECURE=false`.
Without token configuration, remote MCP returns 404 and non-local REST rejects
anonymous requests; there is no unauthenticated network mode.

### Token-free localhost browser

Native development defaults to `ZDWIKI_LOCAL_WEB_ACCESS=true`. Open
`http://localhost:3000` (the literal hostname, not `127.0.0.1`). The browser
automatically requests an eight-hour, HttpOnly, SameSite=Strict local-owner
session directly from `http://localhost:8000/auth/local-session`. Restarting the
API invalidates these sessions; the next API request reconnects automatically.
No PAT is embedded in JavaScript or localStorage. This grants the local human
owner the full UI workflow, including writes, deletes and proposal approval.

The API checks the actual loopback peer, literal localhost Host, an allowed
localhost Origin and the absence of forwarding headers before issuing a session.
Cross-site requests and proxy bootstrap attempts are denied. Existing explicit
Bearer permissions are never upgraded. MCP accepts Bearer tokens only, even on
localhost; IP/domain access still requires authentication. Keep hosts/origins
explicit and do not enable wildcard CORS. Local API writes require an Origin.

For a different native API port, set `NEXT_PUBLIC_LOCAL_API_URL` before starting
or building the web app and add the browser origin to `ZDWIKI_ALLOWED_ORIGINS`.
The bootstrap URL must use localhost. Set `ZDWIKI_LOCAL_WEB_ACCESS=false` to
require sign-in everywhere. Container compose configurations explicitly disable
this native convenience: Docker/NAT and reverse proxies cannot establish the
host loopback identity reliably, so their gateway continues to require a token.
Do not trust arbitrary forwarded headers to enable anonymous container access.

`docker compose up -d --build --wait` at the repository root uses local code,
the existing vault and a loopback gateway on port 8080. Linux bind directories
must be writable by UID 10001. The image-only production deployment instead uses
named volumes and a fresh empty vault.

Isolated container smoke test (uses no real vault):

```sh
python deploy/manage_tokens.py --directory var/smoke-secrets --name smoke-reader --role read
docker compose -p zdwiki-smoke -f deploy/compose.smoke.yml up -d --build --wait
python deploy/smoke.py --url http://127.0.0.1:18080 --token-file var/smoke-secrets/smoke-reader.token
```

The API dependency lock targets Python 3.10. When regenerating with pip-compile
on Windows, retain `sys_platform == "win32"` on pywin32 and verify a Linux build.
Pytest/pytest-asyncio are pinned to the previously passing pair because the newer
pair failed during fixture initialization in the local verification environment.

The frontend is pinned to Next.js 15.5.29 (React 18 retained), with PostCSS and
source-map-js security fixes. Runtime npm audit passed with zero findings during
local verification; development-only audit findings remain. CI blocks publishing
on high/critical runtime audit findings. Neither this check nor authentication is
a substitute for a full security assessment of a public deployment.
