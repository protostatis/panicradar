#!/usr/bin/env bash
# Host-side cron entrypoint for the private portfolio M2/M4 pipeline.
# Disabled by default; configuration lives outside Git in portfolio.env.

set -euo pipefail

MODE="${1:-weekly}"
CONFIG_FILE="${PORTFOLIO_CONFIG_FILE:-/opt/crypto-sentiment/portfolio.env}"
DATA_ROOT="${PORTFOLIO_DATA_ROOT:-/opt/crypto-sentiment/portfolio}"
LOCK_FILE="${PORTFOLIO_LOCK_FILE:-/opt/crypto-sentiment/run/crawler-reconcile.lock}"
WORKER_IMAGE="${PORTFOLIO_WORKER_IMAGE:-crypto-sentiment-crawler:current}"

if [ -f "$CONFIG_FILE" ]; then
  # shellcheck disable=SC1090
  set -a
  . "$CONFIG_FILE"
  set +a
fi
DATA_ROOT="${PORTFOLIO_DATA_ROOT:-$DATA_ROOT}"
WORKER_IMAGE="${PORTFOLIO_WORKER_IMAGE:-$WORKER_IMAGE}"
ALLOW_NON_PIT_FLAG=()
if [ "${PORTFOLIO_ALLOW_NON_PIT_AUDIT:-0}" = "1" ]; then
  ALLOW_NON_PIT_FLAG=(--allow-non-pit-audit)
fi

log() {
  printf '%s portfolio-weekly[%s]: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$MODE" "$*"
}

fail() {
  log "ERROR: $*" >&2
  exit 1
}

mkdir -p "$(dirname "$LOCK_FILE")" /opt/crypto-sentiment/logs 2>/dev/null || true
exec 9>"$LOCK_FILE"
if command -v flock >/dev/null 2>&1; then
  flock -n 9 || fail "another portfolio job is already running"
fi

if [ "${PORTFOLIO_CRON_ENABLED:-0}" != "1" ]; then
  log "disabled (set PORTFOLIO_CRON_ENABLED=1 in $CONFIG_FILE to enable)"
  exit 0
fi
for name in PORTFOLIO_ACK_SCHEDULER PORTFOLIO_ACK_ALERTING PORTFOLIO_ACK_BACKUP_RESTORE; do
  [ "${!name:-0}" = "1" ] || \
    fail "$name=1 acknowledgement is required in $CONFIG_FILE before scheduled runs"
done
command -v docker >/dev/null 2>&1 || fail "docker is not available"
command -v timeout >/dev/null 2>&1 || fail "timeout is not available"
docker image inspect "$WORKER_IMAGE" >/dev/null 2>&1 || \
  fail "worker image is unavailable: $WORKER_IMAGE"

require() {
  local name="$1"
  local value="${!name:-}"
  [ -n "$value" ] || fail "$name is required in $CONFIG_FILE"
  printf '%s' "$value"
}

container_path() {
  local host_path="$1" label="$2"
  case "$host_path" in
    "$DATA_ROOT"/*) ;;
    *) fail "$label must be inside $DATA_ROOT" ;;
  esac
  local relative="${host_path#"$DATA_ROOT"/}"
  case "/$relative/" in
    *"/../"*|*"/./"*) fail "$label must not contain path traversal" ;;
  esac
  printf '/app/portfolio/%s' "$relative"
}

run_worker() {
  timeout -k 30 900 docker run --rm \
    --name "crypto-portfolio-$MODE-$$" \
    -v "$DATA_ROOT:/app/portfolio" \
    -e PANICRADAR_PRIVATE_RUN=1 \
    -e PANICRADAR_CRON_PUBLISH=1 \
    "$WORKER_IMAGE" "$@"
}

run_preflight() {
  local phase="$1"
  shift
  log "running $phase activation preflight"
  run_worker uv run python scripts/cpm_replay/verify_portfolio_activation.py \
    --phase "$phase" \
    --acknowledge-scheduler --acknowledge-alerting --acknowledge-backup-restore \
    "${ALLOW_NON_PIT_FLAG[@]}" "$@"
}

record_failed_weekly_attempt() {
  local container_store="$1" message="$2"
  if ! run_worker uv run python scripts/cpm_replay/record_weekly_failure.py \
    --store "$container_store" --message "$message"; then
    log "WARNING: could not record failed weekly attempt"
  fi
}

run_input() {
  local data_dir output store container_data container_output container_store
  data_dir="$(require PORTFOLIO_DATA_DIR)"
  output="$(require PORTFOLIO_INPUT_FILE)"
  store="$(require PORTFOLIO_M2_STORE)"
  container_data="$(container_path "$data_dir" PORTFOLIO_DATA_DIR)"
  container_output="$(container_path "$output" PORTFOLIO_INPUT_FILE)"
  container_store="$(container_path "$store" PORTFOLIO_M2_STORE)"
  log "building upcoming weekly input snapshot"
  run_worker uv run python scripts/cpm_replay/build_weekly_input.py \
    --data-dir "$container_data" \
    --out "$container_output" \
    --m2-store "$container_store" \
    --audit-status "${PORTFOLIO_INPUT_AUDIT_STATUS:-owner-approved-reconstructed}" \
    --schedule upcoming
}

run_weekly() {
  local input_file manifest store container_input container_manifest container_store
  input_file="$(require PORTFOLIO_INPUT_FILE)"
  manifest="$(require PORTFOLIO_CHECKPOINT_MANIFEST)"
  store="$(require PORTFOLIO_M2_STORE)"
  container_input="$(container_path "$input_file" PORTFOLIO_INPUT_FILE)"
  container_manifest="$(container_path "$manifest" PORTFOLIO_CHECKPOINT_MANIFEST)"
  container_store="$(container_path "$store" PORTFOLIO_M2_STORE)"
  if [ "${PORTFOLIO_PUBLISH_ENABLED:-0}" = "1" ]; then
    for name in PORTFOLIO_PUBLISHED_AT PORTFOLIO_WINDOW_START PORTFOLIO_WINDOW_END; do
      [ -z "${!name:-}" ] || \
        fail "$name is not allowed in cron config; publication uses automatic cutoff-based timing"
    done
  fi
  if ! run_preflight weekly \
    --input-file "$container_input" \
    --checkpoint-manifest "$container_manifest" \
    --m2-store "$container_store"; then
    record_failed_weekly_attempt "$container_store" "weekly activation preflight failed"
    fail "weekly activation preflight failed"
  fi
  log "running private weekly inference"
  run_worker uv run python scripts/cpm_replay/run_weekly_inference.py \
    --input-file "$container_input" \
    --checkpoint-manifest "$container_manifest" \
    --store "$container_store" "${ALLOW_NON_PIT_FLAG[@]}"
  if [ "${PORTFOLIO_PUBLISH_ENABLED:-0}" = "1" ]; then
    local ledger benchmark container_ledger args
    ledger="$(require PORTFOLIO_FORWARD_LEDGER)"
    benchmark="$(require PORTFOLIO_BENCHMARK_JSON)"
    container_ledger="$(container_path "$ledger" PORTFOLIO_FORWARD_LEDGER)"
    args=(
      --store "$container_store"
      --ledger "$container_ledger"
      --benchmark "$benchmark"
    )
    [ -n "${PORTFOLIO_PREVIOUS_WEIGHTS_JSON:-}" ] && \
      args+=(--previous-weights "$PORTFOLIO_PREVIOUS_WEIGHTS_JSON")
    [ -n "${PORTFOLIO_DECISION_ID:-}" ] && args+=(--decision-id "$PORTFOLIO_DECISION_ID")
    [ -n "${PORTFOLIO_COST_RULE:-}" ] && args+=(--cost-rule "$PORTFOLIO_COST_RULE")
    [ -n "${PORTFOLIO_INPUT_CUTOFF:-}" ] && args+=(--input-cutoff "$PORTFOLIO_INPUT_CUTOFF")
    run_preflight publish --forward-ledger "$container_ledger"
    log "publishing validated snapshot to forward ledger"
    run_worker uv run python scripts/cpm_replay/publish_forward_snapshot.py "${args[@]}" --apply
  else
    log "forward publication disabled (set PORTFOLIO_PUBLISH_ENABLED=1 to enable)"
  fi
}

run_outcomes() {
  local ledger price_file data_dir container_ledger container_price container_data price_args eval_args
  ledger="$(require PORTFOLIO_FORWARD_LEDGER)"
  price_file="$(require PORTFOLIO_PRICE_FILE)"
  data_dir="$(require PORTFOLIO_DATA_DIR)"
  container_ledger="$(container_path "$ledger" PORTFOLIO_FORWARD_LEDGER)"
  container_price="$(container_path "$price_file" PORTFOLIO_PRICE_FILE)"
  container_data="$(container_path "$data_dir" PORTFOLIO_DATA_DIR)"
  price_args=(--ledger "$container_ledger" --data-dir "$container_data" --out "$container_price")
  eval_args=(--ledger "$container_ledger" --price-file "$container_price" --apply)
  if [ -n "${PORTFOLIO_OUTCOME_NOW:-}" ]; then
    price_args+=(--now "$PORTFOLIO_OUTCOME_NOW")
    eval_args+=(--now "$PORTFOLIO_OUTCOME_NOW")
  fi
  run_preflight outcomes --forward-ledger "$container_ledger"
  log "building weekly forward price snapshot"
  run_worker uv run python scripts/cpm_replay/build_forward_prices.py "${price_args[@]}"
  log "evaluating closed forward windows"
  run_worker uv run python scripts/cpm_replay/evaluate_forward_outcomes.py "${eval_args[@]}"
}

run_backup() {
  local ledger backup_dir container_ledger container_out_root container_out stamp
  ledger="$(require PORTFOLIO_FORWARD_LEDGER)"
  backup_dir="$(require PORTFOLIO_BACKUP_DIR)"
  if [ ! -f "$ledger" ]; then
    log "forward ledger is not initialized; nothing to back up"
    return 0
  fi
  container_ledger="$(container_path "$ledger" PORTFOLIO_FORWARD_LEDGER)"
  container_out_root="$(container_path "$backup_dir" PORTFOLIO_BACKUP_DIR)"
  stamp="$(date -u +%Y%m%dT%H%M%SZ)"
  container_out="${container_out_root%/}/forward-paper-${stamp}.sqlite"
  run_preflight backup --forward-ledger "$container_ledger"
  log "backing up forward ledger"
  run_worker uv run python scripts/cpm_replay/forward_ledger_admin.py backup \
    --ledger "$container_ledger" --out "$container_out"
}

case "$MODE" in
  input) run_input ;;
  weekly) run_weekly ;;
  outcomes) run_outcomes ;;
  backup) run_backup ;;
  *) fail "unknown mode: $MODE (expected input, weekly, outcomes, or backup)" ;;
esac
log "completed"
