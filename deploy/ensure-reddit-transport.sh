#!/usr/bin/env bash
# Reconcile the production crawler onto cookie-backed Unbrowser fetching.
#
# Runs on EC2 from cron every few minutes. A deploy deliberately falls back to
# standard Reddit fetching when the Mac cookie solver/tunnel is unavailable so
# unrelated releases are not blocked. This script closes the recovery gap:
# once the solver socket is healthy again, it proves a real Reddit fetch works
# and recreates only the crawler container with the socket directory mounted.
#
# It never touches the API/frontend/signals/game containers, never logs cookie
# values, and leaves the crawler alone when the socket is down or the canary
# fails (with a persistent cooldown so a logged-out Chrome profile does not
# launch a browser every five minutes).

set -euo pipefail

CONTAINER="${CONTAINER:-crypto-crawler}"
NETWORK="${NETWORK:-crypto-sentiment_crypto-net}"
ENV_FILE="${ENV_FILE:-/opt/crypto-sentiment/.env}"
DATA_DIR="${DATA_DIR:-/opt/crypto-sentiment/data}"
LOGS_DIR="${LOGS_DIR:-/opt/crypto-sentiment/logs}"
RUN_DIR="${RUN_DIR:-/opt/crypto-sentiment/run}"
SOCKET_DIR="${SOCKET_DIR:-$RUN_DIR/reddit-solver}"
SOCKET="${SOCKET:-$SOCKET_DIR/reddit-cookie-solver.sock}"
CONTAINER_SOCKET_DIR="${CONTAINER_SOCKET_DIR:-/run/reddit-solver}"
CONTAINER_SOCKET="${CONTAINER_SOCKET:-$CONTAINER_SOCKET_DIR/reddit-cookie-solver.sock}"
LOCK_FILE="${LOCK_FILE:-$RUN_DIR/crawler-reconcile.lock}"
STATE_FILE="${STATE_FILE:-$LOGS_DIR/.reddit-transport-watchdog.state}"
CANARY_STATE_FILE="${CANARY_STATE_FILE:-$LOGS_DIR/.reddit-transport-watchdog.canary_failed_at}"
CANARY_COOLDOWN="${CANARY_COOLDOWN:-1800}"
CANARY_TIMEOUT="${CANARY_TIMEOUT:-180}"
EXPECTED_SOCKET_METADATA="${EXPECTED_SOCKET_METADATA:-600:$(id -u):$(id -g)}"
STATE=""
LAST_STATE=""

log() {
  printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"
}

set_state() {
  STATE="$1"
  if [ "$STATE" != "$LAST_STATE" ]; then
    log "$STATE"
    printf '%s\n' "$STATE" > "$STATE_FILE.tmp"
    mv "$STATE_FILE.tmp" "$STATE_FILE"
    LAST_STATE="$STATE"
  fi
}

mkdir -p "$RUN_DIR" "$LOGS_DIR"
if [ -f "$STATE_FILE" ]; then
  LAST_STATE="$(cat "$STATE_FILE" 2>/dev/null || true)"
fi

# Serialize with deploy/release.sh and any overlapping cron invocation.
exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  exit 0
fi

# Socket and solver liveness (cheap, no Chrome launch). Match deploy-time
# permissions so cron never overrides an intentional security fallback.
SOCKET_METADATA="$(stat -c '%a:%u:%g' "$SOCKET" 2>/dev/null || true)"
if [ ! -S "$SOCKET" ]; then
  set_state socket_unavailable
  exit 0
fi
if [ "$SOCKET_METADATA" != "$EXPECTED_SOCKET_METADATA" ]; then
  set_state unsafe_socket_metadata
  exit 0
fi
if ! curl -fsS --max-time 5 --unix-socket "$SOCKET" \
    http://localhost/healthz >/dev/null 2>&1; then
  set_state socket_unhealthy
  exit 0
fi

PREVIOUS="${CONTAINER}-watchdog-previous"
if docker inspect "$PREVIOUS" >/dev/null 2>&1; then
  if ! docker inspect "$CONTAINER" >/dev/null 2>&1; then
    # A prior cutover was interrupted after renaming the original container.
    if docker rename "$PREVIOUS" "$CONTAINER" >/dev/null 2>&1; then
      docker start "$CONTAINER" >/dev/null 2>&1 || true
      set_state restored_interrupted_cutover
    else
      set_state restore_interrupted_failed
    fi
    exit 0
  fi
  # Do not delete an unexplained recovery container; surface it instead.
  set_state stale_previous_container
  exit 1
fi

if ! docker inspect "$CONTAINER" >/dev/null 2>&1; then
  set_state crawler_missing
  exit 0
fi

CRAWLER_MODE="$(
  docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$CONTAINER" |
    sed -n 's/^REDDIT_FETCH_MODE=//p' | head -n 1
)"
CRAWLER_SOCKET="$(
  docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$CONTAINER" |
    sed -n 's/^UNBROWSER_COOKIE_SERVICE_SOCKET=//p' | head -n 1
)"
CRAWLER_MOUNTS="$(
  docker inspect --format '{{range .Mounts}}{{.Source}}=>{{.Destination}}{{"\n"}}{{end}}' "$CONTAINER"
)"

if [ "$CRAWLER_MODE" = "unbrowser" ] && \
   [ "$CRAWLER_SOCKET" = "$CONTAINER_SOCKET" ] && \
   printf '%s\n' "$CRAWLER_MOUNTS" | grep -Fxq "$SOCKET_DIR=>$CONTAINER_SOCKET_DIR"; then
  set_state configured_unbrowser
  exit 0
fi

# Persistent cooldown after a failed canary: a logged-out Chrome profile keeps
# /healthz green while /solve returns 502, and solving launches Chrome.
NOW="$(date +%s)"
if [ -f "$CANARY_STATE_FILE" ]; then
  LAST_CANARY_FAILURE="$(cat "$CANARY_STATE_FILE" 2>/dev/null || echo 0)"
  case "$LAST_CANARY_FAILURE" in
    ''|*[!0-9]*) LAST_CANARY_FAILURE=0 ;;
  esac
  if [ "$NOW" -lt $((LAST_CANARY_FAILURE + CANARY_COOLDOWN)) ]; then
    set_state canary_failed
    exit 0
  fi
fi

if [ ! -f "$ENV_FILE" ]; then
  set_state missing_env_file
  exit 1
fi

CRAWLER_IMAGE="$(docker inspect --format '{{.Image}}' "$CONTAINER")"
# Reuse the running container's exact command (e.g. --crawl-interval 360).
mapfile -t CRAWLER_CMD < <(
  docker inspect --format '{{range .Config.Cmd}}{{println .}}{{end}}' "$CONTAINER" |
    sed '/^$/d'
)
if [ "${#CRAWLER_CMD[@]}" -eq 0 ]; then
  set_state crawler_command_missing
  exit 1
fi

# Prove the solver can actually serve Reddit before stopping the live crawler.
CANARY_NAME="${CONTAINER}-canary"
docker rm -f "$CANARY_NAME" >/dev/null 2>&1 || true
CANARY_OUT="$(
  timeout "$CANARY_TIMEOUT" docker run --rm \
    --name "$CANARY_NAME" \
    --network "$NETWORK" \
    --env-file "$ENV_FILE" \
    -v "$SOCKET_DIR:$CONTAINER_SOCKET_DIR:ro" \
    -e REDDIT_FETCH_MODE=unbrowser \
    -e UNBROWSER_COOKIE_SERVICE_SOCKET="$CONTAINER_SOCKET" \
    "$CRAWLER_IMAGE" \
    uv run python -c '
import asyncio
import sys

from crypto_sentiment_crawler.crawler.fetcher import Fetcher


async def main() -> None:
    async with Fetcher(randomize_delay=False) as fetcher:
        if fetcher.reddit_transport is None:
            raise RuntimeError("Reddit Unbrowser transport was not configured")
        # A 429 on the anonymous fetch does not exercise the cookie solver, so
        # prove the solver can still mint a reddit_session cookie first.
        cookies = await asyncio.to_thread(
            fetcher.reddit_transport._request_cookies,
            "https://old.reddit.com/r/Bitcoin/new/",
        )
        if not any(c.get("name") == "reddit_session" for c in cookies):
            raise RuntimeError("Reddit cookie solver returned no reddit_session cookie")
        result = await fetcher.fetch(
            "https://old.reddit.com/r/Bitcoin/new/",
            rate_limit=1.0,
        )
    if result.status_code == 429:
        print("Reddit canary rate limited (429); treating transport as reachable")
        return
    if result.status_code != 200 or "data-timestamp" not in result.content:
        raise RuntimeError(
            f"Reddit Unbrowser canary failed (status={result.status_code})"
        )


asyncio.run(main())
' 2>&1
)" || CANARY_STATUS=$?
CANARY_STATUS="${CANARY_STATUS:-0}"
if [ "$CANARY_STATUS" -ne 0 ]; then
  docker rm -f "$CANARY_NAME" >/dev/null 2>&1 || true
  printf '%s\n' "$NOW" > "$CANARY_STATE_FILE"
  set_state canary_failed
  # Show only the last lines, and never cookie values (the canary does not print them).
  printf '%s\n' "$CANARY_OUT" | tail -n 5 >&2
  exit 0
fi
rm -f "$CANARY_STATE_FILE"

ROLLBACK_ARMED=0
ROLLBACK_RUNNING=0
rollback() {
  if [ "$ROLLBACK_RUNNING" -eq 1 ]; then
    return 0
  fi
  ROLLBACK_RUNNING=1
  log "reconcile_rollback"
  local restored=1
  # If the original was renamed, remove any replacement and restore it. If the
  # rename never completed, the original is still named $CONTAINER (stopped).
  if docker inspect "$PREVIOUS" >/dev/null 2>&1; then
    docker rm -f "$CONTAINER" >/dev/null 2>&1 || restored=0
    docker rename "$PREVIOUS" "$CONTAINER" >/dev/null 2>&1 || restored=0
  fi
  if docker inspect "$CONTAINER" >/dev/null 2>&1; then
    docker start "$CONTAINER" >/dev/null 2>&1 || restored=0
    if [ "$(docker inspect --format '{{.State.Running}}' "$CONTAINER" 2>/dev/null || echo false)" != "true" ]; then
      restored=0
    fi
  else
    restored=0
  fi
  ROLLBACK_ARMED=0
  ROLLBACK_RUNNING=0
  if [ "$restored" -eq 1 ]; then
    set_state rollback
  else
    log "rollback_failed"
    set_state rollback_failed
  fi
}

restore_on_exit() {
  local exit_code=$?
  trap - EXIT INT TERM
  if [ "$ROLLBACK_ARMED" -eq 1 ]; then
    rollback || true
  fi
  exit "$exit_code"
}
trap restore_on_exit EXIT INT TERM

ROLLBACK_ARMED=1
docker stop "$CONTAINER" >/dev/null
docker rename "$CONTAINER" "$PREVIOUS"

if ! docker run -d --name "$CONTAINER" --restart unless-stopped \
  --network "$NETWORK" \
  --env-file "$ENV_FILE" \
  -v "$DATA_DIR:/app/data" \
  -v "$LOGS_DIR:/app/logs" \
  -v "$SOCKET_DIR:$CONTAINER_SOCKET_DIR:ro" \
  -e DATABASE_PATH=/app/data/sentiment.db \
  -e PROXY_URL= \
  -e REDDIT_FETCH_MODE=unbrowser \
  -e UNBROWSER_COOKIE_SERVICE_SOCKET="$CONTAINER_SOCKET" \
  "$CRAWLER_IMAGE" "${CRAWLER_CMD[@]}" >/dev/null; then
  rollback || true
  exit 1
fi

sleep 5
STATUS="$(docker inspect --format '{{.State.Status}}' "$CONTAINER" 2>/dev/null || echo missing)"
RESTARTS="$(docker inspect --format '{{.RestartCount}}' "$CONTAINER" 2>/dev/null || echo 999)"
if [ "$STATUS" != "running" ] || [ "$RESTARTS" -ne 0 ]; then
  log "reconcile_unstable state=$STATUS restarts=$RESTARTS"
  docker logs "$CONTAINER" --tail 30 >&2 || true
  rollback || true
  exit 1
fi

ROLLBACK_ARMED=0
docker rm "$PREVIOUS" >/dev/null 2>&1 || true
set_state switched_to_unbrowser
