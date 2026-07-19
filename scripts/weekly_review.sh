#!/usr/bin/env bash
# Weekly review -> shubhransh/WEEKLY_REVIEW.md + Telegram.
#
# Runs in GitHub Actions on Ubuntu (always-on, laptop-independent) on Friday
# night, after that day's daily capture. Scores the week that just ended and
# writes it to WEEKLY_REVIEW.md with the ratings at the TOP of the section.
#
# The scores are FULLY AUTOMATIC. Nothing here waits on a human to finalize —
# the whole reason the weekly review stopped happening is that it needed a
# session to write it, and sessions don't happen every week. A number derived
# from evidence and published on time beats a better number that never lands.
#
# Weeks run SATURDAY -> FRIDAY, matching Week 1 (2026-07-04 Sat -> 2026-07-10 Fri).
# Week numbers count from that epoch.
#
# Env (from repo secrets, optional — Telegram is skipped if unset):
#   TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
# Env (optional, from workflow_dispatch): WEEK_START=YYYY-MM-DD (a Saturday) to
#   re-score an earlier week.
#
# Uses GNU date (present on ubuntu-latest). Not intended to run on macOS as-is.
set -euo pipefail

TZ_IST="Asia/Kolkata"
PROGRESS="shubhransh/PROGRESS.md"
REVIEW="shubhransh/WEEKLY_REVIEW.md"
MARKER="<!-- WEEKLY-REVIEW:INSERT-BELOW"
EPOCH="2026-07-04"          # Week 1's Saturday; week numbers count from here.

# --- Target week. The job fires Friday night, so "this week" is the Saturday
#     6 days back through today. A dispatch can override with WEEK_START. ---
if [ -n "${WEEK_START:-}" ]; then
  START_DAY="$WEEK_START"
else
  START_DAY="$(TZ="$TZ_IST" date -d 'last saturday' '+%Y-%m-%d')"
fi
END_DAY="$(date -d "$START_DAY +6 days" '+%Y-%m-%d')"
WEEK_NUM=$(( ( $(date -d "$START_DAY" '+%s') - $(date -d "$EPOCH" '+%s') ) / 604800 + 1 ))
echo "Scoring Week $WEEK_NUM: $START_DAY -> $END_DAY (IST)"

SINCE="${START_DAY} 00:00:00 +0530"
UNTIL="${END_DAY} 23:59:59 +0530"

# --- LeetCode: read the daily auto-capture rows rather than re-querying the API.
#     The API only returns the ~40 most recent submissions, which can silently
#     under-count a busy week; the capture table is the already-recorded truth. ---
LC_TOTAL=0; LC_DAYS=0
declare -A ACTIVE
for i in 0 1 2 3 4 5 6; do
  D="$(date -d "$START_DAY +$i days" '+%Y-%m-%d')"
  # Rows below the marker only — above it is the hand-written Progress Log,
  # whose rows share the "| <date> |" prefix. Same trap the daily job documents.
  N="$(awk -v day="$D" -v marker="AUTO-CAPTURE:INSERT-BELOW" '
        index($0, marker) { after=1; next }
        after && $0 ~ ("^[|] " day " [|]") {
          # Field 3 is the LeetCode cell: "0" or "**N** — titles".
          split($0, f, "|"); if (match(f[3], /[0-9]+/)) print substr(f[3], RSTART, RLENGTH); exit
        }' "$PROGRESS" 2>/dev/null || true)"
  N="${N:-0}"
  LC_TOTAL=$(( LC_TOTAL + N ))
  if [ "$N" -gt 0 ]; then LC_DAYS=$(( LC_DAYS + 1 )); ACTIVE["$D"]=1; fi
done

# --- Commits: from git, not the capture table (accurate, and the table's
#     "Learning" cell is truncated to 20 subjects). Exclude our own bot rows. ---
COMMIT_SUBJECTS="$(git log --no-merges --since="$SINCE" --until="$UNTIL" \
  --pretty='%s' 2>/dev/null | grep -Ev '^(daily-capture|weekly-review|keepalive):' || true)"
COMMITS="$(printf '%s' "$COMMIT_SUBJECTS" | grep -c . || true)"
COMMIT_DAY_LIST="$(git log --no-merges --since="$SINCE" --until="$UNTIL" \
  --date=format-local:'%Y-%m-%d' --pretty='%cd %s' 2>/dev/null \
  | grep -Ev ' (daily-capture|weekly-review|keepalive):' | awk '{print $1}' | sort -u || true)"
COMMIT_DAYS="$(printf '%s' "$COMMIT_DAY_LIST" | grep -c . || true)"
for D in $COMMIT_DAY_LIST; do ACTIVE["$D"]=1; done
ACTIVE_DAYS="${#ACTIVE[@]}"

# --- Depth proxy: lines added to teaching material. Reading leaves no trace in
#     git; writing a lesson or an exercise does. Counts insertions only —
#     a refactor that moves 2k lines around isn't a week of depth. ---
CONTENT_LINES="$(git log --no-merges --since="$SINCE" --until="$UNTIL" --numstat --pretty='' \
  -- '*/content/*' '*/exercises/*' '*/capstone/*' 2>/dev/null \
  | awk '$1 ~ /^[0-9]+$/ { s += $1 } END { print s+0 }' || echo 0)"

# --- Speed proxy: brand-new lesson files landed this week (pace against the
#     curriculum), separate from deepening files that already existed. ---
NEW_LESSON_LIST="$(git log --no-merges --since="$SINCE" --until="$UNTIL" \
  --diff-filter=A --name-only --pretty='' 2>/dev/null \
  | grep -E '/(content|exercises)/(day_|exercise_)[^/]*\.(py|md)$' | sort -u || true)"
NEW_LESSONS="$(printf '%s' "$NEW_LESSON_LIST" | grep -c . || true)"

# --- Matching-engine stage: the first unchecked box in the stage tracker. ---
#     Drop the parenthetical before truncating, so it can't cut mid-word.
STAGE="$(grep -m1 -E '^- \[ \] \*\*Stage [0-9]' "$PROGRESS" 2>/dev/null \
  | sed -E 's/^- \[ \] \*\*(Stage [0-9]+)\*\* — (.*)$/\1 — \2/; s/ \(.*$//' | cut -c1-90 || true)"
STAGE="${STAGE:-unknown}"

echo "Metrics: lc=$LC_TOTAL/${LC_DAYS}d commits=$COMMITS/${COMMIT_DAYS}d active=${ACTIVE_DAYS}d lines=$CONTENT_LINES new=$NEW_LESSONS"

# --- Scoring. `band VALUE t1 s1 t2 s2 ...` = the score for the highest
#     threshold VALUE clears; 0 if it clears none. Thresholds ascending. ---
band() {
  local v="$1"; shift; local out=0
  while [ "$#" -ge 2 ]; do
    if [ "$v" -ge "$1" ]; then out="$2"; fi
    shift 2
  done
  echo "$out"
}

# Consistency — distinct days touched, NOT volume. Calibrated to the stated
# weekend pace (~1–2 sessions/week): 2 days is a kept promise, not a bad week.
CONSISTENCY=$(band "$ACTIVE_DAYS" 1 4  2 6  3 7  4 8  5 9  6 10)

# The bands below are calibrated against this repo's OWN history, not invented:
# weeks of 2026-07-04 (99 commits / 66k lines / 90 lessons), 2026-07-11 (39 /
# 14k / 45) and a light week (1 / 1.9k / 0). A first pass used thresholds an
# order of magnitude lower and scored every real week a flat 10/10 — a rating
# with no headroom is not a rating. Recalibrate here if the pace shifts.

# Ship — built vs consumed. Zero commits is a zero here; the overall cap below
# is what stops a pure-reading week scoring respectably.
SHIP=$(band "$COMMITS" 1 3  3 5  6 6  13 7  30 8  60 9)
if [ "$COMMIT_DAYS" -ge 3 ] && [ "$SHIP" -lt 10 ]; then SHIP=$(( SHIP + 1 )); fi

# Depth — insertions into content/exercises/capstone.
DEPTH=$(band "$CONTENT_LINES" 1 3  500 5  2000 7  8000 9  25000 10)

# Speed — pace against the curriculum: new lessons landed, plus LeetCode
# throughput. Averaged so neither alone carries it.
SPEED_LESSON=$(band "$NEW_LESSONS" 1 3  3 5  6 7  15 9  80 10)
SPEED_LC=$(band "$LC_TOTAL" 1 3  3 5  6 7  11 8  21 9  35 10)
SPEED=$(( (SPEED_LESSON + SPEED_LC + 1) / 2 ))

OVERALL=$(( (SPEED + CONSISTENCY + DEPTH + SHIP + 2) / 4 ))
CAP_NOTE=""
# The rubric's standing rule: a week of reading with zero commits caps at 6.
if [ "$COMMITS" -eq 0 ] && [ "$OVERALL" -gt 6 ]; then
  OVERALL=6; CAP_NOTE=" _(capped — no commits)_"
fi

# --- Compose the section. Rating first, evidence under it. ---
if [ "$COMMITS" -gt 0 ]; then
  TOP_COMMITS="$(printf '%s' "$COMMIT_SUBJECTS" | head -5 | sed 's/^/  - /')"
else
  TOP_COMMITS="  - none"
fi
if [ "$NEW_LESSONS" -gt 0 ]; then
  NEW_LIST="$(printf '%s' "$NEW_LESSON_LIST" | head -8 | sed 's/^/  - `/;s/$/`/')"
else
  NEW_LIST="  - none"
fi

SECTION_FILE="$(mktemp)"
cat >"$SECTION_FILE" <<EOF

## Week ${WEEK_NUM} · ${START_DAY} → ${END_DAY}

**Overall: ${OVERALL}/10**${CAP_NOTE} — auto-scored from the week's evidence.

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Speed | ${SPEED}/10 | ${NEW_LESSONS} new lesson file(s) · ${LC_TOTAL} LeetCode solved |
| Consistency | ${CONSISTENCY}/10 | ${ACTIVE_DAYS} of 7 days active |
| Depth | ${DEPTH}/10 | ${CONTENT_LINES} lines added to content/exercises |
| Ship | ${SHIP}/10 | ${COMMITS} commit(s) across ${COMMIT_DAYS} day(s) |

**Evidence**
- LeetCode: **${LC_TOTAL}** solved across ${LC_DAYS} day(s)
- Commits: **${COMMITS}** across ${COMMIT_DAYS} day(s)
${TOP_COMMITS}
- New lessons:
${NEW_LIST}
- Matching engine: ${STAGE}

---
EOF

# --- Insert under the marker (newest week on top), replacing any prior run for
#     the same week so a re-dispatch is idempotent. ---
if ! grep -qF "$MARKER" "$REVIEW"; then
  echo "ERROR: marker not found in $REVIEW" >&2
  exit 1
fi
awk -v marker="$MARKER" -v hdr="## Week ${WEEK_NUM} · ${START_DAY}" -v sf="$SECTION_FILE" '
  index($0, marker) {
    print
    while ((getline line < sf) > 0) print line
    close(sf); after=1; next
  }
  # Drop a previous auto-written section for this same week: from its heading
  # up to and including the "---" that closes it.
  # CAUTION: this matches on the heading alone, so dispatching WEEK_START for a
  # week that was written BY HAND (Weeks 1–2) replaces that prose with scores.
  # Only re-dispatch weeks this job itself wrote.
  after && index($0, hdr) == 1 { skip=1; next }
  skip && $0 == "---" { skip=0; next }
  skip { next }
  { print }
' "$REVIEW" > "${REVIEW}.tmp" && mv "${REVIEW}.tmp" "$REVIEW"
rm -f "$SECTION_FILE"
echo "Wrote Week ${WEEK_NUM}: overall ${OVERALL}/10"

# --- Commit & push (rebase to survive races with the daily job / human commits). ---
git config user.name  "weekly-review-bot"
git config user.email "actions@users.noreply.github.com"
git add "$REVIEW"
if git diff --cached --quiet; then
  echo "No change to commit."
else
  git commit -m "weekly-review: Week ${WEEK_NUM} (${START_DAY}→${END_DAY}) — ${OVERALL}/10"
  for attempt in 1 2 3; do
    git pull --rebase --autostash origin "$(git rev-parse --abbrev-ref HEAD)" 2>/dev/null || true
    if git push; then echo "Pushed."; break; fi
    echo "Push attempt $attempt failed; retrying."
  done
fi

# --- Telegram (optional). ---
if [ -n "${TELEGRAM_BOT_TOKEN:-}" ] && [ -n "${TELEGRAM_CHAT_ID:-}" ]; then
  MSG_FILE="$(mktemp)"; trap 'rm -f "$MSG_FILE"' EXIT
  cat >"$MSG_FILE" <<EOF
📊 Week ${WEEK_NUM} review — ${START_DAY} → ${END_DAY}

OVERALL: ${OVERALL}/10

⚡ Speed        ${SPEED}/10
📅 Consistency  ${CONSISTENCY}/10
🔬 Depth        ${DEPTH}/10
🚢 Ship         ${SHIP}/10

🧩 LeetCode: ${LC_TOTAL} across ${LC_DAYS} day(s)
💾 Commits: ${COMMITS} across ${COMMIT_DAYS} day(s)
📚 New lessons: ${NEW_LESSONS}
🏗 Matching engine: ${STAGE}

Written to shubhransh/WEEKLY_REVIEW.md. Next week starts tomorrow — pick the plan tonight.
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
