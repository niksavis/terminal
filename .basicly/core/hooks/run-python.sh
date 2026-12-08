g="$1"
shift
if [ ! -f "$g" ]; then
  echo "basicly hook: $g is missing; run basicly install" >&2
  exit 1
fi
want=
if [ "$OS" = Windows_NT ] && command -v py >/dev/null 2>&1; then
  python=py
  want=-3.14
elif command -v python3 >/dev/null 2>&1; then
  python=python3
elif command -v python >/dev/null 2>&1; then
  python=python
else
  echo "basicly hook: no Python found (tried py -3.14, python3, python); install Python 3.14 or later" >&2
  exit 1
fi
"$python" ${want:+"$want"} -X utf8 "$g" "$@"
code=$?
if [ "$code" -ne 0 ] && ! "$python" ${want:+"$want"} -c 'import sys; raise SystemExit(sys.version_info < (3, 14))' >/dev/null 2>&1; then
  echo "basicly hook: $python exited $code; ${g##*/} needs Python 3.14 or later" >&2
fi
exit "$code"
