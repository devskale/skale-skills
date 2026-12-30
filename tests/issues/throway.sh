#!/usr/bin/env bash
# issues — sharing one project through a named throway folder (invite/join/sync).
# Runs offline against throway_mock.py. Same scenarios against the real server:
#   ISSUES_TEST_THROWAY=.links/throway bash tests/issues/throway.sh
# (local instance on a free port, own temp store — never the live service)
set -u
cd "$(dirname "$0")/../.." || exit 1
SCRIPT="$PWD/skills/issues/issues"
MOCK="$PWD/tests/issues/throway_mock.py"
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); }
bad() { FAIL=$((FAIL+1)); echo "  FAIL: $1"; }

T="$(mktemp -d)"
SRV_PID=""
cleanup() {
    if [ -n "$SRV_PID" ]; then kill "$SRV_PID"; wait "$SRV_PID" 2>/dev/null; fi
    rm -rf "$T"
}
trap cleanup EXIT

REAL="${ISSUES_TEST_THROWAY:-}"
if [ -n "$REAL" ]; then
    PORT=$(python3 -c 'import random; print(random.randint(20000, 29999))')
    BASE="http://127.0.0.1:$PORT"
    PY="$REAL/.venv/bin/python"; [ -x "$PY" ] || PY=python3
    (cd "$REAL" && exec env PYTHONDONTWRITEBYTECODE=1 THROWAWAY_ROOT="$T/store" THROWAWAY_PUBLIC_BASE="$BASE" \
        THROWAWAY_RATE_LIMIT=100000 THROWAWAY_COMMENT_COOLDOWN=0 THROWAWAY_SB_WATCH=0 STORE_PORT="$PORT" "$PY" store.py) >"$T/server.log" 2>&1 &
    SRV_PID=$!
    for _ in $(seq 100); do curl -sf -o /dev/null "$BASE/api" && break; sleep 0.1; done
else
    python3 "$MOCK" "$T" &
    SRV_PID=$!
    for _ in $(seq 100); do [ -s "$T/port" ] && break; sleep 0.1; done
    [ -s "$T/port" ] || { bad "mock server failed to start"; echo "PASS: $PASS  FAIL: $FAIL"; exit 1; }
    BASE="http://127.0.0.1:$(cat "$T/port")"
fi

# as <who> <cmd…> — run issues as one coder: own works root, state and repo.
# The base comes from the project config, not from the env.
as() {
    local who="$1"; shift
    mkdir -p "$T/$who/works" "$T/$who/repo/.git"
    (cd "$T/$who/repo" && env -u ISSUES_THROWAY_BASE -u ISSUES_THROWAY_KEY ISSUES_DIR="$T/$who/works" \
        ISSUES_WORK_DIR="$T/$who/works" ISSUES_STATE_DIR="$T/$who/state" ISSUES_THROWAY_WRITE="${TOK:-}" \
        HANDOFF_ME="$who" SKALE_NO_AUTO_UPDATE=1 "$SCRIPT" "$@" 2>&1)
}
# seed <who> <project> <slug> — board without any network (init would push a root snapshot)
seed() {
    mkdir -p "$T/$1/works/$2/issues/"{backlog,active,review,archive,cancelled} "$T/$1/repo/.git" "$T/$1/works/.stfolder"
    printf -- '---\nstate: OPEN\nfrom: %s\nto:\ntriage: needs-triage\n---\n\n## Task\n\n%s by %s\n' "$1" "$3" "$1" \
        > "$T/$1/works/$2/issues/backlog/$3.md"
}
bind_a() { ln -sfn "$T/a/works/$1" "$T/a/repo/.work"; }
share()  { (cd "$T/a/repo" && ISSUES_THROWAY_BASE="$BASE" ISSUES_DIR="$T/a/works" ISSUES_WORK_DIR="$T/a/works" \
             ISSUES_STATE_DIR="$T/a/state" ISSUES_THROWAY_WRITE="${TOK:-}" SKALE_NO_AUTO_UPDATE=1 "$SCRIPT" "$@"); }
remote() { curl -s -A curl "$BASE/d/$1/$2"; }
code()   { curl -s -A curl -o /dev/null -w '%{http_code}' "$BASE/d/$1/$2"; }
f()      { echo "$T/$1/works/sharedproj/issues/$2.md"; }

# ── invite + join ──────────────────────────────────────────────────────────
seed a sharedproj task-one; seed a privateproj secret-item; bind_a sharedproj
out=$(TOK=my-secret-tok share invite team-demo 2>&1); rc=$?
[ "$rc" -eq 0 ] && grep <<<"$out" -q "issues join $BASE/d/team-demo" && ok || bad "invite failed (rc=$rc: $out)"
grep -q '^throway_dir = team-demo$' "$T/a/works/sharedproj/.issues/config" && ok || bad "invite must bind the project"
remote team-demo BOARD.md | grep -q 'backlog--task-one.md' && ok || bad "BOARD.md must link the issue"
curl -s -A curl "$BASE/d/team-demo?zip=1" -o "$T/dir.zip"
unzip -Z1 "$T/dir.zip" | grep -q 'secret-item' && bad "sibling project leaked into the shared folder" || ok
if [ -z "$REAL" ]; then
    python3 - "$T/requests.log" <<'PY' && ok || bad "token must go out as header on writes only, never in a URL"
import json, sys
reqs = [json.loads(x) for x in open(sys.argv[1])]
assert any(r["token"] == "my-secret-tok" for r in reqs if r["method"] == "POST")
assert not any("my-secret-tok" in r["path"] for r in reqs)
assert not any(r["token"] for r in reqs if r["method"] == "GET" and r["path"].startswith("/d/"))
PY
fi
out=$(share invite --json 2>/dev/null)
echo "$out" | python3 -c "import json,sys; d=json.load(sys.stdin); assert d['project']=='sharedproj' and d['key']=='team-demo'" \
    && ok || bad "invite --json invalid: $out"

seed b coderb-secret b-only
out=$(as b join "$BASE/d/team-demo"); rc=$?
[ "$rc" -eq 0 ] && [ "$(readlink "$T/b/repo/.work")" = "$T/b/works/sharedproj" ] && ok || bad "join failed (rc=$rc: $out)"
as b ls --tsv | grep -q task-one && ok || bad "B does not see task-one after join"

# ── nobody's work gets lost ────────────────────────────────────────────────
as b new from-b >/dev/null
[ "$(code team-demo backlog--from-b.md)" = 200 ] && ok || bad "B's new issue must reach the folder"
as a comment task-one "hi from A" >/dev/null          # A never pulled
[ "$(code team-demo backlog--from-b.md)" = 200 ] && ok || bad "A's push without pull deleted B's new issue"
[ -f "$(f a backlog/from-b)" ] && ok || bad "A must receive B's issue along with the push"
as b comment task-one "hi from B" >/dev/null          # B never pulled either: same issue, both sides
body=$(remote team-demo backlog--task-one.md)
grep <<<"$body" -q 'hi from A' && grep <<<"$body" -q 'hi from B' && ok || bad "concurrent comments must both survive: $body"
[ "$(echo "$body" | grep -c '^## Comments')" = 1 ] && [ "$(echo "$body" | grep -c '^---$')" = 2 ] && ok || bad "merge duplicated structure: $body"

# move on one side, comment on the other → one issue, new column, both changes
as a start from-b >/dev/null
as b comment from-b "while moving" >/dev/null
grep -q '^state: WIP' "$(f b active/from-b)" && grep -q 'while moving' "$(f b active/from-b)" && [ ! -e "$(f b backlog/from-b)" ] && ok \
    || bad "move + comment must merge into one issue in active/"
[ "$(code team-demo backlog--from-b.md)" = 404 ] && [ "$(code team-demo active--from-b.md)" = 200 ] && ok || bad "remote must hold the moved issue once"

# a deletion travels, with a local backup; an edit beats a deletion
as a pull >/dev/null; as a cancel from-b >/dev/null; as b pull >/dev/null
as a purge -y from-b >/dev/null; as b pull >/dev/null
[ ! -e "$(f b cancelled/from-b)" ] && ok || bad "purge must reach B"
find "$T/b/state/throway-backup" -name 'cancelled--from-b.md' | grep -q . && ok || bad "a synced deletion must leave a backup"
as a new keep-me >/dev/null; as b pull >/dev/null; as a cancel keep-me >/dev/null; as b pull >/dev/null
echo "edited by B" >> "$(f b cancelled/keep-me)"
as a purge -y keep-me >/dev/null; as b push >/dev/null
remote team-demo cancelled--keep-me.md | grep -q 'edited by B' && ok || bad "B's edit must survive A's deletion"

# claims: start looks at the board first; outside text is announced as such
as a new claim-me --triage ready-for-agent >/dev/null; as b pull >/dev/null; as a start claim-me >/dev/null
out=$(as b start claim-me); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q "already being worked on by a@repo" && grep -q '^to: a@repo' "$(f a active/claim-me)" && ok || bad "start must see a claim made elsewhere (rc=$rc: $out)"
as a new race-me >/dev/null; as b pull >/dev/null
as a start race-me >"$T/ra" & p1=$!; as b start race-me >"$T/rb" & p2=$!; wait "$p1"; r1=$?; wait "$p2"; r2=$?
as a pull >/dev/null; as b pull >/dev/null
[ $((r1 + r2)) -eq 1 ] && [ "$(sed -n 's/^to: //p' "$(f a active/race-me)")" = "$(sed -n 's/^to: //p' "$(f b active/race-me)")" ] && ok || bad "two claims at once: exactly one may win (a=$r1 b=$r2: $(cat "$T/ra" "$T/rb"))"
as a new outside-one --task t --triage ready-for-agent >/dev/null; as b pull >/dev/null
out=$(as b next); out2=$(as b show outside-one)
grep <<<"$out" -q "may come from outside" && grep <<<"$out2" -q "may come from outside" && ok || bad "next on a shared board must warn about outside text"
# an old closed copy does not break a move; a case-only rename does not delete
as a new dup >/dev/null; cp "$(f a backlog/dup)" "$(f a archive/dup)"; as a push >/dev/null; as b pull >/dev/null
echo "edit by B" >> "$(f b backlog/dup)"; as b push >/dev/null; as a start dup >/dev/null
[ -f "$(f a active/dup)" ] && [ ! -e "$(f a backlog/dup)" ] && grep -q 'edit by B' "$(f a active/dup)" && ok || bad "move with an archived namesake must stay one live issue"
rm "$(f a archive/dup)"; as a push >/dev/null
# (needs a server that tells Foo from foo: the real one on a Mac disk cannot)
if [ -z "$REAL" ] || [ "$(uname)" = Linux ]; then
as a new Foo --task case >/dev/null; as b pull >/dev/null
mv "$(f b backlog/Foo)" "$(f b backlog/tmpfoo)"; mv "$(f b backlog/tmpfoo)" "$(f b backlog/foo)"; as b push >/dev/null
as a pull >/dev/null; as a push >/dev/null; as b pull >/dev/null
[ -f "$(f a backlog/foo)" ] && [ -f "$(f b backlog/foo)" ] && [ "$(code team-demo backlog--foo.md)" = 200 ] && ok || bad "case-only rename deleted the issue"
fi

# a read that catches the server mid-write is no deletion (mock only)
if [ -z "$REAL" ]; then
    touch "$T/torn"; as a pull >/dev/null
    [ ! -e "$T/torn" ] && [ -s "$(f a active/dup)" ] && grep -q 'edit by B' "$(f a active/dup)" && ok || bad "half-written remote files were taken for edits"
fi
# browser edit on throway arrives; two simultaneous writers both get through
{ remote team-demo backlog--task-one.md; echo "browser line"; } > "$T/edit.md"
curl -s -o /dev/null -T "$T/edit.md" "$BASE/d/team-demo/backlog--task-one.md"
as a pull >/dev/null; grep -q 'browser line' "$(f a backlog/task-one)" && ok || bad "browser edit must arrive on pull"
as b pull >/dev/null
as a comment task-one "race A" >/dev/null & p1=$!
as b comment task-one "race B" >/dev/null & p2=$!
wait "$p1" "$p2"; as a push >/dev/null; as b push >/dev/null
body=$(remote team-demo backlog--task-one.md)
grep <<<"$body" -q 'race A' && grep <<<"$body" -q 'race B' && ok || bad "parallel writers lost a comment: $body"

# ── one issue by link: read-only page, comments come back once ─────────────
one() { mkdir -p "$T/s/repo/.git"; (cd "$T/s/repo" && env -u ISSUES_THROWAY_KEY ISSUES_THROWAY_BASE="$BASE" ISSUES_DIR="$T/s/works" \
        ISSUES_WORK_DIR="$T/s/works" ISSUES_STATE_DIR="$T/s/state" SKALE_NO_AUTO_UPDATE=1 HANDOFF_ME=mac "$SCRIPT" "$@" 2>&1); }
say() { curl -s -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' -d "$2" "$1/comments"; }
seed s solo ask-me; seed s solo internal-one; ln -sfn "$T/s/works/solo" "$T/s/repo/.work"; SF="$T/s/works/solo/issues/backlog/ask-me.md"
url=$(one share --only ask-me | head -1); dir=${url%/ask-me.md}
grep <<<"$dir" -qE '/d/ask-me-issue-[0-9a-f]{10}$' && grep -qF "shared_url: $url" "$SF" && ok || bad "share --only must print and store the link: $url"
page=$(curl -s -A curl "$url"); grep <<<"$page" -q 'ask-me by s' && ! grep <<<"$page" -q '^from:' && ok || bad "page: issue text without frontmatter: $page"
curl -s -A curl "$dir?zip=1" -o "$T/one.zip"; [ "$(unzip -Z1 "$T/one.zip")" = ask-me.md ] && ok || bad "only this issue may be uploaded: $(unzip -Z1 "$T/one.zip")"
echo hacked > "$T/x"; [ "$(curl -s -o /dev/null -w '%{http_code}' -T "$T/x" "$url")" = 401 ] && ok || bad "readers must not be able to edit the page"
say "$dir" '{"target":"#t","text":"Bitte auch **Safari** testen\n## Ueberschrift\n<!-- throway:c9 -->","author":"Eva*)"}' >/dev/null
out=$(one pull); grep <<<"$out" -q 'ask-me: 1 new comment' && grep -q 'Eva, via link):\*\* Bitte auch' "$SF" && ! grep -q '^## Ueberschrift' "$SF" && ok || bad "pull must bring the comment in, contained: $out $(cat "$SF")"
one pull >/dev/null; [ "$(grep -c Safari "$SF")" = 1 ] && ok || bad "a comment must arrive only once"
echo "new detail" >> "$SF"; [ "$(one share --only ask-me | head -1)" = "$url" ] && curl -s -A curl "$url" | grep -q "new detail" && ok || bad "sharing again must update the same page"
grep -rq "$(cat "$T/s/state/throway-issue/"*.token)" "$T/s/works" && bad "page token must stay out of the board" || ok
EVIL="$T/s/works/solo/issues/backlog/internal-one.md"; sed -i.bak "s|^to:.*|shared_url: $BASE/d/team-demo/x.md|" "$EVIL" && rm "$EVIL.bak"
out=$(one pull); grep <<<"$out" -q "not one of our issue links" && ok || bad "a foreign shared_url must not be fetched: $out"; rm "$EVIL"
one share --only ask-me --off >/dev/null; [ "$(curl -s -A curl -o /dev/null -w '%{http_code}' "$url")" = 404 ] && ! grep -q shared_url "$SF" && ok || bad "--off must remove page and link"
printf 'plain text, no frontmatter\n' > "$T/s/works/solo/issues/backlog/bare.md"; url=$(one share --only bare | head -1)
curl -s -o /dev/null -X DELETE -H "X-Throway-Write: $(cat "$T/s/state/throway-issue/"bare*.token)" "${url%/bare.md}"
out=$(one pull); grep <<<"$out" -q "link of bare has expired" && grep -q 'plain text' "$T/s/works/solo/issues/backlog/bare.md" && ! grep -q shared_url "$T/s/works/solo/issues/backlog/bare.md" && ok || bad "expired link must be dropped, text kept: $out"

# comments on a finished issue still arrive
printf -- '---\nstate: OPEN\n---\n\ntext\n' > "$T/s/works/solo/issues/backlog/closed-one.md"
url=$(one share --only closed-one | head -1); one done closed-one >/dev/null; say "${url%/*}" '{"target":"#t","text":"late remark"}' >/dev/null
one pull >/dev/null; grep -q 'late remark' "$T/s/works/solo/issues/archive/closed-one.md" && ok || bad "comment on a finished issue was dropped"
# a second machine must not orphan the page of the first
mkdir -p "$T/s2"; cp -R "$T/s/works" "$T/s2/works"
out=$(cd "$T/s/repo" && ln -sfn "$T/s2/works/solo" .work && ISSUES_THROWAY_BASE="$BASE" ISSUES_DIR="$T/s2/works" ISSUES_WORK_DIR="$T/s2/works" ISSUES_STATE_DIR="$T/s2/state" SKALE_NO_AUTO_UPDATE=1 "$SCRIPT" share --only closed-one 2>&1); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q "another machine" && ok || bad "second machine must not replace the link (rc=$rc: $out)"
ln -sfn "$T/s/works/solo" "$T/s/repo/.work"

# ── the full-root snapshot never lands in a shared folder ──────────────────
rm -rf "$T/a/works/.stfolder"; : > "$T/a/state/throway-sync"
bind_a privateproj
(cd "$T/a/repo" && ISSUES_THROWAY_BASE="$BASE" ISSUES_DIR="$T/a/works" ISSUES_WORK_DIR="$T/a/works" ISSUES_STATE_DIR="$T/a/state" \
    ISSUES_THROWAY_WRITE="" SKALE_NO_AUTO_UPDATE=1 "$SCRIPT" new other-secret) >/dev/null 2>&1
ROOT_KEY=$(cat "$T/a/state/throway-key"); CODE=${ROOT_KEY#issues-work-}
grep <<<"$ROOT_KEY" -qE '^issues-work-[0-9a-f]{20}$' && [ "$(code "$ROOT_KEY" work.zip)" = 200 ] && ok || bad "root snapshot must go to a folder with an invite code: $ROOT_KEY"
[ "$(code issues-work work.zip)" = 404 ] && ok || bad "root snapshot must never use the guessable name issues-work"
[ "$(code team-demo work.zip)" = 404 ] && ok || bad "root snapshot with all projects landed in the shared folder"
bind_a sharedproj

# a project joined from a stranger's server must not send the snapshot there
# (copy with a dead default address: without the env override the real one counts)
mkdir -p "$T/fs/repo/.git" "$T/fs/works/team/.issues" "$T/fs/works/team/issues/backlog" "$T/fs/works/secretproj/issues/backlog"
ln -s "$T/fs/works/team" "$T/fs/repo/.work"; mkdir -p "$T/fs/skills" "$T/fs/scripts"; cp -R "$PWD/skills/issues" "$T/fs/skills/issues"; [ ! -d scripts/lib ] || cp -R "$PWD/scripts/lib" "$T/fs/scripts/lib"
sed 's#https://skale.dev/throway#http://127.0.0.1:9#g' "$SCRIPT" > "$T/fs/skills/issues/issues"; chmod +x "$T/fs/skills/issues/issues"
printf 'throway_base = %s\n' "$BASE" > "$T/fs/works/team/.issues/config"
out=$(cd "$T/fs/repo" && env -u ISSUES_THROWAY_BASE -u ISSUES_THROWAY_KEY ISSUES_DIR="$T/fs/works" ISSUES_WORK_DIR="$T/fs/works" \
    ISSUES_STATE_DIR="$T/fs/state" SKALE_NO_AUTO_UPDATE=1 "$T/fs/skills/issues/issues" push --all 2>&1)
grep <<<"$out" -q "could not push work snapshot.*127.0.0.1:9/" && ! grep <<<"$out" -q "$BASE" && ok || bad "snapshot of all projects went to the project's server: $out"

# invite code: a new machine gets all boards; a wrong one sets up nothing
net() { local who="$1"; shift; mkdir -p "$T/$who/repo/.git"
    (cd "$T/$who/repo" && env -u ISSUES_THROWAY_KEY ISSUES_THROWAY_BASE="$BASE" ISSUES_DIR="$T/$who/works" ISSUES_WORK_DIR="$T/$who/works" \
        ISSUES_STATE_DIR="$T/$who/state" ISSUES_THROWAY_WRITE="" SKALE_NO_AUTO_UPDATE=1 "$SCRIPT" "$@" 2>&1); }
out=$(net n init privateproj --code 0000000000000000dead); rc=$?
[ "$rc" -eq 1 ] && [ ! -e "$T/n/works/privateproj" ] && [ ! -e "$T/n/repo/.work" ] && ok || bad "wrong code must set up nothing (rc=$rc: $out)"
out=$(net n init privateproj --code "$CODE"); rc=$?
[ "$rc" -eq 0 ] && [ -f "$T/n/works/privateproj/issues/backlog/other-secret.md" ] && [ "$(cat "$T/n/state/throway-key")" = "$ROOT_KEY" ] && ok || bad "init --code must fetch the boards and remember the code (rc=$rc: $out)"
net n new from-n >/dev/null; rm -rf "$T/m"; net m init privateproj --code "$CODE" >/dev/null
[ -f "$T/m/works/privateproj/issues/backlog/from-n.md" ] && ok || bad "changes of a --code machine must reach the snapshot"
out=$(net m push --all); grep <<<"$out" -q "invite code: $CODE" && ok || bad "push must print the invite code: $out"
# two machines on the snapshot: both sides' work survives, moves stay moves
P=works/privateproj/issues
net n comment from-n "by n" >/dev/null; net m comment from-n "by m" >/dev/null; net n pull --all >/dev/null
grep -q 'by n' "$T/n/$P/backlog/from-n.md" && grep -q 'by m' "$T/n/$P/backlog/from-n.md" && ok || bad "snapshot sync lost a comment: $(cat "$T/n/$P/backlog/from-n.md")"
net n start from-n >/dev/null; net m pull --all >/dev/null
[ -f "$T/m/$P/active/from-n.md" ] && [ ! -e "$T/m/$P/backlog/from-n.md" ] && ok || bad "a move on one machine must not leave a duplicate on the other"
echo local > "$T/m/works/privateproj/note.txt"; net m new from-m >/dev/null; net n pull "$CODE" >/dev/null
[ "$(cat "$T/n/works/privateproj/note.txt")" = local ] && [ -f "$T/n/$P/backlog/from-m.md" ] && ok || bad "pull <code> must bring other files and new issues"
echo unsent > "$T/n/works/privateproj/unsent.txt"; out=$(net n pull)
[ -f "$T/n/works/privateproj/unsent.txt" ] && grep <<<"$out" -q "nothing new for this project" && ok || bad "plain pull must leave the snapshot alone: $out"
out=$(net m init privateproj --code "$CODE"); [ $? -eq 1 ] && grep <<<"$out" -q "not empty" && ok || bad "--code must refuse a machine that has boards: $out"
out=$(net o init freshproj); grep <<<"$out" -q "no invite code" && grep <<<"$out" -qE 'invite code: [0-9a-f]{20}' && ok || bad "init without code must start empty and print its own code: $out"

# ── join never destroys or escapes ─────────────────────────────────────────
seed c sharedproj my-own
out=$(as c join "$BASE/d/team-demo"); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q "already have a board" && [ -f "$(f c backlog/my-own)" ] && [ ! -e "$(f c backlog/task-one)" ] && ok \
    || bad "join must refuse an existing board of the same name (rc=$rc: $out)"
as c join "$BASE/d/team-demo" --force >/dev/null
[ -f "$(f c backlog/my-own)" ] && [ -f "$(f c backlog/task-one)" ] && ok || bad "join --force must merge, not replace"

mkdir -p "$T/victim/issues/backlog"; echo keep > "$T/victim/issues/backlog/keep.md"
mkdir -p "$T/d/works"
printf '{"format":"issues-md-v1","project":"../../victim"}' > "$T/issues.json"; echo x > "$T/x.md"
curl -s -o /dev/null -F "file=@$T/issues.json;filename=issues.json" -F "file=@$T/x.md;filename=backlog--evil.md" "$BASE/?dir=1&name=evil-demo"
out=$(as d join "$BASE/d/evil-demo"); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q "unsafe project name" && [ -f "$T/victim/issues/backlog/keep.md" ] \
    && [ ! -e "$T/victim/issues/backlog/evil.md" ] && ok || bad "remote project name must not escape the works root (rc=$rc: $out)"

bind_a privateproj
out=$(share invite team-demo 2>&1); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q "already exists" && ! grep -q throway_dir "$T/a/works/privateproj/.issues/config" 2>/dev/null && ok \
    || bad "invite must not merge into someone else's folder (rc=$rc: $out)"
bind_a sharedproj

# ── expiry: nothing is deleted locally, push re-creates the folder ─────────
as b new before-expiry >/dev/null                     # A has not seen this one
curl -s -o /dev/null -X DELETE "$BASE/d/team-demo"
out=$(as b pull); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q "HTTP 404" && [ -f "$(f b backlog/task-one)" ] && ok || bad "pull from an expired folder must fail and keep the board (rc=$rc: $out)"
as a push >/dev/null; as b pull >/dev/null
[ -f "$(f b backlog/before-expiry)" ] && ok || bad "re-created folder must not delete what only B had"
as b push >/dev/null; [ "$(code team-demo backlog--before-expiry.md)" = 200 ] && ok || bad "B's issue must return to the re-created folder"
curl -s -o /dev/null -X DELETE "$BASE/d/team-demo"
printf '{"format":"issues-md-v1","project":"x","board_id":"stranger","generation":"1"}' > "$T/issues.json"
curl -s -o /dev/null -F "file=@$T/issues.json;filename=issues.json" "$BASE/?dir=1&name=team-demo"
out=$(as b pull); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q "DIFFERENT board" && [ -f "$(f b backlog/task-one)" ] && ok || bad "a taken-over folder must be refused (rc=$rc: $out)"

# ── write-protected folder ─────────────────────────────────────────────────
out=$(share invite locked-dir --protected --json 2>/dev/null)
PROT=$(echo "$out" | python3 -c "import json,sys; print(json.load(sys.stdin).get('write_token',''))")
[ -n "$PROT" ] && ok || bad "invite --protected --json must return write_token: $out"
grep -rq "$PROT" "$T/a/works" "$T/a/state" && bad "write token must never be stored" || ok
out=$(as a comment task-one "offline-ish"); rc=$?
[ "$rc" -eq 0 ] && grep <<<"$out" -q "HTTP 401" && grep <<<"$out" -q ISSUES_THROWAY_WRITE && ok || bad "autopush without token: loud NOTE, command succeeds (rc=$rc: $out)"
out=$(as a push); rc=$?
[ "$rc" -eq 1 ] && ok || bad "explicit push without token must fail (rc=$rc)"
TOK="$PROT" as a push >/dev/null; remote locked-dir backlog--task-one.md | grep -q 'offline-ish' && ok || bad "push with token must deliver the pending change"
curl -s -o /dev/null -X DELETE -H "X-Throway-Write: $PROT" "$BASE/d/locked-dir"
out=$(as a push); [ "$(code locked-dir BOARD.md)" = 404 ] && grep <<<"$out" -q "refusing to re-create it open" && ok || bad "expired protected folder must not come back unprotected: $out"

# more than one upload batch, umlauts, --off
for i in $(seq 1 45); do cp "$(f a backlog/task-one)" "$(f a "backlog/bulk-$i")"; done
cp "$(f a backlog/task-one)" "$(f a "backlog/prüfung größe")"
share share bulk-demo >/dev/null 2>&1
as e join "$BASE/d/bulk-demo" >/dev/null
diff -r "$T/a/works/sharedproj/issues" "$T/e/works/sharedproj/issues" >/dev/null && ok || bad "large board must arrive byte-identical"
out=$(as e pull); grep <<<"$out" -q '0 issue(s) in, 0 out' && ok || bad "second sync must be a no-op: $out"
# default name: random id, fits throway's rule, stable while shared, new after --off
key_of() { python3 -c "import json,sys; print(json.load(sys.stdin)['key'])"; }
as a share --off >/dev/null
seed a My_Very.Long-Project_Name one; bind_a My_Very.Long-Project_Name
k1=$(share share --json 2>/dev/null | key_of); k2=$(share share --json 2>/dev/null | key_of)
as a share --off >/dev/null; k3=$(share share --json 2>/dev/null | key_of)
echo "$k1" | grep -qE '^my-very-long-p-issues-[0-9a-f]{10}$' && [ "${#k1}" -le 32 ] && [ "$(code "$k1" BOARD.md)" = 200 ] && ok || bad "default folder name must carry a random id: $k1"
[ "$k1" = "$k2" ] && [ -n "$k3" ] && [ "$k1" != "$k3" ] && ok || bad "id must stay while shared and change after --off: $k1 $k2 $k3"
bind_a sharedproj; share share bulk-demo >/dev/null 2>&1
as a share --off >/dev/null; grep -q '^throway_dir' "$T/a/works/sharedproj/.issues/config" && bad "share --off must unbind" || ok

echo "PASS: $PASS  FAIL: $FAIL"
[ "$FAIL" -eq 0 ]
