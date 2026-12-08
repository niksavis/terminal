#!/usr/bin/env bash
script="$(cygpath -w "$(cd "$(dirname "$0")" && pwd)/__NAME__.ps1")"
if command -v pwsh >/dev/null 2>&1; then
  exec pwsh -NoProfile -ExecutionPolicy Bypass -File "$script" "$@"
fi
exec powershell -NoProfile -ExecutionPolicy Bypass -File "$script" "$@"
