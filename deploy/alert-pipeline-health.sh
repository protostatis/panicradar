#!/usr/bin/env bash
# Email an alert when /api/ops/health changes state (including Reddit/panic
# score data going stale). Runs on EC2 from cron every 10 minutes.
#
# Alerts are sent only on state transitions plus a periodic reminder while
# unhealthy. The state file advances only after SES accepts the message, so a
# failed send is retried on the next run.

set -euo pipefail

API_URL="${API_URL:-http://localhost:8000/api/ops/health}"
STATE_FILE="${STATE_FILE:-/opt/crypto-sentiment/logs/.pipeline_health_state}"
LOCK_FILE="${LOCK_FILE:-$STATE_FILE.lock}"
AWS_REGION="${AWS_REGION:-us-east-1}"
ALERT_EMAIL_TO="${ALERT_EMAIL_TO:-}"
ALERT_EMAIL_FROM="${ALERT_EMAIL_FROM:-}"
REMINDER_SECONDS="${REMINDER_SECONDS:-21600}"

log() {
  printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"
}

mkdir -p "$(dirname "$STATE_FILE")"
if command -v flock >/dev/null 2>&1; then
  exec 9>"$LOCK_FILE"
  if ! flock -n 9; then
    exit 0
  fi
fi
BODY_FILE="$(mktemp)"
EMAIL_JSON="$(mktemp)"
trap 'rm -f "$BODY_FILE" "$EMAIL_JSON"' EXIT

HTTP_CODE="$(curl -sS --max-time 15 -o "$BODY_FILE" -w '%{http_code}' "$API_URL" 2>/dev/null || echo 000)"

# Parse the JSON body as well as the HTTP status: page only on actual
# outages (connection errors, invalid JSON, HTTP != 200, or status=unhealthy).
# Transient HTTP 200 status=degraded warnings stay visible on /api/ops/health
# without triggering email flaps during low-volume quiet hours.
HEALTH_RESULT="$(
  python3 - "$BODY_FILE" "$HTTP_CODE" <<'PY'
import json
import sys

path, http_code = sys.argv[1], sys.argv[2]
try:
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("health response is not an object")
    payload = data.get("detail") if isinstance(data.get("detail"), dict) else data
    if not isinstance(payload, dict):
        raise ValueError("health detail is not an object")
    status = str(payload.get("status") or "unknown")
    checks = payload.get("checks")
    if not isinstance(checks, dict):
        checks = {}
    bad = []
    for name, check in sorted(checks.items()):
        check_status = check.get("status") if isinstance(check, dict) else check
        if check_status not in ("ok", None):
            bad.append(f"{name}={check_status}")
    reason = ", ".join(bad) or f"http={http_code} status={status}"
except Exception:
    print("unhealthy")
    print("invalid health response (HTTP %s)" % http_code)
    sys.exit(0)

if http_code == "200" and status in ("healthy", "degraded"):
    print("healthy")
    print(reason if status == "degraded" else "")
else:
    print("unhealthy")
    print(reason)
PY
)"
STATE="$(printf '%s\n' "$HEALTH_RESULT" | sed -n '1p')"
DETAIL="$(printf '%s\n' "$HEALTH_RESULT" | sed -n '2p')"

NOW="$(date +%s)"
PREV_STATE="unknown"
PREV_NOTIFIED=0
if [ -f "$STATE_FILE" ]; then
  read -r PREV_STATE PREV_NOTIFIED < "$STATE_FILE" || true
  case "$PREV_NOTIFIED" in
    ''|*[!0-9]*) PREV_NOTIFIED=0 ;;
  esac
fi

SHOULD_NOTIFY=0
if [ "$STATE" != "$PREV_STATE" ]; then
  if [ "$STATE" = "unhealthy" ] || [ "$PREV_STATE" = "unhealthy" ]; then
    SHOULD_NOTIFY=1
  fi
elif [ "$STATE" = "unhealthy" ] && \
     [ $((NOW - PREV_NOTIFIED)) -ge "$REMINDER_SECONDS" ]; then
  SHOULD_NOTIFY=1
fi

write_state() {
  printf '%s %s\n' "$1" "$2" > "$STATE_FILE.tmp"
  mv "$STATE_FILE.tmp" "$STATE_FILE"
}

if [ "$SHOULD_NOTIFY" -eq 1 ]; then
  if [ -z "$ALERT_EMAIL_TO" ] || [ -z "$ALERT_EMAIL_FROM" ]; then
    # Do not advance notification state on a configuration failure: once the
    # addresses are fixed, the pending transition must still be delivered.
    log "health=$STATE ($DETAIL); ALERT_EMAIL_TO/FROM not configured"
    exit 0
  fi
  if [ "$STATE" = "healthy" ]; then
    SUBJECT="PanicRadar pipeline recovered"
  else
    SUBJECT="PanicRadar pipeline UNHEALTHY"
  fi
  BODY_TEXT="$(printf 'Status: %s\nReason: %s\nChecked: %s\n\n%s\n' \
    "$STATE" "${DETAIL:-ok}" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    "$(head -c 4000 "$BODY_FILE")")"
  SUBJECT="$SUBJECT" BODY_TEXT="$BODY_TEXT" \
  FROM_ADDR="$ALERT_EMAIL_FROM" TO_ADDR="$ALERT_EMAIL_TO" \
  python3 - "$EMAIL_JSON" <<'PY'
import json
import os
import sys

message = {
    "Source": os.environ["FROM_ADDR"],
    "Destination": {"ToAddresses": [os.environ["TO_ADDR"]]},
    "Message": {
        "Subject": {"Data": os.environ["SUBJECT"]},
        "Body": {"Text": {"Data": os.environ["BODY_TEXT"]}},
    },
}
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    json.dump(message, handle)
PY
  if aws ses send-email --region "$AWS_REGION" --cli-input-json "file://$EMAIL_JSON" >/dev/null 2>&1; then
    log "sent $STATE alert to $ALERT_EMAIL_TO ($DETAIL)"
    write_state "$STATE" "$NOW"
  else
    log "FAILED to send $STATE alert; will retry (detail: $DETAIL)"
    exit 1
  fi
elif [ "$STATE" != "$PREV_STATE" ] && [ "$STATE" = "healthy" ]; then
  # Initial healthy observation (or recovery handled above) needs no email.
  write_state "$STATE" "$NOW"
fi
