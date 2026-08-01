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
# ============================================================================
# THE BAR IS BACKTRACKED FROM THE TARGETS, NOT FROM COMFORT
# ============================================================================
# Targets (TARGET_MID / TARGET_TOP below):
#   - DE Shaw / Uber ....... interview-ready by 2027-02-01 (~6 months out)
#   - Jane Street .......... interview-ready by 2028-02-01 (the 1–2yr window)
#
# The nearer date is what binds. Everything here is calibrated so that a week
# which would NOT get you to the Feb-2027 bar cannot score respectably, no
# matter how busy it felt. Specifically:
#
#   1. LeetCode is NOT SCORED. At 794 solved / 1734 rating, volume is not the
#      gap; it never moves the number. It stays in the evidence block as
#      context only. A week of nothing-but-LeetCode scores 1/10, by design.
#   2. The MATCHING ENGINE is the heaviest weight. It is the portfolio piece
#      that gets the interview; curriculum authoring does not. Learning work
#      (lld/) earns partial flagship credit and is CAPPED AT 5 — studying is
#      not building.
#   3. A week that ships no matching-engine code CANNOT exceed 6, and one that
#      ships no code at all CANNOT exceed 1.
#   4. Letting the engine go stale for 6+ weeks caps the week at 4 outright.
#
# Recalibrate the bands here if the targets move. Do not soften them because a
# week "felt" productive — the point of an automatic score is that it does not
# negotiate.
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

# The two dates every score is measured against. Edit these and the whole
# rubric re-aims itself.
TARGET_MID="2027-02-01"; TARGET_MID_NAME="DE Shaw / Uber"
TARGET_TOP="2028-02-01"; TARGET_TOP_NAME="Jane Street"

# The flagship build — the thing that actually differentiates the application.
ENGINE_PATH="shubhransh/matching_engine"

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

# --- Runway. Weeks left to each target, measured from the week just scored.
#     This is the number that makes a wasted week concrete. ---
weeks_between() {  # weeks_between FROM TO -> whole weeks (never negative)
  local d=$(( ( $(date -d "$2" '+%s') - $(date -d "$1" '+%s') ) / 604800 ))
  [ "$d" -lt 0 ] && d=0
  echo "$d"
}
WEEKS_TO_MID="$(weeks_between "$END_DAY" "$TARGET_MID")"
WEEKS_TO_TOP="$(weeks_between "$END_DAY" "$TARGET_TOP")"

# --- LeetCode: read the daily auto-capture rows rather than re-querying the API.
#     The API only returns the ~40 most recent submissions, which can silently
#     under-count a busy week; the capture table is the already-recorded truth.
#     NOTE: collected for the evidence block only — it does NOT feed any score. ---
LC_TOTAL=0; LC_DAYS=0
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
  if [ "$N" -gt 0 ]; then LC_DAYS=$(( LC_DAYS + 1 )); fi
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

# Active days == days real work landed. A LeetCode solve does NOT make a day
# active; that was the old rubric's biggest leak (a week of one easy problem a
# day scored 9/10 on consistency while nothing got built).
ACTIVE_DAYS="$COMMIT_DAYS"

# --- Line counters. Insertions only — a refactor that moves 2k lines around
#     isn't a week of work. ---
added_lines() {  # added_lines <pathspec>...
  git log --no-merges --since="$SINCE" --until="$UNTIL" --numstat --pretty='' -- "$@" 2>/dev/null \
    | awk '$1 ~ /^[0-9]+$/ { s += $1 } END { print s+0 }' || echo 0
}

# Depth proxy: teaching material written. Reading leaves no trace in git.
CONTENT_LINES="$(added_lines '*/content/*' '*/exercises/*' '*/capstone/*')"

# Flagship: the matching engine itself, and (partial credit) the Stage-0 LLD
# study that gates it.
ENGINE_LINES="$(added_lines "$ENGINE_PATH/*")"
LLD_LINES="$(added_lines 'lld/*')"

# How long the flagship has been sitting untouched, in whole weeks.
ENGINE_LAST="$(git log -1 --date=short --pretty='%cd' -- "$ENGINE_PATH" 2>/dev/null || true)"
if [ -n "$ENGINE_LAST" ]; then
  ENGINE_STALE_WEEKS="$(weeks_between "$ENGINE_LAST" "$END_DAY")"
else
  ENGINE_LAST="never"; ENGINE_STALE_WEEKS=99
fi

# --- Curriculum pace: brand-new lesson files landed this week. ---
NEW_LESSON_LIST="$(git log --no-merges --since="$SINCE" --until="$UNTIL" \
  --diff-filter=A --name-only --pretty='' 2>/dev/null \
  | grep -E '/(content|exercises)/(day_|exercise_)[^/]*\.(py|md)$' | sort -u || true)"
NEW_LESSONS="$(printf '%s' "$NEW_LESSON_LIST" | grep -c . || true)"

# --- Matching-engine stage: the first unchecked box in the stage tracker. ---
#     Drop the parenthetical before truncating, so it can't cut mid-word.
STAGE="$(grep -m1 -E '^- \[ \] \*\*Stage [0-9]' "$PROGRESS" 2>/dev/null \
  | sed -E 's/^- \[ \] \*\*(Stage [0-9]+)\*\* — (.*)$/\1 — \2/; s/ \(.*$//' | cut -c1-90 || true)"
STAGE="${STAGE:-unknown}"

echo "Metrics: lc=$LC_TOTAL/${LC_DAYS}d commits=$COMMITS/${COMMIT_DAYS}d lines=$CONTENT_LINES" \
     "engine=$ENGINE_LINES lld=$LLD_LINES new=$NEW_LESSONS stale=${ENGINE_STALE_WEEKS}w"

# ============================================================================
# SCORING
# ============================================================================
# `band VALUE t1 s1 t2 s2 ...` = the score for the highest threshold VALUE
# clears; 0 if it clears none. Thresholds ascending.
band() {
  local v="$1"; shift; local out=0
  while [ "$#" -ge 2 ]; do
    if [ "$v" -ge "$1" ]; then out="$2"; fi
    shift 2
  done
  echo "$out"
}

# --- FLAGSHIP (weight 4) — did the thing that gets the offer move? ---------
# Real engine code is the only route to 6+. Study work tops out at 5 however
# much of it there is: 8000 lines of lesson-reading is still not a matching
# engine, and a rubric that can't say so is useless.
FL_ENGINE=$(band "$ENGINE_LINES" 1 4  100 6  400 8  1200 9  3000 10)
FL_STUDY=$(band "$LLD_LINES"     1 2  500 3  2000 4  8000 5)
FLAGSHIP=$(( FL_ENGINE > FL_STUDY ? FL_ENGINE : FL_STUDY ))

# --- SHIP (weight 2) — raw output that landed in git. ----------------------
SHIP=$(band "$COMMITS" 1 2  4 3  10 5  25 6  50 8  90 9  140 10)
if [ "$COMMIT_DAYS" -ge 4 ] && [ "$SHIP" -lt 10 ]; then SHIP=$(( SHIP + 1 )); fi

# --- DEPTH (weight 2) — teaching material actually written. ----------------
DEPTH=$(band "$CONTENT_LINES" 1 1  800 3  3000 5  10000 7  25000 8  50000 9  90000 10)

# --- CONSISTENCY (weight 2) — days real work landed, out of 7. -------------
# Two days a week is the floor the Feb-2027 date requires, not a good week.
CONSISTENCY=$(band "$ACTIVE_DAYS" 1 2  2 4  3 6  4 7  5 8  6 9  7 10)

# --- SPEED (weight 1) — pace against the curriculum. -----------------------
# New lesson files only. LeetCode used to live here and is deliberately gone:
# it is reported beside this row for context but contributes nothing. Weight 1
# because curriculum pace is the least load-bearing signal against the targets.
SPEED=$(band "$NEW_LESSONS" 1 3  3 5  6 7  15 9  80 10)

# Weighted mean over a total weight of 11, rounded. Flagship alone is 4/11.
WSUM=$(( 4 * FLAGSHIP + 1 * SPEED + 2 * CONSISTENCY + 2 * DEPTH + 2 * SHIP ))
OVERALL=$(( (2 * WSUM + 11) / 22 ))

# --- Caps. Each one is a statement about the targets, not a penalty knob. ---
CAP_NOTES=""
apply_cap() {  # apply_cap MAX "reason"
  if [ "$OVERALL" -gt "$1" ]; then
    OVERALL="$1"
    CAP_NOTES="${CAP_NOTES}${CAP_NOTES:+; }capped at $1 — $2"
  fi
}
[ "$ENGINE_STALE_WEEKS" -ge 6 ] && apply_cap 4 "flagship untouched ${ENGINE_STALE_WEEKS} weeks"
[ "$ENGINE_LINES" -eq 0 ]       && apply_cap 6 "no matching-engine code shipped"
[ "$COMMIT_DAYS" -lt 2 ]        && apply_cap 5 "worked on fewer than 2 days"
[ "$COMMITS" -eq 0 ]            && apply_cap 1 "nothing shipped"

# A week with literally no recorded activity is a 0. A week with *some* trace
# floors at 1 — but 1 is where LeetCode-only weeks live, and that is the point.
if [ "$COMMITS" -eq 0 ] && [ "$LC_TOTAL" -eq 0 ]; then
  OVERALL=0
elif [ "$OVERALL" -lt 1 ]; then
  OVERALL=1
fi

CAP_LINE=""
[ -n "$CAP_NOTES" ] && CAP_LINE=" _(${CAP_NOTES})_"

# --- Verdict: what this week means against the deadline, in plain words. ---
if   [ "$OVERALL" -ge 9 ]; then
  VERDICT="${TARGET_TOP_NAME} pace. This is the week to repeat — it is the first shape that survives their bar."
elif [ "$OVERALL" -ge 7 ]; then
  VERDICT="${TARGET_MID_NAME} pace, not ${TARGET_TOP_NAME} pace. Good enough for ${TARGET_MID}; not for ${TARGET_TOP}."
elif [ "$OVERALL" -ge 5 ]; then
  VERDICT="Below the pace ${WEEKS_TO_MID} weeks to ${TARGET_MID_NAME} requires. On this trajectory you interview under-prepared."
elif [ "$OVERALL" -ge 3 ]; then
  VERDICT="Off-pace. Nothing here is something you could put in front of an interviewer."
elif [ "$OVERALL" -ge 1 ]; then
  VERDICT="A wasted week. ${WEEKS_TO_MID} weeks left to ${TARGET_MID_NAME} and one of them is gone."
else
  VERDICT="Zero. This week did not happen."
fi

# --- Gap list: the specific things that were missing, worst first. ---------
GAPS=""
add_gap() { GAPS="${GAPS}- $1"$'\n'; }
[ "$ENGINE_LINES" -eq 0 ] && add_gap "**Ship matching-engine code.** Untouched since ${ENGINE_LAST} (${ENGINE_STALE_WEEKS}w). Nothing above 6 is reachable until this moves — it is the portfolio piece, the curriculum is not."
[ "$COMMIT_DAYS" -lt 2 ] && add_gap "**Work on ≥2 distinct days.** ${COMMIT_DAYS} this week. One session a week does not reach ${TARGET_MID} in ${WEEKS_TO_MID} weeks."
[ "$COMMITS" -lt 10 ] && [ "$COMMITS" -gt 0 ] && add_gap "**Land ≥10 commits** (this week: ${COMMITS}) — that is the Ship 5/10 line."
[ "$CONTENT_LINES" -lt 3000 ] && add_gap "**Write ≥3000 lines of content/exercises** (this week: ${CONTENT_LINES}). Reading leaves no trace; only writing proves the theory landed."
[ "$LC_TOTAL" -gt 0 ] && [ "$COMMITS" -eq 0 ] && add_gap "**LeetCode is not the gap.** ${LC_TOTAL} solved this week bought exactly 0 points. 794 solved at 1734 already — more volume is not what ${TARGET_TOP_NAME} is testing."
[ -z "$GAPS" ] && GAPS="- Nothing missing on the mechanical measures. Raise the bar manually if this felt easy."$'\n'

# --- Track record so far (this week included), parsed back out of the file.
#     Only auto-written weeks carry the "**Overall: N/10**" line, so the
#     hand-written Weeks 1–2 are excluded by construction. ---
PRIOR="$(awk -v hdr="## Week ${WEEK_NUM} · ${START_DAY}" '
    index($0, hdr) == 1 { skip = 1; next }
    skip && $0 == "---" { skip = 0; next }
    skip { next }
    { print }' "$REVIEW" 2>/dev/null \
  | awk 'match($0, /^\*\*Overall: [0-9]+\/10/) { n = $0; sub(/^\*\*Overall: /, "", n); sub(/\/10.*/, "", n); print n }' || true)"
RECORD="$(printf '%s\n%s\n' "$PRIOR" "$OVERALL" | grep -E '^[0-9]+$' \
  | awk '{ n++; s += $1; if ($1 >= 7) mid++; if ($1 >= 9) top++ }
         END { printf "%d week%s scored · mean %.1f/10 · %d at target pace (≥7) · %d at top pace (≥9)",
                      n, (n == 1 ? "" : "s"), (n ? s/n : 0), mid+0, top+0 }')"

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

**Overall: ${OVERALL}/10**${CAP_LINE}

> ${VERDICT}

**Runway:** ${WEEKS_TO_MID} weeks to ${TARGET_MID_NAME} (${TARGET_MID}) · ${WEEKS_TO_TOP} weeks to ${TARGET_TOP_NAME} (${TARGET_TOP})
**Track record:** ${RECORD}

| Attribute | Score | Measured on |
|-----------|-------|-------------|
| Flagship | ${FLAGSHIP}/10 | ${ENGINE_LINES} lines into \`${ENGINE_PATH}/\` · ${LLD_LINES} into \`lld/\` |
| Speed | ${SPEED}/10 | ${NEW_LESSONS} new lesson file(s) · ${LC_TOTAL} LeetCode _(not scored)_ |
| Consistency | ${CONSISTENCY}/10 | ${ACTIVE_DAYS} of 7 days active |
| Depth | ${DEPTH}/10 | ${CONTENT_LINES} lines added to content/exercises |
| Ship | ${SHIP}/10 | ${COMMITS} commit(s) across ${COMMIT_DAYS} day(s) |

_Weighted ×4 / ×1 / ×2 / ×2 / ×2 — see the rubric at the top of this file._

**What was missing**
${GAPS}
**Evidence**
- Commits: **${COMMITS}** across ${COMMIT_DAYS} day(s)
${TOP_COMMITS}
- New lessons: ${NEW_LESSONS}
${NEW_LIST}
- Matching engine: ${STAGE} — last touched ${ENGINE_LAST} (${ENGINE_STALE_WEEKS}w ago)
- LeetCode: ${LC_TOTAL} solved across ${LC_DAYS} day(s) — _not scored, not the gap_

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
📊 Week ${WEEK_NUM} — ${START_DAY} → ${END_DAY}

OVERALL: ${OVERALL}/10${CAP_NOTES:+  (${CAP_NOTES})}

${VERDICT}

⏳ ${WEEKS_TO_MID} weeks to ${TARGET_MID_NAME} · ${WEEKS_TO_TOP} to ${TARGET_TOP_NAME}
📈 ${RECORD}

🏗 Flagship    ×4  ${FLAGSHIP}/10
⚡ Speed       ×1  ${SPEED}/10
📅 Consistency ×2  ${CONSISTENCY}/10
🔬 Depth       ×2  ${DEPTH}/10
🚢 Ship        ×2  ${SHIP}/10

Engine: ${STAGE}
Last touched ${ENGINE_LAST} (${ENGINE_STALE_WEEKS}w ago)
LeetCode ${LC_TOTAL} — not scored.

What was missing:
${GAPS}
Next week starts tomorrow. Pick the plan tonight.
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
