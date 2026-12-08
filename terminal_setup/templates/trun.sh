#!/usr/bin/env bash
set -u

usage() {
  cat <<'EOF'
usage: trun [-d DESCRIPTION] [-a SECONDS] [--] COMMAND

Runs COMMAND with bash -c in a new shell in the current folder.
  -d DESCRIPTION  a short description, saved with the run
  -a SECONDS      async_after: move the command to the background after
                  this many seconds, 0 to 3600 (default 120; 0 starts it
                  in the background at once)
The first line states the result: "[trun] exit N | L lines, B bytes | saved
PATH" or "[trun] background pid N | log PATH". Then come at most 400 lines and
12000 bytes from the head and the same from the tail of the merged output,
with one marker line for what is left out. The full output is saved under
XDG_STATE_HOME/terminal/runs. The last line is "exit N" or "background pid N
log PATH". Stop a background run and every program it started with
kill -- -N (N is its process group).
  TRUN_LINES      lines from the head and from the tail (default 400)
  TRUN_MAX_BYTES  bytes from the head and the tail together (default 24000)
Inside Claude Code, set the Bash tool timeout above async_after and keep
async_after at most 590, or Claude moves trun to its own background task.
EOF
}

refuse() {
  printf 'trun: %s\nusage: trun -a SECONDS -d DESCRIPTION -- COMMAND (see trun --help)\n' "$1" >&2
  exit 2
}

description=""
async_after=120
while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    -d) [ $# -ge 2 ] || refuse "-d needs a description"; description=$2; shift 2 ;;
    -a) [ $# -ge 2 ] || refuse "-a needs async_after seconds"; async_after=$2; shift 2 ;;
    --) shift; break ;;
    -*) refuse "unknown option $1" ;;
    *) break ;;
  esac
done

case "$async_after" in
  ''|*[!0-9]*) refuse "async_after must be a whole number of seconds from 0 to 3600, not '$async_after'" ;;
esac
if [ "${#async_after}" -gt 4 ] || [ "$((10#$async_after))" -gt 3600 ]; then
  refuse "async_after must be a whole number of seconds from 0 to 3600, not '$async_after'"
fi
async_after=$((10#$async_after))

[ $# -eq 1 ] || refuse "give the command as one argument"
command=$1
[ -n "$command" ] || refuse "the command is empty"

whole_number() {
  case "$2" in
    ''|*[!0-9]*) refuse "$1 must be a whole number, not '$2'" ;;
  esac
  [ "${#2}" -le 9 ] || refuse "$1 is too large: '$2'"
}
side_lines=${TRUN_LINES:-400}
whole_number TRUN_LINES "$side_lines"
side_lines=$((10#$side_lines))
max_bytes=${TRUN_MAX_BYTES:-24000}
whole_number TRUN_MAX_BYTES "$max_bytes"
max_bytes=$((10#$max_bytes))
side_bytes=$((max_bytes / 2))

state_home=${XDG_STATE_HOME:-}
case "$state_home" in
  /*) ;;
  *) state_home="" ;;
esac
case "$(uname -s 2>/dev/null)" in
  MINGW* | MSYS* | CYGWIN*)
    if [ -n "${LOCALAPPDATA:-}" ]; then
      state_home=$(cygpath -u "$LOCALAPPDATA") || refuse "cannot read LOCALAPPDATA ($LOCALAPPDATA) as a folder"
    fi
    ;;
esac
if [ -z "$state_home" ]; then
  case "${HOME:-}" in
    /*) state_home="$HOME/.local/state" ;;
    *) refuse "set HOME or XDG_STATE_HOME to an absolute folder; neither is one, so trun has no place for its logs" ;;
  esac
fi
runs="$state_home/terminal/runs"
mkdir -p "$runs" || refuse "cannot create $runs"
run_id="$(date -u +%Y%m%dT%H%M%SZ)-$$-$RANDOM"
log="$runs/$run_id.log"
set -m
bash --noprofile --norc -c 'trap "" HUP; exec bash --noprofile --norc -c -- "$1"' trun "$command" < /dev/null > "$log" 2>&1 &
pid=$!
set +m
{
  printf 'description: %s\n' "$description"
  printf 'folder: %s\n' "$PWD"
  printf 'async_after: %s\n' "$async_after"
  printf 'pid: %s\n' "$pid"
  printf 'command: %s\n' "$command"
} > "$runs/$run_id.cmd"

ticks=$((async_after * 10))
tick=0
while [ "$tick" -lt "$ticks" ] && kill -0 "$pid" 2> /dev/null; do
  sleep 0.1
  tick=$((tick + 1))
done

if kill -0 "$pid" 2> /dev/null; then
  printf '[trun] background pid %s | log %s\n' "$pid" "$log"
  printf '[trun] still running after %s s; moved to the background\n' "$async_after"
  printf '[trun] read: tail -n 50 %s   stop: kill -- -%s\n' "$log" "$pid"
  printf 'background pid %s log %s\n' "$pid" "$log"
  exit 0
fi

wait "$pid"
status=$?

total_lines=$(LC_ALL=C awk 'END { print NR }' "$log")
total_bytes=$(LC_ALL=C wc -c < "$log" | tr -d ' ')

ends_open() {
  [ -s "$log" ] && [ -n "$(tail -c 1 "$log")" ]
}

printf '[trun] exit %s | %s lines, %s bytes | saved %s\n' "$status" "$total_lines" "$total_bytes" "$log"

if [ "$total_lines" -le $((side_lines * 2)) ] && [ "$total_bytes" -le "$max_bytes" ]; then
  cat "$log"
  if ends_open; then
    printf '\n'
  fi
else
  head_text=$(LC_ALL=C awk -v n="$side_lines" -v max="$side_bytes" '
    NR > n { exit }
    {
      size = length($0) + 1
      if (used + size > max) {
        if (NR == 1) { print substr($0, 1, max); used = max }
        exit
      }
      print
      used += size
      full = NR
    }
    END { printf "@@ %d %d", full, used }
  ' "$log")
  head_count=${head_text##*@@ }
  head_full=${head_count% *}
  head_used=${head_count#* }
  head_body=${head_text%@@ *}

  room=$((total_lines - head_full))
  [ "$room" -le "$side_lines" ] || room=$side_lines
  tail_text=$(tail -n "$room" "$log" | LC_ALL=C awk -v max="$side_bytes" '
    { line[NR] = $0 }
    END {
      start = NR + 1
      for (i = NR; i >= 1; i--) {
        size = length(line[i]) + 1
        if (used + size > max) break
        used += size
        start = i
      }
      if (start > NR && NR >= 1 && max > 0) {
        size = length(line[NR])
        print substr(line[NR], size - max + 1)
        used = max
        start = NR
        full = 0
      } else {
        full = NR - start + 1
      }
      for (i = start; i <= NR && full > 0; i++) print line[i]
      printf "@@ %d %d", full, used
    }
  ')
  tail_count=${tail_text##*@@ }
  tail_full=${tail_count% *}
  tail_used=${tail_count#* }
  tail_body=${tail_text%@@ *}

  partial=0
  if [ "$head_full" -eq 0 ] && [ "$head_used" -gt 0 ]; then
    partial=1
  fi
  if [ "$tail_full" -eq 0 ] && [ "$tail_used" -gt 0 ] && { [ "$total_lines" -gt 1 ] || [ "$partial" -eq 0 ]; }; then
    partial=$((partial + 1))
  fi
  printf '%s' "$head_body"
  printf '[trun] %s lines, %s bytes omitted; full output: %s\n' \
    "$((total_lines - head_full - tail_full - partial))" "$((total_bytes - head_used - tail_used))" "$log"
  printf '%s' "$tail_body"
fi
printf '[trun] output saved: %s\n' "$log"
printf 'exit %s\n' "$status"
exit "$status"
