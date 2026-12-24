#!/bin/sh
set -eu

ref="${TERMINAL_SETUP_REF:-main}"
source_url="https://github.com/niksavis/terminal/archive/${ref}.zip"
TERMINAL_SETUP_REF="$ref"
export TERMINAL_SETUP_REF
PATH="$HOME/.local/bin:$PATH"
export PATH

open_scratch() {
  mkdir -p "$HOME/.cache" &&
    scratch=$(mktemp -d "$HOME/.cache/terminal-setup.XXXXXX") &&
    trap 'rm -rf "$scratch"' EXIT || return 1
  if [ -z "${BASH_VERSION:-}" ]; then
    trap 'exit 129' HUP
    trap 'exit 130' INT
    trap 'exit 143' TERM
  fi
}
check_download() {
  if [ -z "$2" ]; then
    printf '%s %s\n' "$1: the vendor publishes no sha256 for it, so setup does not run it" \
      "(source: $3)" >&2
    return 1
  fi
  if command -v sha256sum >/dev/null 2>&1; then
    actual=$(sha256sum <"$scratch/$1")
  elif command -v shasum >/dev/null 2>&1; then
    actual=$(shasum -a 256 <"$scratch/$1")
  else
    echo "$1: sha256sum and shasum are missing, so setup cannot check it and does not run it" >&2
    return 1
  fi
  if [ "${actual%% *}" != "$2" ]; then
    printf '%s %s\n' "$1: the sha256 does not match the published one, so setup does not run it" \
      "(published $2 at $3, downloaded ${actual%% *})" >&2
    return 1
  fi
}
api_checksum() {
  awk -v file="$1" 'BEGIN { RS = "\"" }
    inside {
      text = text $0
      if (match($0, /\\+$/) && RLENGTH % 2) { text = text "\""; next }
      inside = 0
      next
    }
    {
      marks = $0
      gsub(/[^][{}:]/, "", marks)
      if (substr(marks, 1, 1) == ":") key[depth] = text
      else if (depth == 3 && key[3] == "name") name = text
      else if (depth == 3 && key[3] == "digest") digest = text
      for (i = 1; i <= length(marks); i++) {
        mark = substr(marks, i, 1)
        if (mark == "{" || mark == "[") {
          depth++
          key[depth] = ""
          if (depth == 2) assets = mark == "[" && key[1] == "assets"
          if (depth == 3) name = digest = ""
        } else if (mark == "}" || mark == "]") {
          if (depth == 3 && assets && name == file && length(digest) == 71 &&
            digest ~ /^sha256:[0-9a-f]+$/) print substr(digest, 8)
          depth--
        }
      }
      inside = 1
      text = ""
    }'
}
page_checksum() {
  awk -v file="$1" 'BEGIN { RS = "<" }
    /^\/?li[ >]/ { hit = 0 }
    /^a / && match($0, / href="[^"]*"/) {
      link = substr($0, RSTART + 7, RLENGTH - 8)
      hit = index(link, "/releases/download/") &&
        substr(link, length(link) - length(file)) == "/" file
    }
    hit && /^clipboard-copy / && match($0, / value="sha256:[0-9a-f]+"/) && RLENGTH == 80 {
      print substr($0, RSTART + 15, 64)
    }'
}
checked_release() {
  tag=${3:-}
  if [ -z "$tag" ]; then
    tag=$(curl -fsSLo /dev/null -w '%{url_effective}' "https://github.com/$1/releases/latest") ||
      return 1
    tag=${tag##*/}
  fi
  source="https://api.github.com/repos/$1/releases/tags/$tag"
  if page=$(curl -fsSL "$source" 2>/dev/null); then
    digest=$(printf '%s\n' "$page" | api_checksum "$2")
  else
    source="https://github.com/$1/releases/expanded_assets/$tag"
    page=$(curl -fsSL "$source") || return 1
    digest=$(printf '%s\n' "$page" | page_checksum "$2")
  fi
  curl -fsSLo "$scratch/$2" "https://github.com/$1/releases/download/$tag/$2" || return 1
  check_download "$2" "$digest" "$source"
}

release_wheel() {
  if [ -n "${TERMINAL_SETUP_WHEEL:-}" ]; then
    wheel=${TERMINAL_SETUP_WHEEL##*/}
    source="$TERMINAL_SETUP_WHEEL.sha256"
    digest=""
    read -r digest _ <"$source" || :
    cat "$TERMINAL_SETUP_WHEEL" >"$scratch/$wheel" && check_download "$wheel" "$digest" "$source"
  else
    wheel="terminal-${ref#v}-py3-none-any.whl"
    checked_release niksavis/terminal "$wheel" "$ref"
  fi
}

if ! command -v curl >/dev/null 2>&1; then
  echo "install.sh: curl is missing. Install it, then re-run: sudo apt-get install -y curl" >&2
  exit 1
fi
if ! command -v uv >/dev/null 2>&1; then
  (
    open_scratch && checked_release astral-sh/uv uv-installer.sh &&
      sh <"$scratch/uv-installer.sh"
  )
fi

checked=""
case "$ref" in
  v*[!0-9.]*) ;;
  v[0-9]*.[0-9]*.[0-9]*) checked=1 ;;
esac
if [ -n "$checked${TERMINAL_SETUP_WHEEL:-}" ]; then
  open_scratch || exit 1
  if ! release_wheel; then
    printf '%s\n' "install.sh: setup did not start, because it has no checked wheel of $ref." \
      "To install a release without a wheel, use the commands on its release page:" \
      "https://github.com/niksavis/terminal/releases" >&2
    exit 1
  fi
  echo "install.sh: $wheel matches the sha256 from $source" >&2
  uvx --python 3.14 --refresh-package terminal --from "$scratch/$wheel" terminal-setup "$@"
else
  echo "install.sh: setup runs from the ref $ref without a check: GitHub publishes no sha256 for it" >&2
  exec uvx --python 3.14 --refresh-package terminal --from "$source_url" terminal-setup "$@"
fi
