from __future__ import annotations

CODEX_NON_INTERACTIVE = "CODEX_NON_INTERACTIVE=1 "

CHECKED_DOWNLOAD = r"""open_scratch() {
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
}"""

_CLAUDE = r"""(
  if [ "$(id -u)" = 0 ] && [ "${SUDO_USER:-root}" != root ] &&
    [ -z "${CLAUDE_INSTALL_ALLOW_SUDO:-}" ]; then
    echo "claude: do not install it with sudo, because it then goes into the home of root" >&2
    exit 1
  fi
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64 | Linux-amd64) platform=linux-x64 ;;
    Linux-aarch64 | Linux-arm64) platform=linux-arm64 ;;
    Darwin-arm64) platform=darwin-arm64 ;;
    Darwin-x86_64)
      platform=darwin-x64
      if [ "$(sysctl -n sysctl.proc_translated 2>/dev/null)" = 1 ]; then platform=darwin-arm64; fi
      ;;
    *)
      echo "claude: no program for $(uname -s) $(uname -m)" >&2
      exit 1
      ;;
  esac
  if [ -f /lib/libc.musl-x86_64.so.1 ] || [ -f /lib/libc.musl-aarch64.so.1 ]; then
    platform=$platform-musl
  fi
  base=https://downloads.claude.ai/claude-code-releases
  version=$(curl -fsSL "$base/latest") || exit 1
  manifest=$(curl -fsSL "$base/$version/manifest.json") || exit 1
  digest=$(printf '%s' "$manifest" | tr -d ' \n\r\t' |
    sed -n "s/.*\"$platform\":{[^{}]*\"checksum\":\"\([0-9a-f]\{64\}\)\".*/\1/p")
  open_scratch && curl -fsSLo "$scratch/claude" "$base/$version/$platform/claude" &&
    check_download claude "$digest" "$base/$version/manifest.json" && chmod +x "$scratch/claude" &&
    cd "$scratch" && ./claude install </dev/null
)"""


def _copilot_install(folder: str) -> str:
    return f"""(
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64 | Linux-amd64) platform=linux-x64 ;;
    Linux-aarch64 | Linux-arm64) platform=linux-arm64 ;;
    Darwin-arm64) platform=darwin-arm64 ;;
    Darwin-x86_64) platform=darwin-x64 ;;
    *)
      echo "copilot: no program for $(uname -s) $(uname -m)" >&2
      exit 1
      ;;
  esac
  bin={folder}
  open_scratch && checked_release github/copilot-cli "copilot-$platform.tar.gz" &&
    tar -xzf "$scratch/copilot-$platform.tar.gz" -C "$scratch" &&
    chmod +x "$scratch/copilot" && mkdir -p "$bin" &&
    mv -f "$scratch/copilot" "$bin/.copilot.new" && mv -f "$bin/.copilot.new" "$bin/copilot" &&
    exit 0
  rm -f "$bin/.copilot.new"
  exit 1
)"""


def _release_script(repo: str, file_name: str, environment: str, tag: str = "") -> str:
    return (
        f"(\n  open_scratch && checked_release {repo} {file_name}{tag} &&\n"
        f'    {environment}sh <"$scratch/{file_name}"\n)'
    )


def codex_install(environment: str = "") -> str:
    return _release_script("openai/codex", "install.sh", environment)


def uv_install(environment: str = "") -> str:
    return _release_script("astral-sh/uv", "uv-installer.sh", environment)


def terminal_install(repo: str) -> str:
    return _release_script(repo, "install.sh", 'TERMINAL_SETUP_REF="$1" ', ' "$1"')


AGENT_INSTALLS = {
    "claude": _CLAUDE,
    "copilot": _copilot_install('"$HOME/.local/bin"'),
    "codex": codex_install(),
}


_OWN_UPDATE = '"$found" update'
_CODEX_UPDATE = f"""real=$(readlink -f "$found" 2>/dev/null || readlink "$found") || real=$found
root=$(cd -P "${{CODEX_HOME:-$HOME/.codex}}/packages/standalone" 2>/dev/null && pwd -P) || root=/-
case "$real" in
  */packages/standalone/* | "$root"/*) {codex_install(CODEX_NON_INTERACTIVE)} ;;
  *) {_OWN_UPDATE} ;;
esac"""
_COPILOT_UPDATE = f"""if [ -L "$found" ] || [ "$(head -c 2 "$found")" = '#!' ]; then
  {_OWN_UPDATE}
else
  {_copilot_install('$(dirname "$found")')}
fi"""
AGENT_UPDATES = {"claude": _OWN_UPDATE, "codex": _CODEX_UPDATE, "copilot": _COPILOT_UPDATE}


def standalone(install: str) -> str:
    return f"{CHECKED_DOWNLOAD}\n{install}"
