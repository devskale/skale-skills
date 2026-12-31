#!/usr/bin/env bash
# Ladybird headless + WebDriver experiments — findings, verified live 2026-11-24.
#
# Status: EXPERIMENT / capability probe, not part of any skill yet.
# Ladybird is in watchlist.jsonl (type: ext, status: watch) — these tests
# document what the alpha can already do, so a future fetch-url tier or
# rodney alternative has a factual basis.
#
# What was verified live (2026-11-24, Ladybird 2026.47.7 alpha, macOS arm64):
#
#   1. --headless=text <url>   → clean text dump of a JS-rendered page.
#      ladybird.org: full readable text, exit 0. (fetch.py-level alternative
#      to --tool chrome for JS pages — no CDP, no Chrome, one binary.)
#
#   2. google.at via --headless=text: renders the consent wall AND the real
#      results behind it (ladybird.org, wikipedia links visible in the dump).
#      curl on the same URL gets an empty CSS-hidden shell + JS redirect —
#      Ladybird executes the JS that unlocks the content.
#
#   3. WebDriver binary ships in the app bundle:
#      /Applications/Ladybird.app/Contents/MacOS/WebDriver
#      W3C WebDriver (NOT CDP — rodney/chrome-devtools cannot drive it).
#      --headless --port 8000 → /status ready, session create works,
#      navigate + /source (HTML) + execute/sync document.body.innerText work.
#
#   4. google.at via WebDriver: same bot wall as any other headless client
#      ("unusual traffic" /sorry page). The consent wall is passable, the
#      bot detection is not. Expected — Ladybird is not a Google-scraping
#      tool; the value is JS-page text extraction, not search.
#
# Verdict (2026-12-06, re-checked against 2026.48.0 + web community —
# watchlist.jsonl, docs/browser-use/browser-tools-comparison.md §11):
# NOT a skill, never a rodney backend (WebDriver-only, no CDP). Its one role
# for us is a chrome-free fetch-url TIER (--tool ladybird). Triggers:
#   [x] text dump mode exists (--headless=text) — and screenshot (1.5s)
#   [x] flags survived 2026.47 -> 2026.48 unchanged
#   [ ] headless HTML output — BLOCKER (2026-12-31, from the 2026.53.1 sources,
#       not run): `render` needs HTML for defuddle, --headless=text drops
#       headings and links; HTML only via WebDriver /source. Replaces the old
#       trigger "stable >= 2 more alphas". Then wire the fetch-url tier.
#   [ ] (never for us) CDP/BiDi — would only matter for a rodney backend
#   [ ] security promises (beta+) — before ANY login/form use. Until then:
#       Willison (rodney's author): "won't be signing into GitHub or Gmail".
#
# These tests SKIP HONESTLY (WARN, not FAIL) when Ladybird is not installed.

set -u
PASS=0
FAIL=0
WARN=0

LADYBIRD="/Applications/Ladybird.app/Contents/MacOS/Ladybird"
WEBDRIVER="/Applications/Ladybird.app/Contents/MacOS/WebDriver"

echo "=== Ladybird headless + WebDriver experiments ==="
echo ""

if [ ! -x "$LADYBIRD" ]; then
    echo "WARN: Ladybird not installed at $LADYBIRD — skipping (install from ladybird.org)"
    echo "=== Results: 0 passed, 0 failed, 1 warned ==="
    exit 0
fi

# ── 1. --headless=text produces a text dump ────────────────────────────
echo "[1] --headless=text on ladybird.org..."
OUT=$(timeout 45 "$LADYBIRD" --headless=text "https://ladybird.org/" 2>/dev/null)
if [ -n "$OUT" ] && echo "$OUT" | grep -q "independent"; then
    PASS=$((PASS + 1))
    echo "  OK: text dump contains page content ($(echo "$OUT" | wc -l | tr -d ' ') lines)"
else
    FAIL=$((FAIL + 1))
    echo "  FAIL: no usable text dump"
fi
echo ""

# ── 2. --headless=text renders JS-gated content ───────────────────────
echo "[2] --headless=text on google.at (JS-gated)..."
OUT=$(timeout 45 "$LADYBIRD" --headless=text "https://www.google.at/search?q=ladybird+browser" 2>/dev/null)
if echo "$OUT" | grep -q "ladybird.org"; then
    PASS=$((PASS + 1))
    echo "  OK: renders past the JS gate (results visible)"
elif echo "$OUT" | grep -q "unusual traffic\|About this page"; then
    WARN=$((WARN + 1))
    echo "  WARN: bot wall hit (IP-dependent — honest skip)"
else
    # consent wall rendered but results not visible → JS ran, content gated
    if echo "$OUT" | grep -q "akzeptieren"; then
        PASS=$((PASS + 1))
        echo "  OK: JS executed (consent wall rendered — results behind consent)"
    else
        FAIL=$((FAIL + 1))
        echo "  FAIL: no usable output"
    fi
fi
echo ""

# ── 3. WebDriver binary exists ─────────────────────────────────────────
echo "[3] WebDriver binary in app bundle..."
if [ -x "$WEBDRIVER" ]; then
    PASS=$((PASS + 1))
    echo "  OK: $WEBDRIVER"
else
    FAIL=$((FAIL + 1))
    echo "  FAIL: WebDriver binary missing"
fi
echo ""

# ── 4. WebDriver session lifecycle (headless) ─────────────────────────
echo "[4] WebDriver session: start → status → new session → delete..."
if [ ! -x "$WEBDRIVER" ]; then
    WARN=$((WARN + 1))
    echo "  WARN: skipped (no WebDriver binary)"
else
    PORT=8174
    "$WEBDRIVER" --headless --port $PORT > /tmp/ladybird-wd-test.log 2>&1 &
    WD_PID=$!
    sleep 2
    STATUS=$(curl -s --max-time 5 "http://127.0.0.1:$PORT/status" 2>/dev/null)
    if echo "$STATUS" | grep -q '"ready":true'; then
        PASS=$((PASS + 1))
        echo "  OK: /status ready"
    else
        FAIL=$((FAIL + 1))
        echo "  FAIL: /status not ready: $STATUS"
    fi

    SESSION=$(curl -s --max-time 10 -X POST "http://127.0.0.1:$PORT/session" \
        -H "Content-Type: application/json" -d '{"capabilities":{"alwaysMatch":{}}}' 2>/dev/null)
    SID=$(echo "$SESSION" | python3 -c "import json,sys; print(json.load(sys.stdin).get('value',{}).get('sessionId',''))" 2>/dev/null)
    if [ -n "$SID" ]; then
        PASS=$((PASS + 1))
        echo "  OK: session $SID (browserName: $(echo "$SESSION" | python3 -c "import json,sys; print(json.load(sys.stdin)['value']['capabilities']['browserName'])" 2>/dev/null))"
        # navigate + innerText
        curl -s --max-time 30 -X POST "http://127.0.0.1:$PORT/session/$SID/url" \
            -H "Content-Type: application/json" -d '{"url":"https://ladybird.org/"}' > /dev/null
        TEXT=$(curl -s --max-time 15 -X POST "http://127.0.0.1:$PORT/session/$SID/execute/sync" \
            -H "Content-Type: application/json" \
            -d '{"script":"return document.body.innerText;","args":[]}' 2>/dev/null)
        if echo "$TEXT" | grep -q "independent"; then
            PASS=$((PASS + 1))
            echo "  OK: navigate + execute/sync innerText works"
        else
            FAIL=$((FAIL + 1))
            echo "  FAIL: execute/sync returned no content"
        fi
        curl -s --max-time 5 -X DELETE "http://127.0.0.1:$PORT/session/$SID" > /dev/null
    else
        FAIL=$((FAIL + 1))
        echo "  FAIL: session create failed: $SESSION"
    fi
    kill $WD_PID 2>/dev/null
    wait $WD_PID 2>/dev/null
fi
echo ""

echo "=== Results: $PASS passed, $FAIL failed, $WARN warned ==="
[ "$FAIL" -eq 0 ] || exit 1
exit 0
