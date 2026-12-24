#!/usr/bin/env bash
# Runs all tests at the same time (the practice-world tests mostly wait).   PYTHON=.venv/bin/python tests/run.sh
cd "$(dirname "$0")/.."; export PYTHON="${PYTHON:-python3}"; D=$(mktemp -d); fail=0
# the tests of the runtime one by one, because they wait a lot; every other file in one go
mapfile -t T < <("$PYTHON" -W ignore - <<'PY'
import unittest
def walk(s):
    for t in s:
        if isinstance(t, unittest.TestSuite): yield from walk(t)
        else:
            p = t.id().split(".")            # "unittest.loader...": the file could not be read or skips itself, running it says why
            yield ".".join(p[-2:]) if p[0] == "unittest" else t.id() if p[1] == "test_runtime" else ".".join(p[:2])
print(*dict.fromkeys(walk(unittest.defaultTestLoader.discover("tests", top_level_dir="."))), sep="\n")
PY
)
[ ${#T[@]} -gt 0 ] || { echo "FAIL  no Python tests found"; exit 1; }
job() {
  while [ "$(jobs -rp | wc -l)" -ge "$MAX" ]; do wait -n; done      # not all at once on a small computer
  local n="$1"; shift; ( timeout "$@" >"$D/$n" 2>&1; echo $? >"$D/$n.rc" ) & N+=("$n")
}
all_skipped() { grep -qi '^skip' "$1" || { local n k; n=$(grep -oP '^Ran \K\d+' "$1"); k=$(grep -oP '^OK \(skipped=\K\d+' "$1"); [ -n "$k" ] && [ "$k" -ge "${n:-0}" ]; }; }
N=(); MAX=$((3 * $(nproc))); shopt -s nullglob
for t in "${T[@]}"; do
  if [ -f "${t//.//}.py" ]; then job "$t" 120 "$PYTHON" -m unittest discover -s tests -t . -p "${t#tests.}.py"      # this way a file may skip itself
  else job "$t" 90 "$PYTHON" -m unittest "$t"; fi
done
wait
if command -v node >/dev/null; then for t in tests/*.test.js; do job "$(basename "$t")" 120 node "$t"; done
else echo "FAIL  node is missing: the tests of the blocks did not run"; fail=1; fi
wait      # some of them measure time, and every window needs a whole browser
MAX=$(($(nproc) > 4 ? $(nproc) * 3 / 4 : 3))
for g in main wizard missions editor $(basename -as .py tests/ui_*.py | sed "s/^ui_//" | grep -vx "test\|cases\|editor"); do job "ui_test $g" 240 "$PYTHON" tests/ui_test.py "--$g"; done
wait
for t in "${N[@]}"; do
  if [ "$(cat "$D/$t.rc")" != 0 ]; then echo "FAIL  $t"; tail -25 "$D/$t"; fail=1
  elif all_skipped "$D/$t"; then echo "skip  $t  $(grep -i skip "$D/$t" | head -1)"
  else echo "ok    $t"; fi
done
rm -rf "$D"; exit $fail
