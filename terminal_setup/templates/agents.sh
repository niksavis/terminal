#!/usr/bin/env bash
set -uo pipefail

INSTALLED_REF="__SETUP_REF__"
USAGE="usage: agents <status|update|install|uninstall> [--wsl|--win] [--force]"
CMD="update"
TARGET="all"
FORCE=0
for arg in "$@"; do
  case "$arg" in
    status | update | install | uninstall) CMD="$arg" ;;
    --wsl | --win) TARGET="$arg" ;;
    --force | -f) FORCE=1 ;;
    --version)
      echo "agents $INSTALLED_REF"
      exit 0
      ;;
    -h | --help)
      echo "$USAGE"
      exit 0
      ;;
    *)
      echo "agents: unknown argument '$arg'" >&2
      echo "$USAGE" >&2
      exit 2
      ;;
  esac
done

export PATH="$HOME/.local/bin:$PATH"
CODEX_DIR="${CODEX_HOME:-$HOME/.codex}"
NAMES=(claude codex daemon copilot)
label() {
  case "$1" in
    claude) echo "Claude Code" ;;
    codex) echo "Codex" ;;
    daemon) echo "Codex daemon" ;;
    copilot) echo "Copilot CLI" ;;
  esac
}
npm_package() {
  case "$1" in
    claude) echo "__NPM_CLAUDE__" ;;
    codex) echo "__NPM_CODEX__" ;;
    copilot) echo "__NPM_COPILOT__" ;;
  esac
}
put() { printf -v "$1_$2" '%s' "$3"; }
get() {
  local var="$1_$2"
  printf '%s' "${!var:-${3:-}}"
}
FAILED=()
NESTED="${AGENTS_NESTED:-}"
SIDE="Linux"
IS_WSL=0
if grep -qi microsoft /proc/version 2>/dev/null; then
  IS_WSL=1
  SIDE="WSL"
elif [[ "$(uname -s)" == Darwin ]]; then
  SIDE="macOS"
fi

say() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
report() {
  if [[ -n "${AGENTS_REPORT:-}" ]]; then
    printf '%s\n' "$*" >>"$AGENTS_REPORT"
  fi
  return 0
}
step() {
  local name="$1"
  shift
  say "$name"
  if "$@"; then
    echo "$name: done"
  else
    echo "!! $name failed"
    FAILED+=("$name")
  fi
}
semver() { grep -oE '[0-9]+\.[0-9]+\.[0-9]+(-(alpha|beta|rc)(\.[0-9]+)*)?' | head -1; }

locate() {
  local found
  found="$(command -v "$1" 2>/dev/null)" || return 1
  case "$found" in /mnt/*) return 1 ;; esac
  printf '%s\n' "$found"
}
has() { locate "$1" >/dev/null; }

origin() {
  local found real prefix
  found="$(locate "$1")" || {
    echo missing
    return
  }
  real="$(readlink -f "$found" 2>/dev/null || printf '%s' "$found")"
  case "$real" in */node_modules/*)
    echo npm
    return
    ;;
  esac
  case "$real" in */Cellar/* | */Caskroom/*)
    echo brew
    return
    ;;
  esac
  if command -v brew >/dev/null 2>&1; then
    prefix="$(brew --prefix 2>/dev/null)"
    if [[ -n "$prefix" && "$real" == "$prefix"/* ]]; then
      echo brew
      return
    fi
  fi
  echo native
}

brew_name() {
  local real
  real="$(readlink -f "$(locate "$1")" 2>/dev/null)"
  if [[ "$real" =~ /(Cellar|Caskroom)/([^/]+)/ ]]; then
    echo "${BASH_REMATCH[2]}"
  else
    echo "$1"
  fi
}

refuse() {
  local agent="$1" how="$2" verb="$3" fix
  if [[ "$how" == npm && "$verb" == uninstall ]]; then
    fix="npm uninstall -g $(npm_package "$agent")"
  elif [[ "$how" == npm ]]; then
    fix="npm install -g $(npm_package "$agent")@latest"
  elif [[ "$verb" == uninstall ]]; then
    fix="brew uninstall $(brew_name "$agent")"
  else
    fix="brew upgrade $(brew_name "$agent")"
  fi
  echo "!! $(label "$agent") is a $how install, so agents does not $verb it. Run: $fix"
  return 1
}

cur() {
  local found
  found="$(locate "$1")" || return 0
  "$found" --version 2>/dev/null | semver
}
cur_daemon() { readlink "$CODEX_DIR/packages/app-server-daemon/current" 2>/dev/null | sed 's#.*/##' | semver; }

fetch() { curl -fsSL --max-time 15 "$@" 2>/dev/null; }
latest_claude() {
  local channel
  channel="$(grep -oE '"autoUpdatesChannel" *: *"(stable|latest)"' "$HOME/.claude/settings.json" 2>/dev/null | grep -oE '(stable|latest)"$' | tr -d '"')"
  fetch "__CLAUDE_LATEST_URL__/${channel:-latest}" | semver
}
latest_codex() { fetch "__CODEX_LATEST_URL__" | grep -oE '"tag_name" *: *"[^"]*"' | semver; }
latest_copilot() { curl -fsSI --max-time 15 "__COPILOT_LATEST_URL__" 2>/dev/null | grep -i '^location:' | semver; }

at_least() {
  local a="${1%%-*}" b="${2%%-*}" i x y
  local -a left right
  IFS=. read -r -a left <<<"$a"
  IFS=. read -r -a right <<<"$b"
  for i in 0 1 2; do
    x="${left[i]:-0}"
    y="${right[i]:-0}"
    ((10#$x > 10#$y)) && return 0
    ((10#$x < 10#$y)) && return 1
  done
  [[ "$1" == *-* || "$2" != *-* ]]
}

state() {
  local installed="$1" latest="$2"
  if [[ -z "$installed" ]]; then
    echo missing
  elif [[ -z "$latest" ]]; then
    echo unknown
  elif [[ "$installed" == "$latest" ]] || at_least "$installed" "$latest"; then
    echo ok
  else
    echo update
  fi
}

check_all() {
  local name
  put NEW claude "$(latest_claude)"
  put NEW codex "$(latest_codex)"
  put NEW copilot "$(latest_copilot)"
  put NEW daemon "$(get NEW codex)"
  put CUR claude "$(cur claude)"
  put CUR codex "$(cur codex)"
  put CUR copilot "$(cur copilot)"
  put CUR daemon "$(cur_daemon)"
  put ORIGIN claude "$(origin claude)"
  put ORIGIN codex "$(origin codex)"
  put ORIGIN copilot "$(origin copilot)"
  put ORIGIN daemon native
  for name in "${NAMES[@]}"; do
    case "$(get ORIGIN "$name")" in
      npm | brew) put ST "$name" "$(get ORIGIN "$name")" ;;
      *) put ST "$name" "$(state "$(get CUR "$name")" "$(get NEW "$name")")" ;;
    esac
  done
}

changes_only() { [[ -n "${AGENTS_CHANGES_ONLY:-}" ]]; }
any_not_ok() {
  local name
  for name in "${NAMES[@]}"; do
    [[ "$(get ST "$name")" != ok ]] && return 0
  done
  return 1
}

print_table() {
  local name color
  if changes_only && ! any_not_ok; then
    return
  fi
  printf '%-8s %-12s %-12s %s\n' agent installed latest state
  for name in "${NAMES[@]}"; do
    if changes_only && [[ "$(get ST "$name")" == ok ]]; then
      continue
    fi
    case "$(get ST "$name")" in
      ok) color=32 ;;
      unknown) color=31 ;;
      *) color=33 ;;
    esac
    local shown="$name"
    if [[ "$name" == daemon ]]; then
      shown="  daemon"
    fi
    printf '%-8s %-12s %-12s \033[%sm%s\033[0m\n' "$shown" "$(get CUR "$name" '-')" "$(get NEW "$name" '?')" "$color" "$(get ST "$name")"
  done
}

VERSION_NAME='^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z._-]+)?$'
COPILOT_FOLDER='^[0-9]+\.[0-9]+\.[0-9]+(-[0-9]{1,4})?$'
physical() { (CDPATH='' cd -P -- "$1" 2>/dev/null && pwd -P); }

install_base() {
  case "$1" in
    claude) echo "$HOME/.local/share/claude" ;;
    codex) echo "$CODEX_DIR/packages/standalone" ;;
    daemon) echo "$CODEX_DIR/packages/app-server-daemon" ;;
    copilot) echo "${XDG_CACHE_HOME:-$HOME/.cache}/copilot/pkg" ;;
  esac
}
versions_dir() {
  local base
  base="$(install_base "$1")"
  case "$1" in
    claude) echo "$base/versions" ;;
    copilot)
      case "$(uname -m)" in
        aarch64 | arm64) echo "$base/linux-arm64" ;;
        *) echo "$base/linux-x64" ;;
      esac
      ;;
    *) echo "$base/releases" ;;
  esac
}
owned_dir() {
  local base
  base="$(install_base "$1")"
  [[ ! -L "$base" && ! -L "$(versions_dir "$1")" ]] || return 1
  case "$1" in
    codex | daemon) [[ ! -L "$CODEX_DIR/packages" ]] || return 1 ;;
    copilot) [[ "$base" == /* && ! -L "${base%/*}" ]] || return 1 ;;
  esac
  physical "$(versions_dir "$1")"
}

copilot_answer() {
  local found
  found="$(locate copilot)" || return 1
  "$found" "$@" --version 2>/dev/null </dev/null 9>&- |
    grep -oE '[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z._-]*[0-9A-Za-z])?' | head -1
}
copilot_built_in() { copilot_answer --no-auto-update; }
copilot_version() {
  local root="$1" runs built_in
  [[ -z "${COPILOT_CLI_DIST_DIR:-}${COPILOT_PKG_CACHE_HOME:-}${COPILOT_CACHE_HOME:-}" ]] || return 1
  [[ "$(origin copilot)" == native ]] || return 1
  runs="$(copilot_answer)"
  built_in="$(copilot_built_in)"
  [[ "$runs" =~ $VERSION_NAME && "$built_in" =~ $VERSION_NAME ]] || return 1
  [[ -r "$root/$runs/index.js" && ! -L "$root/$runs" ]] || return 1
  printf '%s\n' "$runs"
}

selected_version() {
  local agent="$1" root="$2" link target
  if [[ "$agent" == copilot ]]; then
    copilot_version "$root"
    return
  fi
  link="$(install_base "$agent")/current"
  if [[ "$agent" == claude ]]; then
    link="$HOME/.local/bin/claude"
  fi
  target="$(readlink "$link" 2>/dev/null)" || return 1
  case "$target" in
    /*) ;;
    *) target="$(dirname "$link")/$target" ;;
  esac
  target="${target%/}"
  [[ "$(physical "${target%/*}")" == "$root" && "${target##*/}" =~ $VERSION_NAME ]] || return 1
  [[ -e "$root/${target##*/}" && ! -L "$root/${target##*/}" ]] || return 1
  printf '%s\n' "${target##*/}"
}

answers() {
  local path="$1" bin
  for bin in "$path/bin/codex" "$path/codex" "$path"; do
    if [[ -f "$bin" && -x "$bin" ]]; then
      [[ "$("$bin" --version 2>/dev/null </dev/null 9>&- | semver)" == "$(semver <<<"${path##*/}")" ]]
      return
    fi
  done
  return 1
}

older() {
  local left right
  if [[ "${1%%-*}" != "${2%%-*}" ]]; then
    at_least "$2" "$1"
    return
  fi
  [[ "$1" == *-* ]] || return 1
  [[ "$2" == *-* ]] || return 0
  left="${1#*-}"
  right="${2#*-}"
  [[ "$left" =~ ^[0-9]{1,9}$ && "$right" =~ ^[0-9]{1,9}$ ]] && ((10#$left < 10#$right))
}
old_copilot_versions() {
  local root="$1" keep="$2" path name built_in=""
  local -a folders=()
  for path in "$root"/*; do
    name="${path##*/}"
    [[ "$name" =~ $COPILOT_FOLDER && -d "$path" && ! -L "$path" ]] && folders+=("$name")
  done
  ((${#folders[@]})) || return 0
  if [[ -n "$keep" ]]; then
    built_in="$(copilot_built_in)"
    [[ -n "$built_in" ]] || return 0
  else
    for name in "${folders[@]}"; do
      if [[ -z "$keep" ]] || older "$keep" "$name"; then
        keep="$name"
      fi
    done
  fi
  for name in "${folders[@]}"; do
    if [[ "$name" != "$built_in" ]] && older "$name" "$keep"; then
      printf '%s\n' "$name"
    fi
  done
}

old_versions() {
  local agent="$1" root="$2" keep="$3" path name target
  if [[ "$agent" == copilot ]]; then
    old_copilot_versions "$root" "$keep"
    return
  fi
  target="${keep#"$(semver <<<"$keep")"}"
  for path in "$root"/*; do
    name="${path##*/}"
    [[ "$name" =~ $VERSION_NAME && ! -L "$path" && "$name" != "$keep" ]] || continue
    if [[ "$agent" != claude ]]; then
      [[ -d "$path" && "$name" == *"$target" ]] || continue
    elif [[ ! -f "$path" || "${keep%%-*}" == "$name" ]] || { [[ -n "$keep" ]] && ! at_least "$keep" "$name"; }; then
      continue
    fi
    printf '%s\n' "$name"
  done
}

size_kb() { du -sk -- "$1" 2>/dev/null | awk '{ print $1 + 0 }'; }
human() {
  LC_ALL=C awk -v kb="$1" 'BEGIN {
    if (kb >= 1048576) printf "%.1f GB\n", kb / 1048576
    else if (kb >= 1024) printf "%.0f MB\n", kb / 1024
    else printf "%d KB\n", kb
  }'
}

mounted_paths() {
  awk '{
    path = $5
    gsub(/\\040/, " ", path)
    gsub(/\\011/, "\t", path)
    gsub(/\\012/, "\n", path)
    gsub(/\\134/, "\\", path)
    print path
  }' "$1"
}

paths_in_use() {
  local process name
  [[ -L /proc/self/exe ]] || return 1
  if grep -Eq '(^|[ ,])hidepid=[^0, ]' /proc/self/mountinfo; then
    return 1
  fi
  mounted_paths /proc/self/mountinfo || return 1
  for process in /proc/[0-9]*; do
    readlink "$process/exe" 2>/dev/null && continue
    name="$(cat "$process/comm" 2>/dev/null)" || continue
    case "$name" in
      claude* | codex* | rg | bwrap | [0-9]*.[0-9]*.[0-9]*) ;;
      *) continue ;;
    esac
    if [[ -d "$process" ]] && ! grep -Eq '^State:[[:space:]]*Z' "$process/status" 2>/dev/null; then
      return 1
    fi
  done
}

copilot_paths_in_use() {
  local root="$1" process program folder loaded shown='/pkg/linux-(x64|arm64)/[0-9][0-9A-Za-z._-]*'
  loaded="$(
    grep -aHoE -- "$shown" /proc/[0-9]*/maps 2>/dev/null
    grep -ahoE -- "$shown" /proc/[0-9]*/cmdline 2>/dev/null
  )"
  for process in /proc/[0-9]*; do
    if ! program="$(readlink "$process/exe" 2>/dev/null)"; then
      case "$(tr '\0' ' ' 2>/dev/null <"$process/cmdline")" in *copilot*) return 1 ;; esac
      continue
    fi
    folder="$(readlink "$process/cwd" 2>/dev/null)"
    case "$folder" in */pkg/linux-*/*)
      printf '%s\n' "$folder"
      folder="${folder##*/pkg/linux-}"
      printf '%s\n' "$root/${folder#*/}"
      ;;
    esac
    case "$program" in */copilot | */"copilot (deleted)") ;; *) continue ;; esac
    if [[ -d "$process" && $'\n'"$loaded" != *$'\n'"$process/maps:"* ]]; then
      return 1
    fi
  done
  while IFS= read -r program; do
    printf '%s\n' "$root/${program##*/}"
  done <<<"$loaded"
}
used_paths() {
  paths_in_use || return 1
  [[ "$1" != copilot ]] || copilot_paths_in_use "$2"
}

version_in_use() {
  local agent="$1" root="$2" name="$3" used="$4" line lock pid
  while IFS= read -r line; do
    case "$line" in "$root/$name" | "$root/$name/"* | "$root/$name "*) return 0 ;; esac
  done <<<"$used"
  [[ "$agent" == claude ]] || return 1
  for lock in "$HOME/.local/state/claude/locks/$name.lock" "$HOME/.local/state/claude/locks/$name#"*.lock; do
    pid="$(sed -n 's/.*"pid" *: *\([0-9][0-9]*\).*/\1/p' "$lock" 2>/dev/null | head -1)"
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      return 0
    fi
  done
  return 1
}

lock_install() {
  local lock="$1/install.lock"
  [[ ! -L "$lock" ]] || return 1
  if command -v flock >/dev/null 2>&1; then
    { exec 9>>"$lock"; } 2>/dev/null && flock -w 5 9
  else
    mkdir "$lock.d" 2>/dev/null || return 1
    LOCK_DIR="$lock.d"
    trap 'rm -f "$LOCK_DIR/pid" "$LOCK_DIR/started_at"; rmdir "$LOCK_DIR"' EXIT
    sh -c 'echo "$PPID"' >"$LOCK_DIR/pid"
    date +%s >"$LOCK_DIR/started_at"
  fi
}

delete_old() (
  agent="$1"
  title="$(label "$agent") ($SIDE)"
  root="$(owned_dir "$agent")" || {
    if [[ -e "$(versions_dir "$agent")" ]]; then
      echo "!! $title: the install folder is a link, so agents deletes no old version"
    fi
    exit 0
  }
  keep="$(selected_version "$agent" "$root")" || keep=""
  old="$(old_versions "$agent" "$root" "$keep")"
  [[ -n "$old" ]] || exit 0
  if [[ "$agent" == codex || "$agent" == daemon ]] && ! lock_install "$(install_base "$agent")"; then
    echo "$title: an installer holds the lock, so agents keeps the old versions: $(join_lines "$old")"
    exit 0
  fi
  if [[ -z "$keep" || "$(selected_version "$agent" "$root")" != "$keep" || -e "$(install_base "$agent")/.migration-current" ]]; then
    echo "!! $title: the version in use cannot be read, so agents deletes no old version in $root"
    exit 0
  fi
  if [[ "$agent" != copilot ]] && ! answers "$root/$keep"; then
    echo "!! $title: $keep does not answer --version, so agents deletes no old version"
    exit 0
  fi
  if ! used="$(used_paths "$agent" "$root")"; then
    echo "!! $title: the running processes cannot be read, so agents deletes no old version"
    exit 0
  fi
  deleted=""
  total=0
  code=0
  while IFS= read -r name; do
    kb="$(size_kb "$root/$name")"
    if [[ "$(selected_version "$agent" "$root")" != "$keep" ]]; then
      echo "!! $title: the version in use changed, so agents stops the cleanup"
      break
    fi
    if [[ "$agent" == copilot ]] && ! used="$(used_paths copilot "$root")"; then
      echo "!! $title: the running processes cannot be read, so agents stops the cleanup"
      break
    fi
    if version_in_use "$agent" "$root" "$name" "$used"; then
      echo "$title: kept $name, because a running process uses it"
      continue
    fi
    echo "$title: deleting $root/$name ($(human "${kb:-0}"))"
    if find "$root/$name" -xdev -depth -delete; then
      deleted="$deleted${deleted:+, }$name"
      total=$((total + ${kb:-0}))
    else
      echo "!! $title: $name could not be deleted"
      code=1
    fi
  done <<<"$old"
  if [[ -n "$deleted" ]]; then
    echo "$title: deleted the old versions $deleted ($(human "$total"))"
  fi
  exit "$code"
)
join_lines() { printf '%s' "$1" | tr '\n' ' '; }

report_second_copy() {
  local agent="$1" found real manager=""
  [[ "$(origin "$agent")" == native ]] || return 0
  while IFS= read -r found; do
    case "$found" in /mnt/*) continue ;; esac
    real="$(readlink -f "$found" 2>/dev/null)" || continue
    case "$real" in
      */node_modules/*) manager="npm uninstall -g $(npm_package "$agent")" ;;
      */Cellar/* | */Caskroom/*)
        real="${real#*/Cellar/}"
        real="${real#*/Caskroom/}"
        manager="brew uninstall ${real%%/*}"
        ;;
      *) continue ;;
    esac
    echo "$(label "$agent") ($SIDE): a second copy is at $found. To remove it, run: $manager"
  done < <(type -aP "$agent")
}

clean_all() {
  local agent title
  [[ "$SIDE" != macOS ]] || return 0
  for agent in "${NAMES[@]}"; do
    title="$(label "$agent") ($SIDE)"
    case "|$(printf '%s|' "${FAILED[@]:-}")" in *"|$title|"*) continue ;; esac
    delete_old "$agent" || FAILED+=("$title cleanup")
  done
  for agent in claude codex copilot; do
    report_second_copy "$agent"
  done
}

print_leftovers() {
  local agent root keep name names="" count=0 total=0 kb unclear="" advice=""
  [[ "$SIDE" != macOS ]] || return 0
  for agent in "${NAMES[@]}"; do
    root="$(owned_dir "$agent")" || continue
    if [[ "$agent" == copilot && -z "$(old_versions copilot "$root" "")" ]]; then
      continue
    fi
    if ! keep="$(selected_version "$agent" "$root")"; then
      [[ "$agent" == copilot ]] || continue
      keep=""
      unclear="$(label copilot) ($SIDE): the version in use cannot be read, so agents deletes no old version in $root"
    fi
    while IFS= read -r name; do
      [[ -n "$name" ]] || continue
      kb="$(size_kb "$root/$name")"
      count=$((count + 1))
      total=$((total + ${kb:-0}))
      names="$names${names:+, }$agent $name"
      if [[ -n "$keep" ]]; then
        advice=" To delete them, run: agents update"
      fi
    done <<<"$(old_versions "$agent" "$root" "$keep")"
  done
  if ((count)); then
    echo "leftovers: $count, $(human "$total") ($names).$advice"
  fi
  if [[ -n "$unclear" ]]; then
    echo "$unclear"
  fi
}

needs() { ((FORCE)) || [[ "$(get ST "$1")" != ok ]]; }

__CHECKED_DOWNLOAD__
install_claude() { __CLAUDE_INSTALL__; }
install_codex() { __CODEX_INSTALL__; }
install_copilot() { __COPILOT_INSTALL__; }
install_daemon() { __CODEX_DAEMON_INSTALL__; }
update_claude() {
  local found="$1"
  __CLAUDE_UPDATE__
}
update_codex() {
  local found="$1" real root
  __CODEX_UPDATE__
}
update_copilot() {
  local found="$1"
  __COPILOT_UPDATE__
}

update_agent() {
  local agent="$1" found
  case "$(get ORIGIN "$agent")" in
    npm | brew) refuse "$agent" "$(get ORIGIN "$agent")" update ;;
    missing) "install_$agent" ;;
    *)
      found="$(locate "$agent")" || {
        "install_$agent"
        return
      }
      "update_$agent" "$found"
      ;;
  esac
}

update_daemon() {
  printf '\033[33mNote: this restarts the Codex daemon and stops running Codex work.\033[0m\n'
  install_daemon || return 1
  if has codex && codex app-server daemon version >/dev/null 2>&1; then
    codex app-server daemon restart
  fi
}

uninstall_claude() {
  rm -f "$HOME/.local/bin/claude"
  rm -rf "$HOME/.local/share/claude" "$HOME/.cache/claude"
}
uninstall_codex() {
  if has codex; then
    codex app-server daemon stop >/dev/null 2>&1
  fi
  rm -f "$HOME/.local/bin/codex" "$HOME/.local/bin/codex-code-mode-host"
  rm -rf "$CODEX_DIR/packages"
}
uninstall_copilot() { rm -f "$HOME/.local/bin/copilot"; }

maybe() {
  local agent="$1" action="$2"
  local title
  title="$(label "$agent") ($SIDE)"
  if needs "$agent"; then
    step "$title" "$action" "$agent"
    report "updated $agent"
  else
    changes_only || echo "$title: ok, up to date ($(get CUR "$agent"))"
    report "ok $agent"
  fi
}

run_local() {
  local name how
  case "$CMD" in
    status)
      check_all
      if [[ -z "${AGENTS_NO_HEADING:-}" ]]; then
        say "$SIDE"
      fi
      print_table
      print_leftovers
      ;;
    update)
      if [[ -n "${AGENTS_CLEAN_ONLY:-}" ]]; then
        clean_all
        return
      fi
      check_all
      if [[ -z "${AGENTS_NO_HEADING:-}" ]]; then
        say "$SIDE"
      fi
      print_table
      maybe claude update_agent
      maybe codex update_agent
      maybe daemon update_daemon
      maybe copilot update_agent
      clean_all
      ;;
    install)
      for name in claude codex copilot; do
        how="$(origin "$name")"
        if [[ "$how" == npm || "$how" == brew ]]; then
          step "$(label "$name") ($SIDE)" refuse "$name" "$how" install
        elif ((FORCE)) || [[ "$how" == missing ]]; then
          step "$(label "$name") ($SIDE)" "install_$name"
        else
          say "$(label "$name") ($SIDE)"
          echo "already installed"
        fi
      done
      clean_all
      ;;
    uninstall)
      for name in claude codex copilot; do
        how="$(origin "$name")"
        if [[ "$how" == npm || "$how" == brew ]]; then
          step "$(label "$name") ($SIDE)" refuse "$name" "$how" uninstall
        else
          step "$(label "$name") ($SIDE)" "uninstall_$name"
        fi
      done
      ;;
  esac
}

run_windows() {
  local win_home ps1 ps1_linux shell
  win_home="$(cd /mnt/c 2>/dev/null && cmd.exe /c 'echo %USERPROFILE%' 2>/dev/null | tr -d '\r')"
  ps1="$win_home\\.local\\bin\\agents.ps1"
  ps1_linux="$(wslpath -u "$ps1" 2>/dev/null)"
  if [[ -z "$win_home" || -z "$ps1_linux" || ! -f "$ps1_linux" ]]; then
    echo "agents.ps1 is not on Windows, so agents skips Windows. To add it, run the terminal setup on Windows with --agents all."
    return 0
  fi
  shell="$(command -v pwsh.exe || command -v powershell.exe)" || {
    echo "!! Windows: neither pwsh.exe nor powershell.exe is on the PATH"
    FAILED+=("Windows")
    return 0
  }
  local args=("$CMD" --win)
  if ((FORCE)); then
    args+=(--force)
  fi
  (cd /mnt/c && AGENTS_CONFIRMED=1 AGENTS_NESTED=1 WSLENV="AGENTS_CONFIRMED:AGENTS_NESTED:${WSLENV:-}" "$shell" -NoProfile -ExecutionPolicy Bypass -File "$ps1" "${args[@]}") || FAILED+=("Windows")
}

if [[ "$CMD" == uninstall && -z "${AGENTS_CONFIRMED:-}" ]]; then
  read -r -p "Uninstall Claude Code, Codex and Copilot CLI ($TARGET)? The configuration is kept. Type yes: " answer || answer=""
  if [[ "$answer" != yes ]]; then
    echo "Cancelled."
    exit 1
  fi
  export AGENTS_CONFIRMED=1
fi

if [[ "$TARGET" != --win ]]; then
  run_local
fi
if [[ "$TARGET" != --wsl && "$IS_WSL" == 1 ]]; then
  run_windows
fi

if ((${#FAILED[@]})); then
  printf '\n\033[1;31mFailed: %s\033[0m\n' "${FAILED[*]}"
  exit 1
fi
if [[ -z "$NESTED" ]]; then
  printf '\n\033[1;32mAll done.\033[0m\n'
fi
