#!/usr/bin/env bash
# tests/skillbert/test.sh — skillbert integration suite.
# Real invocations against a sandboxed fixture HOME (no touching the real
# ~/.pi or ~/.agents). Each case pins a bug found in the v2.1→v3.1 sessions:
#   - group discovery (discover_groups passed the group dir itself)
#   - pattern forms (skills/<name>/SKILL.md form was unmatched)
#   - settings_path (user:.agents resolved to a nonexistent file)
#   - park/unpark symlink handling (park moved the link, not the target)
#   - JSON output (PosixPath not serializable)
#   - cleanup (dangling symlinks, stale patterns)
set -uo pipefail
cd "$(dirname "$0")/../.."

SB="skills/skillbert/scripts/skillbert.py"
FIX="$(mktemp -d)/home"
export FIX

PASS=0; FAIL=0
ok()   { PASS=$((PASS + 1)); }
bad()  { FAIL=$((FAIL + 1)); echo "  FAIL: $1" >&2; }
assert() { if eval "$2" >/dev/null 2>&1; then ok; else bad "$1"; fi; }
assert_grep() { if eval "$3" 2>/dev/null | grep -q "$2"; then ok; else bad "$1"; fi; }

# ── fixture: a fake HOME with skills in all three source kinds ─────────
setup_fixture() {
    mkdir -p "$FIX/.pi/agent/skills" "$FIX/.agents/skills" \
             "$FIX/.pi/agent/git/github.com/devskale/skale-skills/skills"
    # user:.pi skills
    for s in alpha beta; do
        mkdir -p "$FIX/.pi/agent/skills/$s"
        printf -- '---\nname: %s\ndescription: "Alpha-tier skill %s."\n---\nBody.\n' "$s" "$s" > "$FIX/.pi/agent/skills/$s/SKILL.md"
    done
    # user:.agents skills + a group (subdir without its own SKILL.md)
    mkdir -p "$FIX/.agents/skills/gamma"
    printf -- '---\nname: gamma\ndescription: "Agents-tier skill gamma."\n---\nBody.\n' > "$FIX/.agents/skills/gamma/SKILL.md"
    for m in one two; do
        mkdir -p "$FIX/.agents/skills/agroup/$m"
        printf -- '---\nname: %s\ndescription: "Group member %s."\n---\nBody.\n' "$m" "$m" > "$FIX/.agents/skills/agroup/$m/SKILL.md"
    done
    # package skills (include-set filter: only pkg-a)
    for s in pkg-a pkg-b; do
        mkdir -p "$FIX/.pi/agent/git/github.com/devskale/skale-skills/skills/$s"
        printf -- '---\nname: %s\ndescription: "Package skill %s."\n---\nBody.\n' "$s" "$s" > "$FIX/.pi/agent/git/github.com/devskale/skale-skills/skills/$s/SKILL.md"
    done
    # global settings: package with include-set filter + one exclusion
    cat > "$FIX/.pi/agent/settings.json" <<EOF
{
  "skills": ["!skills/beta/**", "!skills/gamma/**", "+skills/gamma/SKILL.md"],
  "packages": [
    { "source": "git:github.com/devskale/skale-skills", "skills": ["pkg-a"] }
  ]
}
EOF
    mkdir -p "$FIX/.claude/skills"
}

# run skillbert against the fixture HOME
sb() { HOME="$FIX" uv run "$SB" "$@" 2>&1; }

echo "skillbert tests"
echo "---------------"

setup_fixture

# ── 1. list: all three source kinds appear ─────────────────────────────
assert_grep "list shows user:.pi skill" "alpha" "sb list"
assert_grep "list shows user:.agents skill" "gamma" "sb list"
assert_grep "list shows package skill" "pkg-a" "sb list"
assert_grep "list shows group member as group/name" "agroup/one" "sb list"

# ── 2. pattern forms: ! tree-glob disables; + SKILL.md form enables ────
assert_grep "tree-glob exclusion shows beta off" "| beta .*off" "sb list"
assert_grep "SKILL.md-form inclusion shows gamma on" "gamma .*ON" "sb list"
assert_grep "package include-set: pkg-a on" "pkg-a .*ON" "sb list"
assert_grep "package include-set: pkg-b off" "pkg-b .*off" "sb list"

# ── 3. settings_path: user:.agents uses the SAME settings as user:.pi ──
# (regression: heuristic resolved ~/.agents/settings.json — gamma must be
#  affected by the !skills/beta/** entry check path, i.e. status resolvable)
assert_grep "user:.agents status resolves (gamma listed with a reason)" "gamma" "sb why gamma"

# ── 4. groups: discovery + enable/disable round-trip ───────────────────
assert_grep "groups lists physical group" "agroup" "sb groups"
sb group enable agroup >/dev/null
assert_grep "group enable turns members on" "agroup/one .*ON" "sb list"
sb group disable agroup >/dev/null
assert_grep "group disable turns members off" "agroup/one .*off" "sb list"

# ── 5. enable/disable: unknown skills rejected ─────────────────────────
assert "enable unknown skill fails" "! sb enable no-such-skill"
assert "disable works for any skill (no protection)" "sb disable alpha >/dev/null"
assert_grep "enable finds package skills too" "enabled pkg-a" "sb enable pkg-a"

# ── 6. JSON output serializable (PosixPath regression) ──────────────────
assert "list --json emits valid JSON" "sb list --json | python3 -m json.tool >/dev/null"

# ── 7. park/unpark: real dir and symlink target ────────────────────────
sb park gamma >/dev/null
assert "parked skill vanishes from list" "! sb list | grep -q '| gamma'"
assert_grep "parking shows parked skill" "gamma" "sb parking"
sb unpark gamma >/dev/null
assert_grep "unparked skill returns" "gamma" "sb list"

# symlink case: link in .pi/agent/skills → real dir in .agents/skills
mkdir -p "$FIX/.pi/agent/skills"
ln -s "$FIX/.agents/skills/gamma" "$FIX/.pi/agent/skills/gamma-link"
mkdir -p "$FIX/.agents/skills/gamma-link-real"
# park resolves the symlink and moves the REAL dir
mkdir -p "$FIX/.agents/skills/linked"
printf -- '---\nname: linked\ndescription: "Linked skill."\n---\nBody.\n' > "$FIX/.agents/skills/linked/SKILL.md"
ln -s "$FIX/.agents/skills/linked" "$FIX/.pi/agent/skills/linked"
sb park linked >/dev/null
assert "park moved the real dir, not the link" "[ -f '$FIX/.skillbert/parking/linked/SKILL.md' ]"
assert "park removed the symlink too" "[ ! -e '$FIX/.pi/agent/skills/linked' ]"

# ── 8. cleanup: dangling symlinks + stale patterns ──────────────────────
ln -s /nonexistent/target "$FIX/.pi/agent/skills/dead-link"
assert_grep "cleanup finds dangling symlink" "dangling-symlink" "sb cleanup"
sb cleanup --apply >/dev/null
assert "cleanup removed dangling symlink" "[ ! -e '$FIX/.pi/agent/skills/dead-link' ]"
assert_grep "cleanup clean after apply" "nothing to clean" "sb cleanup"

# ── 9. doctor: green on a consistent fixture ───────────────────────────
assert_grep "doctor ok on fixture" "ok" "sb doctor"

# ── 10. timed groups: counter file + expiry ─────────────────────────────
assert "state lives under ~/.skillbert" "[ -f '$FIX/.skillbert/state.json' ]"

# ── 11. share: claude symlinks (flat skills + group members) ───────────
sb share gamma >/dev/null
assert "share creates claude symlink" "[ -L '$FIX/.claude/skills/gamma' ]"
assert "share points at the real dir" "[ -f '$FIX/.claude/skills/gamma/SKILL.md' ]"
assert_grep "shares lists the share" "gamma" "sb shares"
sb share gamma >/dev/null
assert_grep "re-share is idempotent" "already shared" "sb share gamma"
sb unshare gamma >/dev/null
assert "unshare removes the symlink" "[ ! -e '$FIX/.claude/skills/gamma' ]"
assert "unshare keeps the real dir" "[ -f '$FIX/.agents/skills/gamma/SKILL.md' ]"
# group: every member gets its own link (claude personal skills are flat)
sb share agroup >/dev/null
assert "group share links each member" "[ -f '$FIX/.claude/skills/one/SKILL.md' ] && [ -f '$FIX/.claude/skills/two/SKILL.md' ]"
sb unshare agroup >/dev/null
assert "group unshare removes member links" "[ ! -e '$FIX/.claude/skills/one' ] && [ ! -e '$FIX/.claude/skills/two' ]"
# foreign link: never touched
mkdir -p "$FIX/.claude/skills/foreign"
sb unshare agroup >/dev/null
assert "foreign entries untouched" "[ -e '$FIX/.claude/skills/foreign' ]"
assert "unshare unknown skill fails" "! sb unshare no-such-skill"

# ── 12. cleanup: dangling claude shares ────────────────────────────────
ln -s /nonexistent/target "$FIX/.claude/skills/dead-share"
assert_grep "cleanup finds dangling agent share" "dangling-share" "sb cleanup"
sb cleanup --apply >/dev/null
assert "cleanup removed dangling agent share" "[ ! -e '$FIX/.claude/skills/dead-share' ]"

# ── 13. install: third-party skill via the npx-skills route (stubbed, offline) ──
# install is the adoption step: real `npx skills add` (stubbed here) into
# ~/.agents/skills + upstream registered, so list/sources/update all know it.
UPSTREAM="$(dirname "$FIX")/upstream"
BIN="$(dirname "$FIX")/bin"
mkdir -p "$UPSTREAM/skills/zeta" "$UPSTREAM/skills/eta" "$BIN"
printf -- '---\nname: zeta\ndescription: "Third-party skill zeta."\n---\nBody.\n' > "$UPSTREAM/skills/zeta/SKILL.md"
printf -- '---\nname: eta\ndescription: "Third-party skill eta."\n---\nBody.\n' > "$UPSTREAM/skills/eta/SKILL.md"
# stub for: npx -y skills@latest add <source> [-l | -g -y [-s <skill>] [-a <agents>]]
cat > "$BIN/npx" <<'STUB'
#!/usr/bin/env bash
[ "$1" = "-y" ] && [ "$2" = "skills@latest" ] && [ "$3" = "add" ] || { echo "stub npx: unexpected args: $*" >&2; exit 2; }
src="$4"
[ "$src" = "acme/broken" ] && { echo "stub npx: simulated network failure" >&2; exit 3; }
echo "skills in $src:"; ls "$UPSTREAM/skills"
if [ "$5" = "-l" ]; then exit 0; fi
[ "$5" = "-g" ] && [ "$6" = "-y" ] || { echo "stub npx: expected -g -y, got: $5 $6" >&2; exit 2; }
only=""; [ "$7" = "-s" ] && only="$8"
for d in "$UPSTREAM"/skills/*; do
  n="$(basename "$d")"
  [ -n "$only" ] && [ "$n" != "$only" ] && continue
  [ -f "$HOME/.agents/skills/$n/SKILL.md" ] && { echo "• $n already installed"; continue; }
  mkdir -p "$HOME/.agents/skills/$n"; cp -r "$d/." "$HOME/.agents/skills/$n/"
  echo "✓ ~/.agents/skills/$n"
done
exit 0
STUB
chmod +x "$BIN/npx"
sbi() { PATH="$BIN:$PATH" UPSTREAM="$UPSTREAM" HOME="$FIX" uv run "$SB" "$@" 2>&1; }

assert_grep "usage lists install" "install <owner/repo>" "sb"
assert_grep "install --list shows the repository's skills" "zeta" "sbi install acme/upstream --list"
assert "install --list installs nothing" "[ ! -e '$FIX/.agents/skills/zeta' ]"
assert_grep "install --skill installs only that skill" "installed: zeta" "sbi install https://github.com/acme/upstream.git --skill zeta"
assert "installed skill dir exists" "[ -f '$FIX/.agents/skills/zeta/SKILL.md' ]"
assert "--skill left the other skill alone" "[ ! -e '$FIX/.agents/skills/eta' ]"
assert_grep "installed skill is listed and on" "| zeta .*ON" "sb list"
assert_grep "install registered the upstream" "zeta .*upstream .*acme/upstream" "sb sources"
assert_grep "re-install is idempotent" "already installed: zeta" "sbi install acme/upstream --skill zeta"
# assert_grep pipes the command into grep -q; under pipefail a non-zero exit of the
# command would fail the pipeline even on a match — capture first, then grep.
OUT_BROKEN="$(sbi install acme/broken)"
assert_grep "npx failure is loud" "exit 3" "echo \"\$OUT_BROKEN\""
assert "failed install exits non-zero" "! sbi install acme/broken"
assert "failed install left nothing behind" "[ ! -e '$FIX/.agents/skills/eta' ]"
# npx missing: PATH stripped inside the process, message must name the cause
cat > "$FIX/nonpx.py" <<'PY'
import os
import sys
sys.path.insert(0, "skills/skillbert/scripts")
os.environ["PATH"] = "/nonexistent"
from skillbert_lib.sources import cmd_install
cmd_install("acme/upstream")
PY
OUT_NONPX="$( { HOME="$FIX" uv run --no-project python "$FIX/nonpx.py"; } 2>&1 )"
assert_grep "install without npx fails with a clear message" "npx not found" "echo \"\$OUT_NONPX\""
assert "install without npx exits non-zero" "! HOME='$FIX' uv run --no-project python '$FIX/nonpx.py'"

echo
echo "PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ]
