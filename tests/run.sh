#!/usr/bin/env bash
# Runs all tests at the same time (the practice-world tests mostly wait).
cd "$(dirname "$0")/.."; PY="${PYTHON:-python3}"; D=$(mktemp -d); fail=0
mapfile -t T < <("$PY" - <<'PY'
import unittest
def walk(s):
    for t in s:
        if isinstance(t, unittest.TestSuite): yield from walk(t)
        else: yield t.id()
print(*walk(unittest.defaultTestLoader.discover("tests", top_level_dir=".")), sep="\n")
PY
)
for t in "${T[@]}"; do ( timeout 90 "$PY" -m unittest "$t" >"$D/$t" 2>&1; echo $? >"$D/$t.rc" ) & done; wait
for t in "${T[@]}"; do [ "$(cat "$D/$t.rc")" = 0 ] && echo "ok    $t" || { echo "FAIL  $t"; tail -15 "$D/$t"; fail=1; }; done
rm -rf "$D"; exit $fail
