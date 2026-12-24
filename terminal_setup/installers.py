from __future__ import annotations

CHECKED_DOWNLOAD = r"""open_scratch() {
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

_COPILOT = r"""(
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
  open_scratch && checked_release github/copilot-cli "copilot-$platform.tar.gz" &&
    mkdir -p "$HOME/.local/bin" &&
    tar -xzf "$scratch/copilot-$platform.tar.gz" -C "$HOME/.local/bin" &&
    chmod +x "$HOME/.local/bin/copilot"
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


AGENT_INSTALLS = {"claude": _CLAUDE, "copilot": _COPILOT, "codex": codex_install()}


def standalone(install: str) -> str:
    return f"{CHECKED_DOWNLOAD}\n{install}"
