# Reddit Unbrowser Cookie Transport

Reddit blocks the crawler's normal HTTP client from EC2. The crawler uses
Unbrowser over direct EC2 egress for existing `old.reddit.com` listing, thread,
and comment parsing. It asks an always-on runner-host solver (Ubuntu preferred;
a Mac can be a temporary fallback) for fresh cookies only after Reddit returns
a `403` or an HTTP-200 blocked/welcome page.

The integration does not intentionally log cookie values or write them to its
database. The Unbrowser client clears its cookies on orderly shutdown, but its
behavior after a crash must be treated as runtime-dependent; use an ephemeral
crawler image filesystem and do not rely on that cleanup as a security boundary.

## Prerequisites

- Use the dedicated `reddit-crawler` **Unchained sandbox profile** below with
  its own Reddit-only account. Do not use a personal Chrome or Reddit account.
  The solver defaults to this isolated sandbox; `--use-existing-profile` is
  only for a separately reviewed dedicated profile.
- The tested minimum allowlist is `reddit_session`. It is an authenticated
  session cookie, so export it only from the dedicated crawler account. Do not
  allow `token_v2` or cookies from a personal profile.
- Run the solver and SSH forward under a supervisor (`systemd --user` on the
  Ubuntu runner; legacy `launchd` on a Mac fallback) with restart-on-failure.
  Manual terminal processes are for diagnostics only.

## Ubuntu runner setup (preferred)

Run the solver and reverse SSH tunnel on the always-on Ubuntu host rather than
a laptop. The runner needs network access to `old.reddit.com`, `python3`,
Google Chrome, `unchainedsky-cli` on `PATH`, and an SSH key to EC2. The solver
binds loopback only; EC2 reaches it through the supervised reverse tunnel.

The shared solver token is stored in a mode-0600 environment file on Ubuntu,
never in the repository or command line:

```bash
install -d -m 700 "$HOME/.config/panicradar"
# Use an editor or a secure pipe to write this one line; do not echo it to logs.
# REDDIT_COOKIE_SOLVER_TOKEN=<same token as UNBROWSER_COOKIE_SERVICE_TOKEN in EC2 .env>
chmod 600 "$HOME/.config/panicradar/reddit-solver.env"
```

The same token must be present in EC2's `/opt/crypto-sentiment/.env` as
`UNBROWSER_COOKIE_SERVICE_TOKEN`. Keep any existing contents of that file. The
deployment passes it only to the crawler and its short-lived canary container.

Create a dedicated SSH key on Ubuntu and add its public key to EC2
`ec2-user`'s `authorized_keys`, then configure the `panicradar` host alias in
`~/.ssh/config`. Verify with `ssh -o BatchMode=yes panicradar true` before
starting the tunnel service.

Install the user-systemd units from `deploy/systemd/` after the repository (or
a minimal copy with `scripts/reddit_cookie_solver.py`,
`scripts/run_reddit_cookie_tunnel.sh`, and `deploy/systemd/`) is on the runner:

```bash
REPO_PATH="$HOME/panicradar-reddit-solver"
UNIT_DIR="$HOME/.config/systemd/user"
mkdir -p "$UNIT_DIR"
python3 - "$REPO_PATH" "$UNIT_DIR" <<'PY'
from pathlib import Path
import sys

repo_path, unit_dir = map(Path, sys.argv[1:])
for name in (
    "panicradar-reddit-solver.service",
    "panicradar-reddit-tunnel.service",
):
    source = repo_path / "deploy" / "systemd" / name
    target = unit_dir / name
    target.write_text(
        source.read_text()
        .replace("__REPO_PATH__", str(repo_path))
        .replace("__HOME__", str(Path.home()))
    )
PY
systemctl --user daemon-reload
systemctl --user enable --now panicradar-reddit-solver.service
systemctl --user enable --now panicradar-reddit-tunnel.service
# Required for user services to start at boot and survive logout (may prompt
# for administrator/polkit authorization):
loginctl enable-linger "$USER"
loginctl show-user "$USER" | grep Linger=yes
```

The solver launches Chrome headlessly only when the crawler receives a Reddit
403/blocked response (or an explicit deploy/recovery canary requests cookies).
Normal authenticated fetches reuse cookies in the browser context. The solver
always appends the non-authenticated `redesign_optout=true` preference so
logged-in `old.reddit.com` pages use the legacy HTML layout the crawler parses.
The solver reads `reddit_session` from the dedicated Chrome profile at
`$HOME/.unchained/chrome_reddit-crawler`; no Reddit password is stored on the
host. Keep the `reddit-crawler` account dedicated and re-login through a
temporary display/browser if Reddit revokes the session. The session cookie is
persistent for months, but revocation can happen at any time.

Verify both user services and the remote socket after starting them:

```bash
systemctl --user status panicradar-reddit-solver.service panicradar-reddit-tunnel.service
curl -fsS http://127.0.0.1:18766/healthz
ssh panicradar 'curl --unix-socket /opt/crypto-sentiment/run/reddit-solver/reddit-cookie-solver.sock http://localhost/healthz'
```

## Legacy Mac setup (fallback/diagnostics)

The launchd templates remain for a Mac used as a temporary fallback or for
local diagnostics, but an always-on Ubuntu runner is preferred so a laptop
sleep/restart cannot break the tunnel. Do not run two reverse tunnels to the
same EC2 socket simultaneously. On a Mac, the solver and tunnel use the same
`deploy/launchd/` templates and `scripts/reddit_cookie_solver.py`; the token is
read from macOS Keychain service `panicradar-reddit-solver-token`, account
`reddit-crawler`. `scripts/check_cookie_tunnel.sh` is a manual diagnostic on
Mac (it does not launch Chrome on a timer). When moving to Ubuntu, boot out and
remove the Mac solver/tunnel/health launchd agents first.

Monitoring layers are intentionally distinct: `systemd --user` supervises
process restart, the unauthenticated tunnel/socket path is checked by the EC2
watchdog/canary, and production impact is covered by Reddit-sentiment freshness
transitions in `/api/ops/health` plus SES alerts (degraded after 1h without new
Reddit scores, critical after 6h). There is no scheduled token-authenticated
`/verify` or `/solve` probe on the Ubuntu runner; a token mismatch or expired
session is detected by real crawl failures/freshness rather than synthetic
Chrome launches.

The runtime socket lives in the dedicated EC2 directory
`/opt/crypto-sentiment/run/reddit-solver/`, and the crawler container mounts
that directory (not the socket file) read-only at `/run/reddit-solver`. sshd
recreates the socket inode on every tunnel reconnect, so a single-file bind
mount would keep pointing at a stale inode after any reconnect and silently
break cookie refresh until the container was restarted. Do not create a TCP
bridge or set `UNBROWSER_COOKIE_SERVICE_URL` in production.

On EC2, `deploy/ensure-reddit-transport.sh` runs from cron every five minutes
to restore Unbrowser fetching once the socket canary passes again, and
`deploy/alert-pipeline-health.sh` emails on `/api/ops/health` transitions
(including stale Reddit sentiment / missing panic-score data). The tunnel
entrypoint ensures its fixed EC2 socket directory exists and removes only the
fixed stale socket before each supervised reconnect, so a prior unclean SSH
exit does not block recovery.

## Verification

On EC2, verify socket reachability without requesting cookies:

```bash
curl --unix-socket /opt/crypto-sentiment/run/reddit-solver/reddit-cookie-solver.sock \
  http://localhost/healthz
stat -c '%a:%U:%G' /opt/crypto-sentiment/run/reddit-solver/reddit-cookie-solver.sock
```

The expected metadata is mode `600` and the deployment SSH user's owner/group.

Verify the socket from the crawler's point of view as well, since that is the
path that can go stale after a tunnel reconnect:

```bash
docker exec crypto-crawler \
  python3 -c 'import socket; s=socket.socket(socket.AF_UNIX); s.connect("/run/reddit-solver/reddit-cookie-solver.sock"); print("ok")'
```

`scripts/check_cookie_tunnel.sh` is a Mac diagnostic that runs both probes,
plus a token-authenticated container probe (`/verify`), a keychain-to-running-
solver token check (manual runs only: a cron session cannot read the login
keychain), and launchd restart-churn detection. It is not needed on the Ubuntu
runner, where `systemd --user` supervises restart-on-failure and the EC2
cron/watchdog + freshness alerts cover outages. The release workflow verifies
the socket, token-authenticated cookie solver, and a crawlable `old.reddit.com`
listing before enabling Unbrowser for the new crawler. The host remains on
direct EC2 networking; WireGuard is not required.

If the solver is unavailable or canary fails, deployment continues with standard
Reddit fetching so unrelated API, frontend, and security releases remain
available. Reddit collection will be degraded until the supervised solver and
forward are restored.

## Failure behavior

- `403` or an HTTP-200 blocked/welcome page: crawler requests one cookie
  refresh, retries once, then opens a ten-minute refresh circuit breaker if
  Reddit remains unusable.
- `429`: crawler does **not** invoke the solver and observes a bounded cooldown.
- Private, banned, or quarantined subreddits: the transport classifies the
  subreddit-level denial page (for example `<title>CryptoTech: private</title>`)
  separately from the datacenter block page. These are not cookie problems, so
  the crawler does not treat them as refresh failures, and source discovery
  rejects such candidates instead of re-probing them on every discovery run.
- Solver/tunnel outage: only Reddit collection degrades; no cookie values are
  logged and unrelated services continue running.
