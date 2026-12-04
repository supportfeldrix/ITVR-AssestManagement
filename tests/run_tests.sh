#!/bin/sh
# Run from the project folder:  sh tests/run_tests.sh
# 1. Backend tests (any OS).  2. Screen tests, which need macOS's JavaScriptCore shell (jsc).
# Exits with an error if either set of tests does not report that it passed.
cd "$(dirname "$0")/.." || exit 1
FILTER='^=\|First run\|Initial pass\|You will be asked\|login failed\|login blocked\|database restored\|WARNING in app'

echo "== backend =="
OUT=$(venv/bin/python tests/test_backend.py 2>&1)
echo "$OUT" | grep -v "$FILTER" | tail -15
echo "$OUT" | grep -q "ALL BACKEND TESTS PASSED" || { echo "BACKEND TESTS FAILED"; exit 1; }

echo "== finance (who sees money, and the maths) =="
OUT=$(venv/bin/python tests/test_finance.py 2>&1)
echo "$OUT" | grep -v "$FILTER" | tail -14
echo "$OUT" | grep -q "ALL FINANCE TESTS PASSED" || { echo "FINANCE TESTS FAILED"; exit 1; }

JSC=/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc
if [ -x "$JSC" ]; then
  echo "== screens =="
  venv/bin/python tests/dump_responses.py 2>&1 | grep -v "$FILTER"
  OUT=$("$JSC" tests/ui_smoke.js 2>&1)
  echo "$OUT" | tail -8
  echo "$OUT" | grep -q "UI TESTS PASSED" || { echo "SCREEN TESTS FAILED"; exit 1; }
else
  echo "(screen tests skipped: jsc not found)"
fi
echo "ALL TESTS PASSED"
