#!/usr/bin/env bash
# Run the fail-closed production cutover after the release tag is checked out.

set -euo pipefail

for required_name in \
  RELEASE_TAG RELEASE_IMAGE_TAG REGISTRY IMAGE_PREFIX GHCR_ACTOR GHCR_TOKEN \
  TELEGRAM_BOT_TOKEN; do
  if [ -z "${!required_name:-}" ]; then
    echo "ERROR: Required deployment variable is empty: $required_name"
    exit 1
  fi
done

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$REPO_ROOT"

echo "========== DEPLOYMENT START: $RELEASE_TAG =========="

# Ensure persistent directories exist.
sudo mkdir -p \
  /opt/crypto-sentiment/data \
  /opt/crypto-sentiment/backups \
  /opt/crypto-sentiment/logs \
  /opt/crypto-sentiment/run \
  /opt/crypto-sentiment/run/reddit-solver \
  /opt/crypto-sentiment/scripts \
  /opt/crypto-sentiment/portfolio/inputs \
  /opt/crypto-sentiment/portfolio/data \
  /opt/crypto-sentiment/portfolio/checkpoint \
  /opt/crypto-sentiment/portfolio/prices \
  /opt/crypto-sentiment/portfolio/backups
sudo chown -R ec2-user:ec2-user /opt/crypto-sentiment

# Serialize with deploy/ensure-reddit-transport.sh, which may reconcile the
# crawler container from cron when the Reddit solver recovers.
CRAWLER_RECONCILE_LOCK="${CRAWLER_RECONCILE_LOCK:-/opt/crypto-sentiment/run/crawler-reconcile.lock}"
exec 9>"$CRAWLER_RECONCILE_LOCK"
if ! flock -n 9; then
  echo "ERROR: Another deployment or Reddit transport reconciliation is running"
  exit 1
fi

if [ ! -f /opt/crypto-sentiment/.env ]; then
  echo "ERROR: /opt/crypto-sentiment/.env is required for production"
  exit 1
fi
CRAWLER_ENV_ARGS=(--env-file /opt/crypto-sentiment/.env)

# Existing production data is mandatory. Never bootstrap an empty database or
# repository state during a release deployment.
if [ ! -s /opt/crypto-sentiment/data/sentiment.db ]; then
  echo "ERROR: Production database is missing or empty"
  exit 1
fi
if [ ! -s /opt/crypto-sentiment/data/orchestrator_state.json ]; then
  echo "ERROR: Production orchestrator state is missing or empty"
  exit 1
fi

TRENDING_SCOUT_IMAGE="${TRENDING_SCOUT_IMAGE:-panicradar-trending-scout:latest}"
TRENDING_SCOUT_PIN_NAME="${TRENDING_SCOUT_PIN_NAME:-panicradar-trending-scout-image-pin}"
TRENDING_SCOUT_PIN_NEXT_NAME="${TRENDING_SCOUT_PIN_NAME}-next"
TRENDING_SCOUT_IMAGE_ID=""

# The scout runs from root's hourly cron and is not built by this release. Pin
# the exact image ID used by its mutable tag before broad Docker cleanup so an
# unrelated application release cannot remove the scheduler's local image.
refresh_trending_scout_pin() {
  if ! docker image inspect "$TRENDING_SCOUT_IMAGE" >/dev/null 2>&1; then
    echo "ERROR: Required trending scout image is missing: $TRENDING_SCOUT_IMAGE"
    echo "Restore the image before deploying; proceeding would leave hourly trends stale."
    exit 1
  fi

  TRENDING_SCOUT_IMAGE_ID=$(docker image inspect --format '{{.Id}}' "$TRENDING_SCOUT_IMAGE")

  # Create and verify the replacement first so the current image stays
  # protected even while an obsolete pin is replaced.
  docker rm -f "$TRENDING_SCOUT_PIN_NEXT_NAME" >/dev/null 2>&1 || true
  docker run -d --name "$TRENDING_SCOUT_PIN_NEXT_NAME" --restart unless-stopped \
    --memory 8m --cpus 0.01 \
    --entrypoint /bin/sh "$TRENDING_SCOUT_IMAGE_ID" \
    -c 'while :; do sleep 3600; done' >/dev/null

  if ! docker inspect "$TRENDING_SCOUT_PIN_NEXT_NAME" >/dev/null 2>&1; then
    echo "ERROR: Replacement trending scout pin container was not created"
    exit 1
  fi
  PINNED_NEXT_IMAGE_ID=$(docker inspect --format '{{.Image}}' "$TRENDING_SCOUT_PIN_NEXT_NAME")
  PINNED_NEXT_RUNNING=$(docker inspect --format '{{.State.Running}}' "$TRENDING_SCOUT_PIN_NEXT_NAME")
  if [ "$PINNED_NEXT_IMAGE_ID" != "$TRENDING_SCOUT_IMAGE_ID" ] || \
     [ "$PINNED_NEXT_RUNNING" != "true" ]; then
    docker rm -f "$TRENDING_SCOUT_PIN_NEXT_NAME" >/dev/null 2>&1 || true
    echo "ERROR: Replacement trending scout pin is not running on the expected image ID"
    exit 1
  fi

  docker rm -f "$TRENDING_SCOUT_PIN_NAME" >/dev/null 2>&1 || true
  docker rename "$TRENDING_SCOUT_PIN_NEXT_NAME" "$TRENDING_SCOUT_PIN_NAME"
  echo "Pinned trending scout image: $TRENDING_SCOUT_IMAGE_ID"
}

assert_trending_scout_pin() {
  if ! docker inspect "$TRENDING_SCOUT_PIN_NAME" >/dev/null 2>&1; then
    echo "ERROR: Trending scout pin container is missing: $TRENDING_SCOUT_PIN_NAME"
    exit 1
  fi
  PINNED_SCOUT_IMAGE_ID=$(docker inspect --format '{{.Image}}' "$TRENDING_SCOUT_PIN_NAME")
  PINNED_SCOUT_RUNNING=$(docker inspect --format '{{.State.Running}}' "$TRENDING_SCOUT_PIN_NAME")
  if [ "$PINNED_SCOUT_IMAGE_ID" != "$TRENDING_SCOUT_IMAGE_ID" ] || \
     [ "$PINNED_SCOUT_RUNNING" != "true" ]; then
    echo "ERROR: Trending scout pin no longer protects the scheduled image"
    exit 1
  fi
}

restore_trending_scout_tag() {
  # Docker prune can remove a mutable tag even while the pin retains its image
  # ID. Recreate the cron's tag from that protected immutable reference.
  assert_trending_scout_pin
  docker tag "$TRENDING_SCOUT_IMAGE_ID" "$TRENDING_SCOUT_IMAGE"
}

verify_trending_scout_pin() {
  assert_trending_scout_pin
  if ! docker image inspect "$TRENDING_SCOUT_IMAGE" >/dev/null 2>&1; then
    echo "ERROR: Trending scout image was not restored after cleanup: $TRENDING_SCOUT_IMAGE"
    exit 1
  fi

  CURRENT_SCOUT_IMAGE_ID=$(docker image inspect --format '{{.Id}}' "$TRENDING_SCOUT_IMAGE")
  if [ "$CURRENT_SCOUT_IMAGE_ID" != "$TRENDING_SCOUT_IMAGE_ID" ]; then
    echo "ERROR: Trending scout tag does not resolve to the protected image"
    exit 1
  fi
}

# ========== DISK SPACE CHECK & CLEANUP ==========
echo "Pre-cleanup disk usage:"
df -h /
refresh_trending_scout_pin
docker system prune -af || true
docker builder prune -af || true
restore_trending_scout_tag
verify_trending_scout_pin

echo "Post-cleanup disk usage:"
AVAIL_KB=$(df -kP / | awk 'NR == 2 {print $4}')
df -h /
case "$AVAIL_KB" in
  ''|*[!0-9]*)
    echo "ERROR: Could not determine available disk space"
    exit 1
    ;;
esac
disk_reclaim() {
  echo "Disk space is below 16GB (${AVAIL_KB}KB); reclaiming safe OS/app caches and old local backups..."
  du -sh /opt/crypto-sentiment/backups /opt/crypto-sentiment/logs /opt/crypto-sentiment/data 2>/dev/null || true
  sudo journalctl --vacuum-time=3d >/dev/null 2>&1 || true
  sudo apt-get clean >/dev/null 2>&1 || true
  sudo find /var/log -type f -name '*.gz' -mtime +7 -delete 2>/dev/null || true
  find /opt/crypto-sentiment/logs -type f -mtime +14 -delete 2>/dev/null || true
  prune_backups() {
    local pattern="$1" keep="$2"
    mapfile -t old < <(
      find /opt/crypto-sentiment/backups -maxdepth 1 -type f -name "$pattern" \
        -printf '%T@ %p\n' 2>/dev/null | sort -nr | tail -n +$((keep + 1)) | cut -d' ' -f2-
    )
    if [ "${#old[@]}" -gt 0 ]; then
      rm -f -- "${old[@]}"
    fi
  }
  # Keep the newest two predeploy backups and newest three daily/state backups;
  # a deploy burst can create many large predeploy copies on the small root disk.
  prune_backups 'sentiment_predeploy_*.db' 2
  prune_backups 'orchestrator_state_predeploy_*.json' 2
  prune_backups 'discovery_state_predeploy_*.json' 2
  prune_backups 'sentiment_daily_*.db' 3
  prune_backups 'orchestrator_state_*.json' 3
  prune_backups 'discovery_state_*.json' 3
  AVAIL_KB=$(df -kP / | awk 'NR == 2 {print $4}')
  df -h /
}
if [ "$AVAIL_KB" -lt 16000000 ]; then
  disk_reclaim
fi
if [ "$AVAIL_KB" -lt 8000000 ]; then
  echo "Still below 8GB; pruning older app logs (>1 day) as a final emergency reclaim..."
  find /opt/crypto-sentiment/logs -type f -mtime +1 -delete 2>/dev/null || true
  AVAIL_KB=$(df -kP / | awk 'NR == 2 {print $4}')
  df -h /
fi
if [ "$AVAIL_KB" -lt 8000000 ]; then
  echo "ERROR: Insufficient disk space. Need 8GB, have ${AVAIL_KB}KB"
  exit 1
fi
echo "Disk space OK: ${AVAIL_KB}KB available"

# ========== DOCKER LOGIN & PULL ==========
printf '%s' "$GHCR_TOKEN" | \
  docker login "$REGISTRY" -u "$GHCR_ACTOR" --password-stdin

REMOTE_IMAGE="$REGISTRY/$IMAGE_PREFIX"
echo "Pulling immutable release images ($RELEASE_IMAGE_TAG)..."
for component in crawler api frontend game-server; do
  local_image="crypto-sentiment-$component"
  remote_image="$REMOTE_IMAGE-$component:$RELEASE_IMAGE_TAG"
  # `latest` advances only after a verified deployment, so it remains the
  # known-good image even if a candidate pull or cutover fails.
  if docker image inspect "$local_image:latest" >/dev/null 2>&1; then
    docker tag "$local_image:latest" "$local_image:previous"
  fi
  docker pull "$remote_image"
  docker tag "$remote_image" "$local_image:current"
  docker image rm "$remote_image" >/dev/null || true
done

docker network create --subnet=172.18.0.0/16 \
  crypto-sentiment_crypto-net 2>/dev/null || echo "Network already exists"

# Prove the candidate can make a real uncached OpenRouter request before
# replacing healthy production services.
echo "Checking candidate OpenRouter embedding access..."
docker run --rm \
  --network crypto-sentiment_crypto-net \
  "${CRAWLER_ENV_ARGS[@]}" \
  crypto-sentiment-crawler:current \
  uv run python -m crypto_sentiment_crawler.maintenance.deployment_checks \
    openrouter \
    --expected-model qwen/qwen3-embedding-8b \
    --expected-dimensions 4096
echo "Candidate OpenRouter canary passed."

if grep -Eq '^[[:space:]]*JEV_SENTIMENT_ENABLED[[:space:]]*=[[:space:]]*(true|1|yes)[[:space:]]*$' /opt/crypto-sentiment/.env; then
  echo "Checking candidate TypeSafe Jev Decisions API access..."
  docker run --rm \
    --network crypto-sentiment_crypto-net \
    "${CRAWLER_ENV_ARGS[@]}" \
    crypto-sentiment-crawler:current \
    uv run python -m crypto_sentiment_crawler.maintenance.deployment_checks \
      jev \
      --expected-prefix typesafe/jev
  echo "Candidate Jev canary passed."
fi

# A solver outage degrades only Reddit collection. It must not block unrelated
# API, frontend, or security releases.
#
# The socket lives in its own directory and the *directory* (not the socket
# file) is bind-mounted into the crawler. sshd recreates the socket inode on
# every tunnel reconnect (StreamLocalBindUnlink), so a single-file bind mount
# would keep pointing at a stale inode after any reconnect and silently break
# cookie refresh until the container was restarted.
REDDIT_SOCKET_DIR=/opt/crypto-sentiment/run/reddit-solver
REDDIT_SOCKET="$REDDIT_SOCKET_DIR/reddit-cookie-solver.sock"
REDDIT_CONTAINER_DIR=/run/reddit-solver
REDDIT_CONTAINER_SOCKET="$REDDIT_CONTAINER_DIR/reddit-cookie-solver.sock"
REDDIT_CRAWLER_ARGS=(
  -e REDDIT_FETCH_MODE=standard
  -e UNBROWSER_COOKIE_SERVICE_SOCKET=
  -e UNBROWSER_COOKIE_SERVICE_TOKEN=
)
EXPECTED_SOCKET_METADATA="600:$(id -u):$(id -g)"
SOCKET_METADATA=$(stat -c '%a:%u:%g' "$REDDIT_SOCKET" 2>/dev/null || true)

if [ -S "$REDDIT_SOCKET" ] && \
   [ "$SOCKET_METADATA" = "$EXPECTED_SOCKET_METADATA" ]; then
  echo "Checking cookie-backed Unbrowser Reddit access..."
  if docker run --rm \
    --network crypto-sentiment_crypto-net \
    "${CRAWLER_ENV_ARGS[@]}" \
    -v "$REDDIT_SOCKET_DIR":"$REDDIT_CONTAINER_DIR":ro \
    -e REDDIT_FETCH_MODE=unbrowser \
    -e UNBROWSER_COOKIE_SERVICE_SOCKET="$REDDIT_CONTAINER_SOCKET" \
    crypto-sentiment-crawler:current \
    uv run python -c '
import asyncio
import sys

from crypto_sentiment_crawler.crawler.fetcher import Fetcher


async def main() -> None:
    async with Fetcher(randomize_delay=False) as fetcher:
        if fetcher.reddit_transport is None:
            raise RuntimeError("Reddit Unbrowser transport was not configured")
        cookies = await asyncio.to_thread(
            fetcher.reddit_transport._request_cookies,
            "https://old.reddit.com/r/Bitcoin/new/",
        )
        if not cookies:
            raise RuntimeError("Reddit cookie solver returned no cookies")
        result = await fetcher.fetch(
            "https://old.reddit.com/r/Bitcoin/new/",
            rate_limit=1.0,
        )
    if result.status_code == 429:
        # The canary runs while the previous crawler is still consuming the
        # same IP budget, so a 429 only proves the limiter is active. The
        # crawler honours x-ratelimit-reset itself; falling back to standard
        # fetching would be strictly worse (datacenter IPs are blocked).
        print(
            "Reddit canary rate limited (429); transport reachable, "
            "keeping Unbrowser mode.",
            file=sys.stderr,
        )
        return
    if result.status_code != 200 or "data-timestamp" not in result.content:
        raise RuntimeError(
            f"Reddit Unbrowser canary failed (status={result.status_code})"
        )


asyncio.run(main())
'; then
    REDDIT_CRAWLER_ARGS=(
      -v "$REDDIT_SOCKET_DIR:$REDDIT_CONTAINER_DIR:ro"
      -e REDDIT_FETCH_MODE=unbrowser
      -e UNBROWSER_COOKIE_SERVICE_SOCKET="$REDDIT_CONTAINER_SOCKET"
    )
    echo "Reddit Unbrowser canary passed."
  else
    echo "WARNING: Reddit Unbrowser canary failed; using standard fetching."
  fi
else
  echo "WARNING: Reddit solver socket unavailable or unsafe ($SOCKET_METADATA; expected $EXPECTED_SOCKET_METADATA); using standard fetching."
fi

# ========== COHERENT PRE-DEPLOYMENT BACKUP ==========
# Retry if a live belief publication advances between the SQLite snapshot and
# the matching JSON state copy.
BACKUP_SUFFIX=$(date -u +%Y%m%dT%H%M%SZ)
BACKUP_NAME="sentiment_predeploy_${BACKUP_SUFFIX}.db"
STATE_BACKUP_NAME="orchestrator_state_predeploy_${BACKUP_SUFFIX}.json"
BACKUP_PATH="/opt/crypto-sentiment/backups/$BACKUP_NAME"
STATE_BACKUP_PATH="/opt/crypto-sentiment/backups/$STATE_BACKUP_NAME"
BACKUP_READY=0
for attempt in $(seq 1 5); do
  rm -f "$BACKUP_PATH" "$STATE_BACKUP_PATH"
  docker run --rm \
    -v /opt/crypto-sentiment/data:/app/data:ro \
    -v /opt/crypto-sentiment/backups:/app/backups \
    crypto-sentiment-api:current \
    python -m crypto_sentiment_crawler.maintenance.deployment_checks \
      backup /app/data/sentiment.db "/app/backups/$BACKUP_NAME"
  cp /opt/crypto-sentiment/data/orchestrator_state.json "$STATE_BACKUP_PATH"
  if docker run --rm \
    -v /opt/crypto-sentiment/backups:/app/backups:ro \
    crypto-sentiment-api:current \
    python -m crypto_sentiment_crawler.maintenance.deployment_checks \
      publication \
      --db "/app/backups/$BACKUP_NAME" \
      --state "/app/backups/$STATE_BACKUP_NAME"; then
    BACKUP_READY=1
    break
  fi
  echo "Backup pair changed during snapshot; retrying ($attempt/5)..."
  sleep 1
done
if [ "$BACKUP_READY" -ne 1 ]; then
  echo "ERROR: Could not create a coherent database/state backup"
  rm -f "$BACKUP_PATH" "$STATE_BACKUP_PATH"
  exit 1
fi
sha256sum "$BACKUP_PATH" "$STATE_BACKUP_PATH"

if [ -f /opt/crypto-sentiment/data/discovery_state.json ]; then
  DISCOVERY_BACKUP_PATH="/opt/crypto-sentiment/backups/discovery_state_predeploy_${BACKUP_SUFFIX}.json"
  DISCOVERY_BACKUP_READY=0
  for attempt in $(seq 1 3); do
    cp /opt/crypto-sentiment/data/discovery_state.json "$DISCOVERY_BACKUP_PATH"
    if python3 -m json.tool "$DISCOVERY_BACKUP_PATH" >/dev/null 2>&1; then
      DISCOVERY_BACKUP_READY=1
      break
    fi
    rm -f "$DISCOVERY_BACKUP_PATH"
    sleep 1
  done
  if [ "$DISCOVERY_BACKUP_READY" -ne 1 ]; then
    echo "ERROR: Could not create a valid discovery-state backup"
    exit 1
  fi
  sha256sum "$DISCOVERY_BACKUP_PATH"
fi
echo "Created and verified pre-deploy recovery set: $BACKUP_SUFFIX"
# shellcheck disable=SC2012
ls -t /opt/crypto-sentiment/backups/sentiment_predeploy_*.db \
  2>/dev/null | tail -n +15 | xargs -r rm || true
# shellcheck disable=SC2012
ls -t /opt/crypto-sentiment/backups/orchestrator_state_predeploy_*.json \
  2>/dev/null | tail -n +15 | xargs -r rm || true
# shellcheck disable=SC2012
ls -t /opt/crypto-sentiment/backups/discovery_state_predeploy_*.json \
  2>/dev/null | tail -n +15 | xargs -r rm || true

# ========== SYNC CONFIG FILES ==========
mkdir -p /opt/crypto-sentiment/dashboard-frontend
cp dashboard-frontend/blocklist.conf \
  /opt/crypto-sentiment/dashboard-frontend/blocklist.conf

# ========== PREPARE AUTOMATIC ROLLBACK ==========
SERVICES="crypto-crawler crypto-api crypto-frontend crypto-signals crypto-game-server"
RESTORE_ORDER="crypto-api crypto-game-server crypto-frontend crypto-crawler crypto-signals crypto-belief-auto"
PREVIOUS_SERVICES=""
for service in $SERVICES; do
  if docker inspect "$service-previous" >/dev/null 2>&1; then
    echo "ERROR: Stale rollback container exists: $service-previous"
    exit 1
  fi
  if ! docker inspect "$service" >/dev/null 2>&1; then
    echo "ERROR: Cannot deploy safely without rollback container $service"
    exit 1
  fi
  PREVIOUS_STATE=$(docker inspect --format '{{.State.Status}}' "$service")
  if [ "$PREVIOUS_STATE" != "running" ]; then
    echo "ERROR: Existing rollback container $service is not running ($PREVIOUS_STATE)"
    exit 1
  fi
  PREVIOUS_SERVICES="$PREVIOUS_SERVICES $service"
done
if docker inspect crypto-belief-auto-previous >/dev/null 2>&1; then
  echo "ERROR: Stale rollback container exists: crypto-belief-auto-previous"
  exit 1
fi
if docker inspect crypto-belief-auto >/dev/null 2>&1; then
  LEGACY_STATE=$(docker inspect --format '{{.State.Status}}' crypto-belief-auto)
  if [ "$LEGACY_STATE" = "running" ]; then
    PREVIOUS_SERVICES="$PREVIOUS_SERVICES crypto-belief-auto"
  fi
fi

ROLLBACK_ACTIVE=1
NEW_CONTAINERS_STARTED=0
rollback_on_exit() {
  exit_code=$?
  if [ "$exit_code" -eq 0 ] || [ "$ROLLBACK_ACTIVE" -ne 1 ]; then
    return "$exit_code"
  fi

  echo "Deployment failed; restoring previous containers..."
  ROLLBACK_ACTIVE=0
  trap - EXIT INT TERM
  set +e
  ROLLBACK_FAILED=0
  if [ "$NEW_CONTAINERS_STARTED" -eq 1 ]; then
    for service in $SERVICES; do
      if docker inspect "$service" >/dev/null 2>&1; then
        docker rm -f "$service" >/dev/null 2>&1 || ROLLBACK_FAILED=1
      fi
    done
  fi
  for service in $RESTORE_ORDER; do
    if docker inspect "$service-previous" >/dev/null 2>&1; then
      if ! docker rename "$service-previous" "$service"; then
        echo "ROLLBACK ERROR: Could not rename $service-previous"
        ROLLBACK_FAILED=1
        continue
      fi
      if ! docker start "$service"; then
        echo "ROLLBACK ERROR: Could not start $service"
        ROLLBACK_FAILED=1
      fi
    else
      case " $PREVIOUS_SERVICES " in
        *" $service "*)
          if ! docker start "$service"; then
            echo "ROLLBACK ERROR: Could not restart $service"
            ROLLBACK_FAILED=1
          fi
          ;;
      esac
    fi
  done
  sleep 5
  for service in $PREVIOUS_SERVICES; do
    RESTORED_STATE=$(
      docker inspect --format '{{.State.Status}}' "$service" 2>/dev/null || \
        echo "missing"
    )
    if [ "$RESTORED_STATE" != "running" ]; then
      echo "ROLLBACK ERROR: $service is not running after restore ($RESTORED_STATE)"
      ROLLBACK_FAILED=1
    fi
  done
  if [ "$ROLLBACK_FAILED" -ne 0 ]; then
    echo "CRITICAL: Automatic rollback was incomplete; operator action required"
    docker ps -a
  else
    echo "Previous service set restored."
  fi
  return "$exit_code"
}
trap 'rollback_on_exit' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "Stopping old containers..."
for service in $PREVIOUS_SERVICES; do
  docker stop "$service"
  docker rename "$service" "$service-previous"
done

HEARTBEAT_WATERMARK_JSON=$(docker run --rm \
  -v /opt/crypto-sentiment/data:/app/data:ro \
  crypto-sentiment-api:current \
  python -m crypto_sentiment_crawler.maintenance.deployment_checks \
    heartbeat-watermark --db /app/data/sentiment.db)
HEARTBEAT_WATERMARK=$(printf '%s' "$HEARTBEAT_WATERMARK_JSON" | \
  python3 -c 'import json, sys; print(json.load(sys.stdin)["heartbeat_id"])')
case "$HEARTBEAT_WATERMARK" in
  ''|*[!0-9]*)
    echo "ERROR: Invalid heartbeat watermark"
    exit 1
    ;;
esac
CANDIDATE_STARTED_AT=$(date -u +%Y-%m-%dT%H:%M:%SZ)
echo "Candidate heartbeat watermark: $HEARTBEAT_WATERMARK"
NEW_CONTAINERS_STARTED=1

# ========== START SERVICES ==========
echo "Starting API..."
docker run -d --name crypto-api --restart unless-stopped \
  -p 8000:8000 \
  --network crypto-sentiment_crypto-net \
  --network-alias api \
  -v /opt/crypto-sentiment/data:/app/data \
  -v /opt/crypto-sentiment/logs:/app/logs \
  -v /opt/crypto-sentiment/portfolio:/app/portfolio:ro \
  -e DATABASE_PATH=/app/data/sentiment.db \
  -e PANICRADAR_FORWARD_LEDGER_PATH=/app/portfolio/forward.sqlite \
  -e PANICRADAR_M2_STORE_PATH=/app/portfolio/m2.sqlite \
  crypto-sentiment-api:current

echo "Waiting for API to be healthy..."
for i in $(seq 1 30); do
  if curl -sf http://localhost:8000/health >/dev/null 2>&1; then
    echo "API is healthy!"
    break
  fi
  if [ "$i" -eq 30 ]; then
    echo "ERROR: API failed to become healthy"
    docker logs crypto-api --tail 50
    exit 1
  fi
  sleep 2
done

echo "Starting game server..."
docker run -d --name crypto-game-server --restart unless-stopped \
  --network crypto-sentiment_crypto-net \
  --network-alias game-server \
  --cpus 0.5 \
  --memory 256m \
  --pids-limit 50 \
  -e NODE_ENV=production \
  -e ALLOWED_ORIGINS=https://panicradar.ai,https://www.panicradar.ai \
  crypto-sentiment-game-server:current

echo "Waiting for game server to be healthy..."
for i in $(seq 1 15); do
  GAME_HEALTH=$(
    docker inspect --format '{{.State.Health.Status}}' \
      crypto-game-server 2>/dev/null || echo "missing"
  )
  if [ "$GAME_HEALTH" = "healthy" ]; then
    echo "Game server is healthy!"
    break
  fi
  if [ "$i" -eq 15 ]; then
    echo "ERROR: Game server health check failed (status: $GAME_HEALTH)"
    docker logs crypto-game-server --tail 50
    exit 1
  fi
  sleep 2
done

echo "Starting frontend..."
docker run -d --name crypto-frontend --restart unless-stopped \
  -p 80:80 -p 443:443 \
  --network crypto-sentiment_crypto-net \
  -v /etc/letsencrypt:/etc/letsencrypt:ro \
  -v /opt/crypto-sentiment/logs:/var/log/nginx \
  -v /opt/crypto-sentiment/dashboard-frontend/blocklist.conf:/etc/nginx/conf.d/blocklist.conf:ro \
  crypto-sentiment-frontend:current

echo "Starting crawler..."
# 360s + REDDIT_MAX_THREAD_FETCHES keeps Reddit HTML fetches inside the
# ~100 units / 10 minute session budget (1 listing + a few thread pages).
docker run -d --name crypto-crawler --restart unless-stopped \
  --network crypto-sentiment_crypto-net \
  "${CRAWLER_ENV_ARGS[@]}" \
  -v /opt/crypto-sentiment/data:/app/data \
  -v /opt/crypto-sentiment/logs:/app/logs \
  -e DATABASE_PATH=/app/data/sentiment.db \
  -e PROXY_URL= \
  "${REDDIT_CRAWLER_ARGS[@]}" \
  crypto-sentiment-crawler:current \
  uv run crawler background --crawl-interval 360

echo "Starting signals bot..."
docker run -d --name crypto-signals --restart unless-stopped \
  --network crypto-sentiment_crypto-net \
  -v /opt/crypto-sentiment/data:/app/data \
  -v /opt/crypto-sentiment/logs:/app/logs \
  -e TELEGRAM_BOT_TOKEN \
  -e DB_PATH=/app/data/sentiment.db \
  -e SIGNAL_CHECK_INTERVAL=30 \
  -e TELEGRAM_CHANNEL_ID=@PanicRadarAlerts \
  crypto-sentiment-crawler:current \
  uv run signals bot

# Keep rollback protection active until the candidate completes initial jobs.
echo "Waiting for stable services and fresh runtime heartbeats..."
RUNTIME_CHECK_OUT=/tmp/panicradar-runtime-check.out
RUNTIME_CHECK_ERR=/tmp/panicradar-runtime-check.err
RUNTIME_READY=0
for i in $(seq 1 360); do
  CRAWLER_STATE=$(
    docker inspect --format '{{.State.Status}}' crypto-crawler 2>/dev/null || \
      echo "missing"
  )
  CRAWLER_RESTARTS=$(
    docker inspect --format '{{.RestartCount}}' crypto-crawler 2>/dev/null || \
      echo "999"
  )
  if [ "$CRAWLER_STATE" = "restarting" ] || \
     [ "$CRAWLER_STATE" = "exited" ] || \
     [ "$CRAWLER_STATE" = "dead" ] || \
     [ "$CRAWLER_RESTARTS" -ne 0 ]; then
    echo "ERROR: Crawler unstable (state=$CRAWLER_STATE restarts=$CRAWLER_RESTARTS)"
    docker logs crypto-crawler --tail 100
    exit 1
  fi
  if [ "$CRAWLER_STATE" = "running" ] && docker exec crypto-api \
    python -m crypto_sentiment_crawler.maintenance.deployment_checks \
      runtime \
      --db /app/data/sentiment.db \
      --state /app/data/orchestrator_state.json \
      --since "$CANDIDATE_STARTED_AT" \
      --after-heartbeat-id "$HEARTBEAT_WATERMARK" \
      >"$RUNTIME_CHECK_OUT" 2>"$RUNTIME_CHECK_ERR"; then
    cat "$RUNTIME_CHECK_OUT"
    RUNTIME_READY=1
    break
  fi
  if [ "$i" -eq 360 ]; then
    echo "ERROR: Runtime checks did not pass within 12 minutes"
    cat "$RUNTIME_CHECK_ERR" 2>/dev/null || true
    docker logs crypto-crawler --tail 100
    exit 1
  fi
  sleep 2
done
rm -f "$RUNTIME_CHECK_OUT" "$RUNTIME_CHECK_ERR"
if [ "$RUNTIME_READY" -ne 1 ]; then
  echo "ERROR: Runtime readiness was not established"
  exit 1
fi

# Stopped rollback containers still protect their known-good images here.
echo "Cleaning up unused images..."
docker image prune -af
restore_trending_scout_tag
verify_trending_scout_pin
df -h /

# ========== VERIFY DEPLOYMENT ==========
echo "Verifying all containers are running..."
sleep 5
RUNNING=$(
  docker ps --format '{{.Names}}' | \
    awk '/^crypto-(api|frontend|crawler|signals|game-server)$/ {count++} END {print count + 0}'
)
if [ "$RUNNING" -ne 5 ]; then
  echo "ERROR: Not all containers are running!"
  docker ps -a
  exit 1
fi

for service in $SERVICES; do
  SERVICE_STATE=$(docker inspect --format '{{.State.Status}}' "$service")
  SERVICE_RESTARTS=$(docker inspect --format '{{.RestartCount}}' "$service")
  if [ "$SERVICE_STATE" != "running" ] || [ "$SERVICE_RESTARTS" -ne 0 ]; then
    echo "ERROR: $service unstable (state=$SERVICE_STATE restarts=$SERVICE_RESTARTS)"
    docker logs "$service" --tail 100 2>/dev/null || true
    exit 1
  fi
done

echo "Checking frontend and API through Nginx..."
if ! curl -ksf -o /dev/null https://localhost; then
  echo "ERROR: Frontend HTTPS check failed"
  docker logs crypto-frontend --tail 100
  exit 1
fi
if ! curl -ksf -o /dev/null https://localhost/api/dashboard/summary; then
  echo "ERROR: API proxy check failed"
  docker logs crypto-frontend --tail 100
  docker logs crypto-api --tail 100
  exit 1
fi
if ! curl -ksf --max-time 30 -o /dev/null "https://localhost/api/dashboard/history/explorer?days=365"; then
  echo "ERROR: History explorer proxy warmup failed"
  docker logs crypto-frontend --tail 100
  docker logs crypto-api --tail 100
  exit 1
fi

ROLLBACK_ACTIVE=0
for service in $PREVIOUS_SERVICES; do
  docker rm "$service-previous" >/dev/null 2>&1 || true
done
docker rm crypto-belief-auto >/dev/null 2>&1 || true
trap - EXIT INT TERM

# `docker image prune -af` can drop extra tags from an image that is still in
# use by a running container (observed when a release ships an image identical
# to the previous one). Recreate both tags from the container's immutable image
# ID so promotion does not depend on which tag happened to survive cleanup.
for component in crawler api frontend game-server; do
  image_id=$(docker inspect --format '{{.Image}}' "crypto-$component")
  docker tag "$image_id" "crypto-sentiment-$component:current"
  docker tag "$image_id" "crypto-sentiment-$component:latest"
done
echo "All 5 containers passed runtime and proxy checks."

# ========== SETUP CRON ==========
chmod +x \
  deploy/backup-db.sh \
  deploy/ensure-reddit-transport.sh \
  deploy/alert-pipeline-health.sh \
  deploy/portfolio-weekly.sh \
  scripts/daily_traffic_report.sh
sudo mkdir -p /opt/crypto-sentiment/reports
# Cron must not execute scripts from the checkout that is replaced before this
# release is verified. Install stable copies only after runtime checks passed.
install -m 755 deploy/ensure-reddit-transport.sh /opt/crypto-sentiment/scripts/ensure-reddit-transport.sh
install -m 755 deploy/alert-pipeline-health.sh /opt/crypto-sentiment/scripts/alert-pipeline-health.sh
install -m 755 deploy/portfolio-weekly.sh /opt/crypto-sentiment/scripts/portfolio-weekly.sh
if [ ! -f /opt/crypto-sentiment/portfolio.env.example ]; then
  install -m 644 deploy/portfolio.env.example /opt/crypto-sentiment/portfolio.env.example
fi
BACKUP_CRON="0 0 * * * /home/ec2-user/crypto_sentiment_crawler/deploy/backup-db.sh >> /opt/crypto-sentiment/logs/backup.log 2>&1"
TRAFFIC_CRON="5 0 * * * REPORT_EMAIL_TO=protostatis.dev@gmail.com REPORT_EMAIL_FROM=protostatis.dev@gmail.com /home/ec2-user/crypto_sentiment_crawler/scripts/daily_traffic_report.sh >> /opt/crypto-sentiment/logs/traffic_report.log 2>&1"
MORNING_TRAFFIC_CRON="0 12 * * * REPORT_EMAIL_TO=protostatis.dev@gmail.com REPORT_EMAIL_FROM=protostatis.dev@gmail.com /home/ec2-user/crypto_sentiment_crawler/scripts/daily_traffic_report.sh --date \$(date -u +\%Y-\%m-\%d) >> /opt/crypto-sentiment/logs/traffic_report.log 2>&1"
TRANSPORT_WATCHDOG_CRON="*/5 * * * * timeout -k 30 240 /opt/crypto-sentiment/scripts/ensure-reddit-transport.sh >> /opt/crypto-sentiment/logs/reddit-transport-watchdog.log 2>&1"
PIPELINE_HEALTH_ALERT_CRON="*/10 * * * * ALERT_EMAIL_TO=protostatis.dev@gmail.com ALERT_EMAIL_FROM=protostatis.dev@gmail.com timeout -k 30 120 /opt/crypto-sentiment/scripts/alert-pipeline-health.sh >> /opt/crypto-sentiment/logs/pipeline-health-alert.log 2>&1"
PORTFOLIO_INPUT_CRON="1 0 * * 5 /opt/crypto-sentiment/scripts/portfolio-weekly.sh input >> /opt/crypto-sentiment/logs/portfolio-input.log 2>&1"
PORTFOLIO_WEEKLY_CRON="15 0 * * 5 /opt/crypto-sentiment/scripts/portfolio-weekly.sh weekly >> /opt/crypto-sentiment/logs/portfolio-weekly.log 2>&1"
PORTFOLIO_OUTCOMES_CRON="30 0 * * 5 /opt/crypto-sentiment/scripts/portfolio-weekly.sh outcomes >> /opt/crypto-sentiment/logs/portfolio-outcomes.log 2>&1"
PORTFOLIO_BACKUP_CRON="0 1 * * * /opt/crypto-sentiment/scripts/portfolio-weekly.sh backup >> /opt/crypto-sentiment/logs/portfolio-backup.log 2>&1"
{
  crontab -l 2>/dev/null | \
    grep -v "backup-db.sh" | \
    grep -v "daily_traffic_report.sh" | \
    grep -v "ensure-reddit-transport.sh" | \
    grep -v "alert-pipeline-health.sh" | \
    grep -v "portfolio-weekly.sh" || true
  echo "$BACKUP_CRON"
  echo "$TRAFFIC_CRON"
  echo "$MORNING_TRAFFIC_CRON"
  echo "$TRANSPORT_WATCHDOG_CRON"
  echo "$PIPELINE_HEALTH_ALERT_CRON"
  echo "$PORTFOLIO_INPUT_CRON"
  echo "$PORTFOLIO_WEEKLY_CRON"
  echo "$PORTFOLIO_OUTCOMES_CRON"
  echo "$PORTFOLIO_BACKUP_CRON"
} | crontab -

echo "========== DEPLOYMENT COMPLETE =========="
docker ps
