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
    trap 'exit 130' INT
    trap 'exit 143' TERM
  fi
}
check_download() {
  if [ -z "$2" ]; then
    echo "$1: the vendor publishes no sha256 for it, so setup does not run it" >&2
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
    echo "$1: the sha256 does not match the published one, so setup does not run it" \
      "(published $2 at $3, downloaded ${actual%% *})" >&2
    return 1
  fi
}
checked_release() {
  tag=${3:-}
  if [ -z "$tag" ]; then
    tag=$(curl -fsSLo /dev/null -w '%{url_effective}' "https://github.com/$1/releases/latest") ||
      return 1
    tag=${tag##*/}
  fi
  source="https://api.github.com/repos/$1/releases/tags/$tag"
  if ! page=$(curl -fsSL "$source" 2>/dev/null); then
    source="https://github.com/$1/releases/expanded_assets/$tag"
    page=$(curl -fsSL "$source") || return 1
  fi
  digest=$(printf '%s\n' "$page" | tr ',<' '\n\n' | awk -v file="$2" '
    /"url": *"[^"]*\/releases\/assets\// || /"tarball_url": *"/ || /^\/li>/ { hit = 0 }
    /"name": *"/ || /\/releases\/download\// {
      hit = index($0, "\"" file "\"") || index($0, "/" file "\"")
    }
    !/"digest": *"sha256:/ && !/>sha256:/ { next }
    hit && !found && match($0, /sha256:[0-9a-f]+/) && RLENGTH == 71 {
      print substr($0, RSTART + 7, 64)
      found = 1
    }')
  curl -fsSLo "$scratch/$2" "https://github.com/$1/releases/download/$tag/$2" || return 1
  check_download "$2" "$digest" "$source"
}

if ! command -v uv >/dev/null 2>&1; then
  if ! command -v curl >/dev/null 2>&1; then
    echo "install.sh: curl is missing. Install it, then re-run: sudo apt-get install -y curl" >&2
    exit 1
  fi
  (
    open_scratch && checked_release astral-sh/uv uv-installer.sh &&
      sh <"$scratch/uv-installer.sh"
  )
fi

exec uvx --python 3.14 --refresh-package terminal --from "$source_url" terminal-setup "$@"
