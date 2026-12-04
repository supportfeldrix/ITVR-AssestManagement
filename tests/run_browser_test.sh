#!/bin/sh
# Real-browser walkthrough (needs Google Chrome). Uses a throwaway copy of the app on port 5053 with sample data.
#   sh tests/run_browser_test.sh        screenshots go to /tmp/shots
cd "$(dirname "$0")/.." || exit 1
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
[ -x "$CHROME" ] || { echo "Google Chrome not found, skipping"; exit 0; }
if [ ! -x /tmp/cdpenv/bin/python ]; then
  python3 -m venv /tmp/cdpenv && /tmp/cdpenv/bin/pip install -q "websocket-client==1.8.0" >/dev/null 2>&1
fi
rm -rf /tmp/e2e && mkdir -p /tmp/e2e
venv/bin/python tests/browser_seed.py 2>&1 | grep -v "^=\|First run\|Initial pass\|You will be asked"
DATA_DIR=/tmp/e2e PORT=5053 BACKUP_ENABLED=false venv/bin/python app.py >/tmp/e2e/server.log 2>&1 &
SERVER=$!
sleep 3
OUT=$(/tmp/cdpenv/bin/python tests/browser_e2e.py http://127.0.0.1:5053 2>&1)
kill $SERVER 2>/dev/null; pkill -f "remote-debugging-port=9333" 2>/dev/null
echo "$OUT" | tail -45
echo "$OUT" | grep -q "EXCEPTION\|Traceback\|timed out" && { echo "BROWSER TEST FAILED"; exit 1; }
echo "BROWSER TEST PASSED (the 400/401 lines above are the deliberate wrong-password and missing-field checks)"
