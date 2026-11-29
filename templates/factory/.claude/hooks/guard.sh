#!/usr/bin/env bash
[ -f tools/guard/guard.py ] || exit 0
py=python; [ -x .venv/Scripts/python.exe ] && py=.venv/Scripts/python.exe; [ -x .venv/bin/python ] && py=.venv/bin/python
"$py" tools/guard/guard.py "$1"; rc=$?
[ "$rc" -eq 0 ] && exit 0; [ "$rc" -eq 2 ] && exit 2
[ "$1" = pre ] && { echo "[guard] internal error rc=$rc; blocking (fail closed)" >&2; exit 2; }
echo "[guard] internal error rc=$rc; allowing" >&2; exit 0
