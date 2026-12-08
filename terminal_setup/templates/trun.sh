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
Prints the first 400 and the last 400 lines of the merged output, saves the
full output under XDG_STATE_HOME/terminal/runs, and ends with "exit N" or
"background pid N log PATH".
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

head_lines=400
tail_lines=400

state_home=${XDG_STATE_HOME:-$HOME/.local/state}
runs="$state_home/terminal/runs"
mkdir -p "$runs" || refuse "cannot create $runs"
run_id="$(date -u +%Y%m%dT%H%M%SZ)-$$-$RANDOM"
log="$runs/$run_id.log"
{
  printf 'description: %s\n' "$description"
  printf 'folder: %s\n' "$PWD"
  printf 'async_after: %s\n' "$async_after"
  printf 'command: %s\n' "$command"
} > "$runs/$run_id.cmd"

set -m
bash --noprofile --norc -c 'trap "" HUP; exec bash --noprofile --norc -c "$1"' trun "$command" < /dev/null > "$log" 2>&1 &
pid=$!
set +m

ticks=$((async_after * 10))
tick=0
while [ "$tick" -lt "$ticks" ] && kill -0 "$pid" 2> /dev/null; do
  sleep 0.1
  tick=$((tick + 1))
done

if kill -0 "$pid" 2> /dev/null; then
  printf '[trun] still running after %s s; moved to the background\n' "$async_after"
  printf '[trun] read: tail -n 50 %s   stop: kill -- -%s\n' "$log" "$pid"
  printf 'background pid %s log %s\n' "$pid" "$log"
  exit 0
fi

wait "$pid"
status=$?

total=$(awk 'END { print NR }' "$log")
if [ "$total" -gt $((head_lines + tail_lines)) ]; then
  head -n "$head_lines" "$log"
  printf '[trun] %s lines omitted; full output: %s\n' "$((total - head_lines - tail_lines))" "$log"
  tail -n "$tail_lines" "$log"
else
  cat "$log"
fi
if [ -s "$log" ] && [ -n "$(tail -c 1 "$log")" ]; then
  printf '\n'
fi
printf '[trun] output saved: %s\n' "$log"
printf 'exit %s\n' "$status"
exit "$status"
