#!/usr/bin/env bash
# issues test suite
#   bash tests/issues/test.sh
set -uo pipefail
cd "$(dirname "$0")/../.."

SKILL=skills/issues
SCRIPT="$PWD/$SKILL/issues"
PASS=0; FAIL=0

ok()   { PASS=$((PASS+1)); }
bad()  { FAIL=$((FAIL+1)); echo "  FAIL: $1" >&2; }

# run_in <dir> <args...> — run the CLI from a dir (project resolution walks up).
# Output is CAPTURED (var or grep on the captured string), never piped live into
# `grep -q`: with `set -o pipefail`, a `run_in … | grep -q` pipeline dies with
# SIGPIPE (141) once grep exits after its first match — the `&& ok` after it
# silently never runs.
run_in() { local d="$1"; shift; (cd "$d" && "$SCRIPT" "$@" 2>&1); }
# run_out: stdout only (stderr to run-private file) — JSON consumers parse stdout, not stderr notices
run_out() { local d="$1"; shift; (cd "$d" && "$SCRIPT" "$@" 2>"$TEST_ROOT/last.err"); }

echo "issues tests"
echo "------------"

# ── structure ──────────────────────────────────────────────────────────────
[ -f "$SKILL/SKILL.md" ] && ok || bad "SKILL.md missing"
[ -f "$SKILL/install.sh" ] && ok || bad "install.sh missing"
[ -f "$SKILL/install.bat" ] && ok || bad "install.bat missing"
[ -x "$SCRIPT" ] && ok || bad "issues not executable"
[ -f "$SKILL/.gitignore" ] && ok || bad ".gitignore missing"
[ "$(wc -l < "$SKILL/SKILL.md" | tr -d ' ')" -le 99 ] && ok || bad "SKILL.md over 99 lines — disclose detail to references/ (progressive disclosure), don't compress"
# launcher conventions (CODING_RULES): symlink resolution + shared scripts/lib/launcher.sh
grep -q 'BASH_SOURCE\[0\]' "$SCRIPT" && ok || bad "launcher must resolve symlinks via BASH_SOURCE[0]"
grep -q 'scripts/lib/launcher\.sh' "$SCRIPT" && ok || bad "launcher must source scripts/lib/launcher.sh"
grep -q -- '--update|--self-update)' scripts/lib/launcher.sh && ok || bad "launcher.sh must support --update"
grep -q -- '--selfcheck)' scripts/lib/launcher.sh && ok || bad "launcher.sh must support --selfcheck"
grep -q 'GIT_ROOT=' scripts/lib/launcher.sh && ok || bad "launcher.sh must walk up to GIT_ROOT (cwd-independent auto-update)"
grep -q '\.last-update' scripts/lib/launcher.sh && ok || bad "launcher.sh must write .last-update"
bash -n "$SCRIPT" && ok || bad "bash -n syntax check failed"

# every command: listed in --help AND exercised in this suite (explicit list —
# a new command fails here until both are true; trimmed from the central
# mirror 2026-10-15: explicit lists read trivially, misparse nothing)
for c in board board-html init doctor new comment check assign label ls todo next find mine done show set start review cancel triage archive purge pull push invite join; do
    if "$SCRIPT" --help 2>&1 | grep -q "issues $c " && grep -qw "$c" "$0" tests/issues/throway.sh; then ok
    else bad "command '$c' must be in --help AND exercised in this suite"; fi
done

# ── sandbox board (isolated ISSUES_DIR + fake repo with .handoff) ──────────
TEST_ROOT="$(mktemp -d)"
trap 'rm -rf "$TEST_ROOT"' EXIT
export ISSUES_DIR="$TEST_ROOT/works"            # the shared works root (single dir — no separate bundle since 1.4.0)
export ISSUES_WORK_DIR="$TEST_ROOT/works"
export ISSUES_STATE_DIR="$TEST_ROOT/state"
export ISSUES_THROWAY_BASE="https://invalid.invalid"   # tests stay offline — bootstrap pull/push must fail into their NOTE branches
# independent of everything below (own temp dirs, own server) — runs alongside, collected at the end
env -u ISSUES_DIR -u ISSUES_WORK_DIR -u ISSUES_STATE_DIR -u ISSUES_THROWAY_BASE bash tests/issues/throway.sh >"$TEST_ROOT/throway.out" 2>&1 &
TW_PID=$!
REPO="$TEST_ROOT/repo"
mkdir -p "$REPO/.git"                     # repo marker — init refuses non-repo roots (walk-up trap guard)

# init: 5 columns + container link (idempotent; default name .work)
grep <<<"$(run_in "$REPO" init testproj)" -q "board:" && ok || bad "init did not report board"
[ -d "$TEST_ROOT/works/testproj/issues/backlog" ] && ok || bad "backlog column missing after init"
[ -L "$REPO/.work" ] && ok || bad ".work symlink missing after init"
# works root: repo link points DIRECTLY at the works entry (no bundle indirection since 1.4.0)
[ "$(readlink "$REPO/.work")" = "$TEST_ROOT/works/testproj" ] && ok || bad "repo .work must point at the works entry"
ls "$TEST_ROOT/works/testproj/issues/backlog" >/dev/null 2>&1 && ok || bad "works entry must resolve to the board"
run_in "$REPO" init testproj >/dev/null && ok || bad "init not idempotent (2nd run failed)"

# happy path: new → start → review → done
grep <<<"$(run_in "$REPO" new happy-path)" -q "backlog/happy-path.md" && ok || bad "new did not create in backlog"
grep -q "^state: OPEN" "$TEST_ROOT/works/testproj/issues/backlog/happy-path.md" && ok || bad "new must stamp state OPEN"
grep <<<"$(run_in "$REPO" start happy-path)" -q "WIP" && ok || bad "start did not set WIP"
[ -f "$TEST_ROOT/works/testproj/issues/active/happy-path.md" ] && ok || bad "start did not move to active/"
grep <<<"$(run_in "$REPO" review happy-path)" -q "FOR_REVIEW" && ok || bad "review did not set FOR_REVIEW"
grep <<<"$(run_in "$REPO" done happy-path)" -q "DONE" && ok || bad "done did not set DONE"
[ -f "$TEST_ROOT/works/testproj/issues/archive/happy-path.md" ] && ok || bad "done did not move to archive/"
# regression: done <slug> must SET DONE, not list archive
grep -q "^state: DONE" "$TEST_ROOT/works/testproj/issues/archive/happy-path.md" && ok || bad "done <slug> must set state DONE (regression: was 'ls archive')"

# board / ls / show (live issue present so ls has something to list)
run_in "$REPO" new live-one >/dev/null
out=$(run_in "$REPO" board); grep <<<"$out" -q "total" && ok || bad "board did not print total"
out=$(run_out "$REPO" board --json)
echo "$out" | python3 -c "import json,sys; d=json.load(sys.stdin); assert d['project']=='testproj' and d['total']>=2" 2>/dev/null \
    && ok || bad "board --json invalid: $out"
out=$(run_in "$REPO" ls --tsv); grep <<<"$out" -q "live-one" && ok || bad "ls --tsv missing live issue"
out=$(run_in "$REPO" ls all --tsv); grep <<<"$out" -q "happy-path" && ok || bad "ls all --tsv missing archived issue"
out=$(run_in "$REPO" show happy-path); grep <<<"$out" -q "^state: DONE" && ok || bad "show did not print issue"
out=$(run_out "$REPO" show happy-path --json)
echo "$out" | python3 -c "import json,sys; d=json.load(sys.stdin); assert d['slug']=='happy-path' and d['state']=='DONE' and d['column']=='archive'" 2>/dev/null \
    && ok || bad "show --json invalid: $out"
out=$(run_out "$REPO" ls --json)
echo "$out" | python3 -c "import json,sys; d=json.load(sys.stdin); assert isinstance(d,list) and any(x['slug']=='live-one' for x in d)" 2>/dev/null \
    && ok || bad "ls --json broken: $out"
# empty ls --json must emit valid JSON [] (not "No issues.")
out=$(run_out "$REPO" ls active --json)
[ "$out" = "[]" ] && ok || bad "empty ls --json must return '[]', got: $out"

# one-shot rich new + comment + assign + label
out=$(run_in "$REPO" new rich-one --module mymod --triage ready-for-agent --task "Fix 401" --context "Seen on relay")
RICH="$TEST_ROOT/works/testproj/issues/backlog/rich-one.md"
[ -f "$RICH" ] && grep -q '^module: mymod' "$RICH" && grep -q '^triage: ready-for-agent' "$RICH" && grep -q 'Fix 401' "$RICH" && ok \
    || bad "rich new flags did not populate frontmatter/body"
out=$(run_in "$REPO" comment rich-one "landed in abc1234")
grep -q '^## Comments' "$RICH" && grep -q 'landed in abc1234' "$RICH" && ok || bad "comment did not append entry"
out=$(run_in "$REPO" assign rich-one pi5)
grep -q '^to: pi5' "$RICH" && ok || bad "assign did not set to:"
out=$(run_in "$REPO" assign rich-one --clear)
grep -q '^to:$' "$RICH" && ok || bad "assign --clear did not clear to:"
out=$(run_in "$REPO" label rich-one ready-for-human)
grep -q '^triage: ready-for-human' "$RICH" && ok || bad "label did not update triage:"
rm -f "$RICH"

# live-link guard (issue issues-init-repoints-live-work-link): init refuses to
# re-point an existing live .work link without --force
out=$(run_in "$REPO" init otherproj); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q "refusing to re-point live" && ok \
    || bad "init must refuse to silently re-point live .work (rc=$rc: $out)"
[ "$(readlink "$REPO/.work")" = "$TEST_ROOT/works/testproj" ] && ok \
    || bad "refused init must leave existing .work intact"
out=$(run_in "$REPO" init otherproj --force); rc=$?
[ "$rc" -eq 0 ] && [ "$(readlink "$REPO/.work")" = "$TEST_ROOT/works/otherproj" ] && ok \
    || bad "init --force must allow intentional re-point (rc=$rc)"
# restore original testproj link
run_in "$REPO" init testproj --force >/dev/null
rm -rf "$TEST_ROOT/works/otherproj"

# todo/mine — dispatched + documented (coverage mirror), never exercised before:
# clean death outside a board (deterministic on every machine, no identity needed)
NOBOARD="$TEST_ROOT/noboard"; mkdir -p "$NOBOARD/.git"
out=$(run_in "$NOBOARD" todo); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q "no issues dir" && ok || bad "todo must die cleanly without a board (rc=$rc: $out)"
out=$(run_in "$NOBOARD" mine); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q "no issues dir" && ok || bad "mine must die cleanly without a board (rc=$rc: $out)"

# ── regression: flag without value must die cleanly (was: unbound variable) ─
for flag in --module --triage --to --from --state --sort; do
    out=$(run_in "$REPO" ls "$flag" ""); rc=$?
    # empty value arg: ls_opts must not crash with 'unbound variable'
    grep <<<"$out" -q "unbound variable" && bad "ls $flag crashed with unbound variable (regression)" || ok
done
out=$(run_in "$REPO" ls --module); rc=$?
[ "$rc" -eq 1 ] && [ "${out#issues: }" != "$out" ] && ok || bad "ls --module (no value) must die with 'issues: … needs a value', got rc=$rc: $out"
out=$(run_in "$REPO" board-html --out); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q "needs a value" && ok || bad "board-html --out (no value) must die cleanly"

# ── regression: bad slugs must be rejected (was: silently accepted, broke rows) ─
for slug in "test|pipe" "test space" "test/slash" "$(printf 'test\ttab')"; do
    out=$(run_in "$REPO" new "$slug"); rc=$?
    [ "$rc" -eq 1 ] && grep <<<"$out" -q "bad slug" && ok || bad "new must reject slug '$slug' (regression: pipe/tab/space/slash break rows)"
done
# no stray files created by rejected slugs (happy-path is archived; live-one is the only live .md)
n=$(find "$TEST_ROOT/works/testproj/issues" -name "*.md" | wc -l | tr -d ' ')
[ "$n" -eq 2 ] && ok || bad "rejected slugs must not create files (found $n .md files)"

# duplicate slug in LIVE columns → loud refusal (archive/ + live may coexist by design)
cp "$TEST_ROOT/works/testproj/issues/backlog/live-one.md" "$TEST_ROOT/works/testproj/issues/active/live-one.md"
out=$(run_in "$REPO" show live-one); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q "duplicate slug" && ok || bad "duplicate live slug must die loudly (live_dup_guard)"
rm "$TEST_ROOT/works/testproj/issues/active/live-one.md"

# ── find: full-text search — cases in fixtures/find-cases.tsv (pattern|flags|expected slugs) ─
run_in "$REPO" new find-body >/dev/null
FIND="$TEST_ROOT/works/testproj/issues/backlog/find-body.md"
printf '\nFix the *Silent* 401 on the relay.\n' >> "$FIND"
sed -i.bak 's|^module: .*|module: sttts/lausch-mac|' "$FIND" && rm -f "$FIND.bak"
while IFS='|' read -r pat flags want; do
    case "$pat" in ''|'#'*) continue ;; esac
    out=$(run_out "$REPO" find "$pat" $flags --tsv); rc=$?
    got=$(echo "$out" | awk -F'\t' 'NR>1{print $4}' | paste -sd' ' -)
    [ "$got" = "$want" ] && ok || bad "find '$pat' ${flags:-(live)} → expected '$want', got '$got' (rc=$rc)"
done < "$PWD/tests/issues/fixtures/find-cases.tsv"
out=$(run_in "$REPO" find 401); rc=$?
[ "$rc" -eq 0 ] && grep <<<"$out" -q '^.*MATCH$' && grep <<<"$out" -q 'Silent' && ok || bad "find (table) must exit 0 and carry a MATCH column with the hit line (rc=$rc)"
out=$(run_in "$REPO" find nosuchthing-xyz); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q "No issues match 'nosuchthing-xyz'" && ok || bad "find without a hit must exit 1 and say so (rc=$rc: $out)"
out=$(run_in "$REPO" find); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q 'find <pattern>' && ok || bad "find without a pattern must die with usage (rc=$rc: $out)"
out=$(run_in "$REPO" find 401 --json); grep <<<"$out" -q '"match":"' && ok || bad "find --json must carry the hit as 'match'"
rm -f "$FIND"
n=$(find "$TEST_ROOT/works/testproj/issues" -name '*.md' | wc -l | tr -d ' ')
[ "$n" -eq 2 ] && ok || bad "find tests must leave the board as found (found $n .md files, expected 2)"

# set with bad state
out=$(run_in "$REPO" set happy-path BLOED); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q "bad state" && ok || bad "set must reject bad state"

# cancel without a reason must still exit 0 (regression: trailing `[ $# -gt 0 ] && {…}` returned 1)
run_in "$REPO" new cancel-noreason >/dev/null
run_in "$REPO" cancel cancel-noreason >/dev/null && ok || bad "cancel <slug> without reason must exit 0 (regression: function returned 1)"
grep -q "^state: CANCELLED" "$TEST_ROOT/works/testproj/issues/cancelled/cancel-noreason.md" && ok || bad "cancel-noreason not in cancelled/ with CANCELLED"
# cancel with reason: reason appended, exit 0
run_in "$REPO" new cancel-reason >/dev/null
run_in "$REPO" cancel cancel-reason "duplicate of other" >/dev/null && ok || bad "cancel <slug> <reason> must exit 0"
grep -q "duplicate of other" "$TEST_ROOT/works/testproj/issues/cancelled/cancel-reason.md" && ok || bad "cancel reason not appended"

# purge: interactive abort (n) and forced (-y)
run_in "$REPO" new purge-me >/dev/null
run_in "$REPO" done purge-me >/dev/null
echo "n" | run_in "$REPO" purge >/dev/null
[ -f "$TEST_ROOT/works/testproj/issues/archive/purge-me.md" ] && ok || bad "purge aborted (n) must keep the file"
grep <<<"$(run_in "$REPO" purge -y purge-me)" -q "1 purged" && ok || bad "purge -y did not purge"
[ ! -f "$TEST_ROOT/works/testproj/issues/archive/purge-me.md" ] && ok || bad "purged file still exists"

# purge pre-snapshot (2026-10-23): ONE manual commit of the doomed files right
# before deletion — single-writer safety net, NO timer (autocommit ban intact).
# Sandbox: git-init the works root so the snapshot has a repo to commit into.
git -C "$TEST_ROOT/works" init -q
printf 'x' > "$TEST_ROOT/works/testproj/.marker"   # give the repo an initial commit target
git -C "$TEST_ROOT/works" add -A && git -C "$TEST_ROOT/works" commit -qm init
run_in "$REPO" new snap-me >/dev/null
run_in "$REPO" done snap-me >/dev/null
PURGE_OUT="$(run_in "$REPO" purge -y snap-me)"
grep <<<"$PURGE_OUT" -q "snapshot" && ok || bad "purge must snapshot before deleting (git repo present)"
SNAP_HASH="$(echo "$PURGE_OUT" | sed -n 's/.*snapshot \([0-9a-f]*\).*/\1/p' | head -1)"
[ -n "$SNAP_HASH" ] && ok || bad "no snapshot hash reported"
[ ! -f "$TEST_ROOT/works/testproj/issues/archive/snap-me.md" ] && ok || bad "snap-me should be deleted after purge"
git -C "$TEST_ROOT/works" checkout -q "$SNAP_HASH" -- testproj/issues/archive/snap-me.md 2>/dev/null
grep -q "state: DONE" "$TEST_ROOT/works/testproj/issues/archive/snap-me.md" 2>/dev/null \
  && ok || bad "recovery via snapshot checkout must restore the file (state DONE)"
git -C "$TEST_ROOT/works" checkout -q HEAD -- testproj/issues 2>/dev/null || true   # clean the restore for later tests
rm -f "$TEST_ROOT/works/testproj/issues/archive/snap-me.md"

# board-html: renders + escapes (live issue present so it has something to render)
out=$(run_in "$REPO" board-html --out "$TEST_ROOT/board.html" --title '<script>x</script>')
[ -f "$TEST_ROOT/board.html" ] && ok || bad "board-html did not write output"
grep -q '<script>x</script>' "$TEST_ROOT/board.html" && bad "board-html title not HTML-escaped (XSS)" || ok

# doctor: fresh nonexistent root, no container link → problems reported, exit 1
# (ISSUES_DIR points at a path that does NOT exist yet — the suite's own root
# was already created by init, so use a fresh subdir)
DOCTOR_DIR="$TEST_ROOT/doctor-cwd"
mkdir -p "$DOCTOR_DIR"
DOCTOR_ROOT="$TEST_ROOT/doctor-handoffs"
out=$(ISSUES_DIR="$DOCTOR_ROOT" run_in "$DOCTOR_DIR" doctor); rc=$?
[ "$rc" -eq 1 ] && ok || bad "doctor must exit 1 when problems found (rc=$rc)"
grep <<<"$out" -q "synced root missing" && ok || bad "doctor must warn about missing root"
grep <<<"$out" -q "no git history in root" && ok || bad "doctor must warn about missing versioning"
grep <<<"$out" -q "problem(s)" && ok || bad "doctor must report problem count"
# legacy compat: a repo with only an old-name .handoff link still resolves
LEGACY_RE="$TEST_ROOT/legacy-repo"; mkdir -p "$LEGACY_RE/.git"
ln -s "$TEST_ROOT/works/testproj" "$LEGACY_RE/.handoff"
out=$(run_in "$LEGACY_RE" board)
grep <<<"$out" -q "project: testproj" && ok || bad "legacy .handoff link must still resolve (got: $out)"

# init migrates a legacy link to the configured name
out=$(run_in "$LEGACY_RE" init testproj)
[ -L "$LEGACY_RE/.work" ] && [ ! -e "$LEGACY_RE/.handoff" ] && ok || bad "init must migrate legacy .handoff → .work"

# ISSUES_LINK_NAME env: init creates the configured name
ENVNAME_RE="$TEST_ROOT/envname-repo"; mkdir -p "$ENVNAME_RE/.git"
out=$(ISSUES_LINK_NAME=.tasks run_in "$ENVNAME_RE" init testproj)
[ -L "$ENVNAME_RE/.tasks" ] && ok || bad "ISSUES_LINK_NAME must drive the created link name"
out=$(ISSUES_LINK_NAME=.tasks run_in "$ENVNAME_RE" board)
grep <<<"$out" -q "project: testproj" && ok || bad "walk-up must honor ISSUES_LINK_NAME"

# doctor detects live duplicate slugs and state↔column drift
cp "$TEST_ROOT/works/testproj/issues/backlog/live-one.md" "$TEST_ROOT/works/testproj/issues/active/live-one.md"
out=$(run_in "$REPO" doctor); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q "duplicate live slug 'live-one'" && grep <<<"$out" -q "state↔column drift" && ok \
    || bad "doctor must flag duplicate live slug and state↔column drift (rc=$rc: $out)"
rm -f "$TEST_ROOT/works/testproj/issues/active/live-one.md"

# --fix: creates missing columns + pins identity (HANDOFF_ME unset, ~/.handoff-me absent → hostname)
# run inside REPO after removing one column
rmdir "$TEST_ROOT/works/testproj/issues/review"
out=$(run_in "$REPO" doctor --fix); rc=$?
[ -d "$TEST_ROOT/works/testproj/issues/review" ] && ok || bad "doctor --fix must recreate missing column"
grep <<<"$out" -q "created missing columns" && ok || bad "doctor --fix must report created columns"
# unknown flag dies cleanly
out=$(run_in "$REPO" doctor --bogus); rc=$?
[ "$rc" -eq 1 ] && grep <<<"$out" -q "unknown doctor flag" && ok || bad "doctor --bogus must die cleanly"

# help (capture first — help output is large; echo|grep -q can SIGPIPE under pipefail)
out=$(run_in "$REPO" help); grep <<<"$out" -q "TROUBLESHOOTING" && ok || bad "help missing TROUBLESHOOTING section"
grep <<<"$out" -q "done <slug>" && ok || bad "help must document done <slug>"

# launcher flags
out=$(run_in "$REPO" --selfcheck); grep <<<"$out" -q "selfcheck" && ok || bad "--selfcheck broken"

# ── works bootstrap: no shared works dir → pull attempt (offline → NOTE, not fatal) ──
BOOT_RE="$TEST_ROOT/boot-repo"; mkdir -p "$BOOT_RE/.git"
rm -rf "$TEST_ROOT/works"                      # simulate: no shared works root on this machine
out=$(ISSUES_THROWAY_BASE="https://invalid.invalid" run_in "$BOOT_RE" init bootproj); rc=$?
[ "$rc" -eq 0 ] && ok || bad "init must survive a failed bootstrap pull (rc=$rc)"
[ -d "$TEST_ROOT/works" ] && ok || bad "init must create the works dir even without a snapshot"
grep <<<"$out" -q "no snapshot\|starting empty" && ok || bad "init must report the empty-bootstrap NOTE"
# ── works bootstrap: works dir present → push attempt (offline → NOTE, not fatal) ──
out=$(ISSUES_THROWAY_BASE="https://invalid.invalid" run_in "$BOOT_RE" init bootproj); rc=$?
[ "$rc" -eq 0 ] && ok || bad "init must survive a failed bootstrap push (rc=$rc)"
grep <<<"$out" -q "could not push" && ok || bad "init must report the failed push NOTE"

# ── init outside a repo: refuse (a link at a non-repo root is a walk-up trap) ──
NOREPO="$TEST_ROOT/no-repo"; mkdir -p "$NOREPO"
out=$(run_in "$NOREPO" init testproj 2>&1); rc=$?
[ "$rc" -ne 0 ] && ok || bad "init outside a repo must fail (rc=$rc)"
[ ! -e "$NOREPO/.work" ] && ok || bad "init outside a repo must not plant .work"
grep <<<"$out" -q "no repo root" && ok || bad "init must explain the repo-root refusal"

# ── legacy handoffs root → works migration ──
MIG_RE="$TEST_ROOT/mig-repo"; mkdir -p "$MIG_RE/.git"
rm -rf "$TEST_ROOT/works"
mkdir -p "$TEST_ROOT/handoffs/legacyproj/issues/backlog"        # works fehlt, legacy da
echo x > "$TEST_ROOT/handoffs/legacyproj/issues/backlog/keep.md"
out=$(run_in "$MIG_RE" init legacyproj)
[ -d "$TEST_ROOT/works/legacyproj/issues/backlog" ] && ok || bad "legacy rename: works root missing after init"
[ -f "$TEST_ROOT/works/legacyproj/issues/backlog/keep.md" ] && ok || bad "legacy rename: content lost"
[ ! -d "$TEST_ROOT/handoffs" ] && ok || bad "legacy rename: old root still there"
grep <<<"$out" -q "renamed" && ok || bad "legacy rename must be reported"

# ── legacy merge: both roots exist, legacy has a unique entry ──
mkdir -p "$TEST_ROOT/handoffs/onlyproj/issues" "$TEST_ROOT/works/legacyproj"
echo y > "$TEST_ROOT/handoffs/onlyproj/issues/unique.md"
cp "$TEST_ROOT/works/legacyproj"/* /dev/null 2>/dev/null || true
out=$(run_in "$MIG_RE" init legacyproj)
[ -d "$TEST_ROOT/works/onlyproj" ] && ok || bad "legacy merge: unique entry not moved"
[ ! -d "$TEST_ROOT/handoffs" ] && ok || bad "legacy merge: old root still there"
grep <<<"$out" -q "merged" && ok || bad "legacy merge must be reported"

# a legacy copy never costs an issue: identical goes, unique moves, different stays
mkdir -p "$TEST_ROOT/handoffs/legacyproj/issues/"{backlog,active} "$TEST_ROOT/works/legacyproj/issues/archive"
echo x > "$TEST_ROOT/handoffs/legacyproj/issues/backlog/keep.md"
echo u > "$TEST_ROOT/handoffs/legacyproj/issues/backlog/only-legacy.md"
echo old > "$TEST_ROOT/handoffs/legacyproj/issues/active/moved.md"; echo new > "$TEST_ROOT/works/legacyproj/issues/archive/moved.md"
out=$(run_in "$MIG_RE" init legacyproj)
[ -f "$TEST_ROOT/works/legacyproj/issues/backlog/only-legacy.md" ] && ok || bad "legacy merge lost an issue of a project that exists on both sides: $out"
[ ! -e "$TEST_ROOT/works/legacyproj/issues/active/moved.md" ] && grep -qr old "$TEST_ROOT"/handoffs.migrated-*/legacyproj && [ ! -d "$TEST_ROOT/handoffs" ] && ok || bad "a differing legacy copy must be kept aside: $out"

# ── pull (offline → NOTE, rc!=0 but board intact) ──
out=$(issues pull --all 2>&1); rc=$?
[ "$rc" -ne 0 ] && ok || bad "pull offline must fail (rc=$rc)"
grep <<<"$out" -q "could not pull" && ok || bad "pull offline must NOTE the failure"

# ── push (offline → NOTE, never fatal) ──
out=$(issues push --all 2>&1); rc=$?
grep <<<"$out" -q "could not push" && ok || bad "push offline must NOTE the failure"
[ "$rc" -eq 0 ] && ok || bad "push offline must stay rc=0 (best-effort, rc=$rc)"

# ── everyday kanban flow: own board so earlier fixtures cannot interfere ───
KB="$TEST_ROOT/kb"; mkdir -p "$KB/.git" "$TEST_ROOT/works/kbproj/issues/"{backlog,active,review,archive,cancelled}
ln -s "$TEST_ROOT/works/kbproj" "$KB/.work"; KI="$TEST_ROOT/works/kbproj/issues"
as() { local w="$1"; shift; (cd "$KB" && HANDOFF_ME="$w" "$SCRIPT" "$@" 2>&1); }
has() { grep -qF -- "$2" <<<"$1"; }
# new: criteria + priority land in the file; an empty task and a bad slug are called out
out=$(as mac new low-one --task t --triage ready-for-agent --priority low)
as mac new high-one --task t --triage ready-for-agent --priority high --accept "works" --accept "tested" >/dev/null
as mac new plain-one --task t --triage ready-for-agent >/dev/null
as mac new raw-one --task t >/dev/null
as mac new theirs-one pi5 --task t --triage ready-for-agent >/dev/null
[ "$(grep -c '^- \[ \] ' "$KI/backlog/high-one.md")" = 2 ] && grep -q '^priority: high' "$KI/backlog/high-one.md" && ok || bad "new --accept/--priority not written"
has "$(as mac new empty-one)" "task is empty" && ok || bad "new without --task must say the issue is unusable"
has "$(as mac new 'Mein Titel: zwei')" "try: mein-titel-zwei" && ok || bad "bad slug must suggest a valid one"
# next: priority order, only ready + free issues
got=$(as mac next --json | python3 -c "import json,sys; print(' '.join(x['slug'] for x in json.load(sys.stdin)))")
[ "$got" = "high-one plain-one low-one" ] && ok || bad "next order wrong: $got"
# start claims; nobody else gets it, the owner may go on, --force takes over
as mac start high-one >/dev/null; grep -q '^to: mac@kb$' "$KI/active/high-one.md" && ok || bad "start must claim the issue"
out=$(as pi5 start high-one); rc=$?
[ "$rc" -eq 1 ] && has "$out" "already being worked on by mac@kb" && ok || bad "start must refuse a claimed issue (rc=$rc: $out)"
has "$(as mac start high-one)" "already in progress" && ok || bad "own claim: go on with a note"
has "$(as mac next)" "in progress" && ! has "$(as pi5 next)" "high-one" && ok || bad "next: my own work first, never somebody else's"
has "$(as mac board)" "high-one  (mac@kb)" && ok || bad "board must show who works on what"
as pi5 start high-one --force >/dev/null; grep -q '^to: pi5@kb$' "$KI/active/high-one.md" && ok || bad "start --force must take over"
# review/done keep their text and remind of open boxes; the request comes back to its author
out=$(as pi5 review high-one "check: run suite"); has "$out" "2 unchecked" && grep -q 'check: run suite' "$KI/review/high-one.md" && ok || bad "review text/box reminder: $out"
has "$(as mac todo)" "high-one" && ok || bad "todo must show my request that waits for review"
has "$(as mac check high-one)" "2  [ ] tested" && as mac check high-one 9 >/dev/null; rc=$?
[ "$rc" -eq 1 ] && [ "$(grep -c '^- \[ \]' "$KI/review/high-one.md")" = 2 ] && ok || bad "check: list numbered, refuse unknown numbers, change nothing"
as mac check high-one 2 >/dev/null; grep -q '^- \[x\] tested' "$KI/review/high-one.md" && grep -q '^- \[ \] works' "$KI/review/high-one.md" && ok || bad "check must tick exactly the given box"
as mac check high-one 1 >/dev/null
out=$(as mac done high-one "landed in abc1234"); ! has "$out" unchecked && grep -q 'landed in abc1234' "$KI/archive/high-one.md" && ok || bad "done must keep the result: $out"
# todo: work handed to this repo counts, work for other machines does not
as mac assign plain-one kb >/dev/null; out=$(as mac todo --tsv)
has "$out" plain-one && ! has "$out" theirs-one && ok || bad "todo must include work assigned to this repo only: $out"
# comments stay in their section, also multi-line ones
printf '\n## Comments\n\n- old\n\n## Later\n\ntext\n' >> "$KI/backlog/low-one.md"
printf 'line one\n## not a heading' | as mac comment low-one - >/dev/null
as mac comment low-one second >/dev/null
[ "$(sed -n '/second$/=' "$KI/backlog/low-one.md")" -lt "$(sed -n '/^## Later/=' "$KI/backlog/low-one.md")" ] && [ "$(grep -c '^## not' "$KI/backlog/low-one.md")" = 0 ] && ok || bad "comment left its section: $(cat "$KI/backlog/low-one.md")"
# column and state move together on every path; doctor accepts that and survives odd states
as mac triage low-one active >/dev/null; grep -q '^state: WIP' "$KI/active/low-one.md" && ok || bad "triage must set the matching state"
as mac set low-one for_review >/dev/null && [ -f "$KI/review/low-one.md" ] && ok || bad "set must accept lower case"
as mac start plain-one >/dev/null
has "$(as mac doctor)" "no state↔column drift" && ok || bad "a normally started issue is no drift: $(as mac doctor)"
sed -i.bak 's/^state: .*/state: REVIEW/' "$KI/review/low-one.md" && rm "$KI/review/low-one.md.bak"
out=$(as mac doctor); has "$out" "unknown state 'REVIEW'" && has "$out" "problem(s)" && ok || bad "doctor must report odd states and finish: $out"
# a refused move changes nothing
cp "$KI/active/plain-one.md" "$KI/archive/plain-one.md"; as mac done plain-one >/dev/null
grep -q '^state: WIP' "$KI/active/plain-one.md" && ok || bad "refused done must not change the state"
# help per command, never an issue called --help
for c in new start review done next todo comment check triage push share; do
    out=$(as mac "$c" --help); [ $? -eq 0 ] && has "$out" "issues $([ "$c" = share ] && echo invite || echo "$c")" && [ "$(echo "$out" | wc -l)" -lt 25 ] && ok || bad "$c --help: $out"
done
[ -z "$(find "$KI" -name '*help*')" ] && ok || bad "--help created an issue"
has "$(as mac show low)" "did you mean: low-one" && ok || bad "not found must suggest slugs"
# long tables are cut with a hint, json stays complete
for i in $(seq 1 55); do cp "$KI/backlog/raw-one.md" "$KI/backlog/bulk-$i.md"; done
out=$(as mac ls backlog); has "$out" "more (filter" && [ "$(echo "$out" | wc -l | tr -d ' ')" = 52 ] && ok || bad "table must stop at 50 rows with a hint: $(echo "$out" | wc -l) lines, $(echo "$out" | tail -1)"
[ "$(as mac ls backlog --json | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))')" = 58 ] && ok || bad "json must stay complete"
# parallel sessions: nothing lost, no lock left behind; a dead owner does not block
printf '%0.s0123456789abcdef\n' $(seq 1 2000) >> "$KI/backlog/raw-one.md"; before=$(wc -c < "$KI/backlog/raw-one.md")
for r in 1 2 3; do pids=""; for i in 1 2 3 4 5; do as mac comment raw-one "par-$r-$i" >/dev/null & pids="$pids $!"; done; wait $pids; done
[ "$(grep -c 'par-' "$KI/backlog/raw-one.md")" = 15 ] && [ "$(wc -c < "$KI/backlog/raw-one.md")" -gt "$before" ] && ok || bad "parallel comments lost: $(grep -c 'par-' "$KI/backlog/raw-one.md") of 15"
[ ! -e "$ISSUES_STATE_DIR/lock" ] && [ -z "$(find "$KI" -name '.issues-*')" ] && ok || bad "lock or temp file left behind"
mkdir "$ISSUES_STATE_DIR/lock"; echo 999999 > "$ISSUES_STATE_DIR/lock/pid"
as mac label raw-one needs-info >/dev/null && ok || bad "lock of a dead process must not block"
# CRLF files: read, claimed and changed like all others
printf -- '---\r\nstate: WIP\r\nto: bob\r\nmodule: m\r\n---\r\n\r\n## Task\r\n' > "$KI/active/crlf.md"
out=$(as mac start crlf); rc=$?; [ "$rc" -eq 1 ] && has "$out" "worked on by bob" && ok || bad "claim in a CRLF file ignored (rc=$rc: $out)"
as mac start crlf --force >/dev/null; [ "$(grep -c '^---' "$KI/active/crlf.md")" = 2 ] && [ "$(grep -c "$(printf '\r')$" "$KI/active/crlf.md")" = 7 ] && grep -q '^to: mac@kb' "$KI/active/crlf.md" && ok || bad "CRLF file damaged: $(cat -v "$KI/active/crlf.md")"
# frontmatter that never closes: the field is written all the same
printf -- '---\nsome text\n' > "$KI/backlog/open-fm.md"; as mac label open-fm needs-info >/dev/null
[ "$(as mac show open-fm --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["triage"])')" = needs-info ] && ok || bad "label lost on unclosed frontmatter"
# .md in the slug names the same issue; json survives control characters
as mac new dotted.md --task first >/dev/null; as mac new dotted.md --task second >/dev/null
grep -q first "$KI/backlog/dotted.md" && [ ! -e "$KI/backlog/dotted.md.md" ] && ok || bad "new x.md overwrote or doubled an issue"
printf 'needle \033[31mred\n' >> "$KI/backlog/dotted.md"; as mac find needle --json | python3 -c 'import json,sys; json.load(sys.stdin)' && ok || bad "find --json invalid with control characters"

# pushing an unshared project never uploads everything by accident
out=$(as mac push); [ $? -eq 1 ] && has "$out" "not shared" && ok || bad "push on an unshared board must refuse: $out"

# ── 1.12.0: reviews nobody owns, honest transport, from = repo, half frontmatter ──
printf -- '---\nstate: FOR_REVIEW\n---\n\n# by hand\n' > "$KI/review/unowned.md"
printf -- '---\nstate: FOR_REVIEW\nfrom: pi5@x\nto: pi5\n---\n\n# theirs\n' > "$KI/review/theirs.md"
out=$(as mac todo); has "$out" "unowned" && ! has "$out" "theirs" && ok || bad "todo must show a review without from/to, not someone else's: $out"
as mac new mod-from --task t --module lib/x.py >/dev/null
out=$(as mac show mod-from); has "$out" "module: lib/x.py" && ! has "$out" "@lib/x.py" && ok || bad "--module must not leak into from: $out"
# sending a review back keeps the worker; start takes it over
as mac new back-one --task t >/dev/null; as pi5 start back-one >/dev/null; as pi5 review back-one >/dev/null
as mac triage back-one active >/dev/null
has "$(as mac show back-one)" "to: pi5" && has "$(as mac show back-one)" "state: WIP" && ok || bad "triage active must keep the assignee"
# a header without --- becomes the frontmatter instead of a stale second one
printf 'state: FOR_REVIEW\nfrom: pi5@x\nmodule: a + b\n\n# title\n\nstate: in prose\n' > "$KI/review/half-fm.md"
as mac done half-fm >/dev/null; out=$(cat "$KI/archive/half-fm.md")
[ "$(grep -c '^state:' <<<"$out")" = 2 ] && has "$out" "state: in prose" && ! has "$out" "FOR_REVIEW" && has "$(as mac show half-fm --json)" '"from": "pi5@x"' && ok || bad "header without --- not adopted: $out"
printf 'note: call Bob\n\ntext\n' > "$KI/review/prose.md"; as mac done prose >/dev/null
has "$(sed -n '/^---$/,$p' "$KI/archive/prose.md" | tail -n +4)" "note: call Bob" && ok || bad "prose must stay in the body: $(cat "$KI/archive/prose.md")"
# an installed Syncthing is no transport: only a synced folder above the root is
mkdir -p "$TEST_ROOT/fakebin"; printf '#!/bin/sh\n' > "$TEST_ROOT/fakebin/syncthing"; chmod +x "$TEST_ROOT/fakebin/syncthing"
out=$(PATH="$TEST_ROOT/fakebin:$PATH" as mac doctor); has "$out" "ok    transport: Syncthing" && bad "doctor must not trust an installed Syncthing: $out" || ok
: > "$ISSUES_STATE_DIR/throway-sync"
out=$(as mac doctor); has "$out" "uploads ALL projects" && ok || bad "doctor must say that changes upload everything: $out"
rm "$ISSUES_STATE_DIR/throway-sync"; mkdir "$TEST_ROOT/.stfolder"
has "$(as mac doctor)" "ok    transport: Syncthing" && ok || bad "a .stfolder above the root is Syncthing"
rmdir "$TEST_ROOT/.stfolder"

# ── sharing one project through a throway folder (own file, own mock) ──────
wait "$TW_PID"; tw_rc=$?; tw_out=$(cat "$TEST_ROOT/throway.out")
echo "$tw_out" | grep -E '^  (FAIL|WARN)' >&2
tw_pass=$(echo "$tw_out" | sed -n 's/^PASS: \([0-9]*\).*/\1/p'); tw_fail=$(echo "$tw_out" | sed -n 's/.*FAIL: \([0-9]*\)$/\1/p')
PASS=$((PASS + ${tw_pass:-0})); FAIL=$((FAIL + ${tw_fail:-0}))
[ "$tw_rc" -eq 0 ] || [ "${tw_fail:-0}" -gt 0 ] || bad "throway.sh died (rc=$tw_rc): $(echo "$tw_out" | tail -3)"

echo
echo "PASS: $PASS  FAIL: $FAIL"
[ "$FAIL" -eq 0 ]
