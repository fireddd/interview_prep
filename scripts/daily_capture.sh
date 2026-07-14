#!/usr/bin/env bash
# Daily progress capture -> shubhransh/PROGRESS.md + Telegram.
#
# Runs in GitHub Actions on Ubuntu (always-on, laptop-independent) at 9pm IST.
# Sends the single daily Telegram = a prep nudge + today's capture:
#   * LeetCode  — accepted submissions for `fireddd` from the public GraphQL API
#   * Learning  — today's commits to this repo (proxy for study/build work)
# Appends one row to the auto-capture table in PROGRESS.md and pings Telegram.
#
# Env (from repo secrets, optional — Telegram is skipped if unset):
#   TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
# Env (optional, from workflow_dispatch): TARGET_DAY=YYYY-MM-DD to override the day.
#
# Uses GNU date (present on ubuntu-latest). Not intended to run on macOS as-is.
set -euo pipefail

USER_SLUG="fireddd"
TZ_IST="Asia/Kolkata"
PROGRESS="shubhransh/PROGRESS.md"
MARKER="<!-- AUTO-CAPTURE:INSERT-BELOW"

# --- Target = today (IST); the job runs at 9pm IST and captures the day so far.
#     A manual dispatch can override with TARGET_DAY. ---
if [ -n "${TARGET_DAY:-}" ]; then
  DAY="$TARGET_DAY"
else
  DAY="$(TZ="$TZ_IST" date '+%Y-%m-%d')"
fi
START="$(TZ="$TZ_IST" date -d "$DAY 00:00:00" '+%s')"
END="$(TZ="$TZ_IST" date -d "$DAY 23:59:59" '+%s')"
echo "Capturing IST day $DAY  (epoch $START..$END)"

# --- LeetCode: recent accepted submissions, filtered to the target day. ---
LC_RESP="$(curl -s --max-time 25 'https://leetcode.com/graphql' \
  -H 'Content-Type: application/json' \
  -H "Referer: https://leetcode.com/u/${USER_SLUG}/" \
  --data "{\"query\":\"query r(\$u:String!,\$n:Int!){recentAcSubmissionList(username:\$u,limit:\$n){title timestamp}}\",\"variables\":{\"u\":\"${USER_SLUG}\",\"n\":40}}" \
  || echo '{}')"

LC_TITLES="$(printf '%s' "$LC_RESP" | jq -r --argjson s "$START" --argjson e "$END" \
  '[.data.recentAcSubmissionList[]? | select((.timestamp|tonumber) >= $s and (.timestamp|tonumber) <= $e) | .title] | unique | .[]' \
  2>/dev/null || true)"

LC_COUNT="$(printf '%s' "$LC_TITLES" | grep -c . || true)"
if [ "${LC_COUNT:-0}" -gt 0 ]; then
  LC_LIST="$(printf '%s' "$LC_TITLES" | paste -sd '; ' -)"
  LC_CELL="**${LC_COUNT}** — ${LC_LIST}"
else
  LC_CELL="0"
fi

# --- Learning: this repo's commits on the target IST day (exclude our own rows). ---
COMMITS="$(git log --no-merges \
  --since="${DAY} 00:00:00 +0530" --until="${DAY} 23:59:59 +0530" \
  --pretty='%s' 2>/dev/null | grep -v '^daily-capture:' | head -20 || true)"
COMMIT_COUNT="$(printf '%s' "$COMMITS" | grep -c . || true)"
if [ "${COMMIT_COUNT:-0}" -gt 0 ]; then
  LEARN_CELL="**${COMMIT_COUNT}** — $(printf '%s' "$COMMITS" | paste -sd '; ' -)"
else
  LEARN_CELL="—"
fi

# --- Insert the row directly under the marker (newest on top). ---
ROW="| ${DAY} | ${LC_CELL} | ${LEARN_CELL} |"
if ! grep -qF "$MARKER" "$PROGRESS"; then
  echo "ERROR: marker not found in $PROGRESS" >&2
  exit 1
fi
# Insert the new row directly under the marker, and (for idempotent re-runs)
# drop a prior auto-capture row for the same day. IMPORTANT: the dedup is scoped
# to lines AFTER the marker — i.e. only the auto-capture table. A manual
# Progress-Log entry written on the same IST day starts with the same "| <date> |"
# prefix, and an unscoped delete once wiped a hand-written row. Never touch
# anything above the marker.
awk -v row="$ROW" -v marker="$MARKER" -v day="$DAY" '
  index($0, marker) { print; print row; after=1; next }
  after && $0 ~ ("^[|] " day " [|]") { next }   # old auto-capture row for this day → drop
  { print }
' "$PROGRESS" > "${PROGRESS}.tmp" && mv "${PROGRESS}.tmp" "$PROGRESS"
echo "Inserted row: $ROW"

# --- Commit & push (rebase to survive races with human/other commits). ---
git config user.name  "daily-capture-bot"
git config user.email "actions@users.noreply.github.com"
git add "$PROGRESS"
if git diff --cached --quiet; then
  echo "No change to commit."
else
  git commit -m "daily-capture: ${DAY} — LeetCode ${LC_COUNT:-0}, commits ${COMMIT_COUNT:-0}"
  for attempt in 1 2 3; do
    git pull --rebase --autostash origin "$(git rev-parse --abbrev-ref HEAD)" 2>/dev/null || true
    if git push; then echo "Pushed."; break; fi
    echo "Push attempt $attempt failed; retrying."
  done
fi

# --- Telegram ping (optional). ---
if [ -n "${TELEGRAM_BOT_TOKEN:-}" ] && [ -n "${TELEGRAM_CHAT_ID:-}" ]; then
  if [ "${LC_COUNT:-0}" -gt 0 ]; then LC_MSG="${LC_COUNT} — $(printf '%s' "$LC_TITLES" | paste -sd ', ' -)"; else LC_MSG="0 (none logged)"; fi
  if [ "${COMMIT_COUNT:-0}" -gt 0 ]; then LEARN_MSG="${COMMIT_COUNT} commit(s)"; else LEARN_MSG="no commits"; fi
  MSG_FILE="$(mktemp)"; trap 'rm -f "$MSG_FILE"' EXIT
  cat >"$MSG_FILE" <<EOF
🎯 9pm — interview-prep time, Shubhransh.

Put a focused session in tonight: push the matching engine / DBMS internals forward and keep the portfolio interview-sharp for your 2027 targets (Uber, DE Shaw; stretch Optiver / IMC / HRT). One deliberate session compounds.

— Today so far (${DAY}) —
🧩 LeetCode: ${LC_MSG}
📚 Learning: ${LEARN_MSG}

Logged to shubhransh/PROGRESS.md. Reading is good; building the matching engine is better.
EOF
  RESP="$(curl -s --max-time 20 -X POST \
    "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
    -d "chat_id=${TELEGRAM_CHAT_ID}" \
    --data-urlencode "text@${MSG_FILE}" || true)"
  if printf '%s' "$RESP" | grep -q '"ok":true'; then echo "Telegram sent."; else echo "Telegram failed: $RESP"; fi
else
  echo "Telegram creds not set — skipping ping."
fi

echo "Done."
