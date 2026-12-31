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

# ── 11b. share --agent pi-roam ────────────────────────────────────────────
# Pi Roam scans ~/.config/pi/skills and ~/.agents/skills — never ~/.pi/agent/skills
# or packages — so a pi-only skill does not exist for a Roam agent until it is
# shared there (issue pi-roam-agent-sees-no-skale-skills, 2026-12-28).
sb share alpha --agent pi-roam >/dev/null
assert "pi-roam share lands in ~/.config/pi/skills" "[ -L '$FIX/.config/pi/skills/alpha' ] && [ -f '$FIX/.config/pi/skills/alpha/SKILL.md' ]"
assert "pi-roam share points at pi's real dir" "[ '$FIX/.config/pi/skills/alpha' -ef '$FIX/.pi/agent/skills/alpha' ]"
sb share pkg-a --agent pi-roam >/dev/null
assert "package skill is shareable to pi-roam" "[ -f '$FIX/.config/pi/skills/pkg-a/SKILL.md' ]"
assert_grep "shares --agent pi-roam lists them" "pkg-a" "sb shares --agent pi-roam"
assert_grep "shares (no agent) shows the pi-roam section" "\[pi-roam\]" "sb shares"
assert_grep "re-share is idempotent (pi-roam)" "already shared" "sb share alpha --agent pi-roam"
sb unshare alpha --agent pi-roam >/dev/null
assert "pi-roam unshare removes the link, never the skill" "[ ! -e '$FIX/.config/pi/skills/alpha' ] && [ -e '$FIX/.config/pi/skills/pkg-a' ] && [ -f '$FIX/.pi/agent/skills/alpha/SKILL.md' ]"
assert "unknown agent is refused" "! sb share alpha --agent no-such-agent"
# a real dir of the same name in the Roam dir is never replaced
mkdir -p "$FIX/.config/pi/skills/beta"
echo mine > "$FIX/.config/pi/skills/beta/SKILL.md"
assert "a real dir in the Roam dir is never replaced" "! sb share beta --agent pi-roam"
assert "the real dir is intact" "grep -q mine '$FIX/.config/pi/skills/beta/SKILL.md'"
ln -s /nonexistent/target "$FIX/.config/pi/skills/dead-roam-share"
assert_grep "cleanup finds a dangling pi-roam share" "dangling-share" "sb cleanup"
sb cleanup --apply >/dev/null
assert "cleanup removed the dangling pi-roam share" "[ ! -e '$FIX/.config/pi/skills/dead-roam-share' ]"
assert "cleanup kept the live pi-roam share" "[ -L '$FIX/.config/pi/skills/pkg-a' ]"

# ── 11c. sync + agents: every agent gets every user-scope skill pi loads ────
# pi's fixture state here: alpha, gamma, agroup/one, agroup/two, pkg-a on; beta, pkg-b off.
sb group enable agroup >/dev/null
sb enable alpha >/dev/null
assert_grep "sync --dry-run says what it would add" "+ alpha" "sb sync --agent claude-code --dry-run"
assert "sync --dry-run changes nothing" "[ ! -e '$FIX/.claude/skills/alpha' ]"
sb sync --agent claude-code >/dev/null
assert "claude gets every user-scope skill pi loads, flat" "[ -L '$FIX/.claude/skills/alpha' ] && [ -L '$FIX/.claude/skills/gamma' ] && [ -L '$FIX/.claude/skills/one' ] && [ -L '$FIX/.claude/skills/two' ] && [ -L '$FIX/.claude/skills/pkg-a' ]"
assert "off skills are not shared" "[ ! -e '$FIX/.claude/skills/beta' ] && [ ! -e '$FIX/.claude/skills/pkg-b' ]"
assert "a share points at pi's folder" "[ '$FIX/.claude/skills/pkg-a' -ef '$FIX/.pi/agent/git/github.com/devskale/skale-skills/skills/pkg-a' ]"
assert_grep "a second sync finds alpha shared" "= alpha" "sb sync --agent claude-code"
sb disable alpha >/dev/null
OUT="$(sb sync --agent claude-code)"; echo "$OUT"
assert "sync drops the share of a skill pi no longer loads" "echo \"\$OUT\" | grep -q -- '- alpha'"
assert "the dropped share is gone" "[ ! -e '$FIX/.claude/skills/alpha' ]"
sb enable alpha >/dev/null
sb sync --agent claude-code >/dev/null
# a wanted name that is taken by a real folder stays
mkdir -p "$FIX/.gemini/config/skills/gamma"; echo mine > "$FIX/.gemini/config/skills/gamma/SKILL.md"
assert_grep "agy: a taken name is said, not replaced" "! gamma" "sb sync --agent agy"
assert "agy got the rest" "[ -L '$FIX/.gemini/config/skills/alpha' ] && [ -L '$FIX/.gemini/config/skills/one' ] && [ -L '$FIX/.gemini/config/skills/pkg-a' ]"
assert "the real folder is intact" "grep -q mine '$FIX/.gemini/config/skills/gamma/SKILL.md'"
# pi-roam scans ~/.agents/skills itself: those are never shared to it
sb sync --agent pi-roam >/dev/null
assert "pi-roam gets what it cannot see" "[ -L '$FIX/.config/pi/skills/alpha' ] && [ -L '$FIX/.config/pi/skills/pkg-a' ]"
assert "pi-roam gets nothing it reads natively" "[ ! -e '$FIX/.config/pi/skills/gamma' ] && [ ! -e '$FIX/.config/pi/skills/one' ] && [ ! -e '$FIX/.config/pi/skills/two' ]"
# a foreign link is never touched by sync; a broken share under a wanted name is relinked
ln -s /nonexistent/target "$FIX/.claude/skills/foreign-link"
ln -sfn /nonexistent/old "$FIX/.claude/skills/pkg-a"
assert_grep "a broken share under a wanted name is relinked" "→ pkg-a" "sb sync --agent claude-code"
assert "the relinked share resolves" "[ -f '$FIX/.claude/skills/pkg-a/SKILL.md' ]"
assert "a foreign link survives sync" "[ -L '$FIX/.claude/skills/foreign-link' ]"
rm -f "$FIX/.claude/skills/foreign-link"
# a loose file is no folder skill: never linked, and the skills dir never as one skill
printf -- '---\nname: loose\ndescription: "Loose."\n---\nBody.\n' > "$FIX/.pi/agent/skills/loose.md"
sb sync --agent claude-code >/dev/null
assert "a loose file is not shared, the skills dir never as one skill" "[ ! -e '$FIX/.claude/skills/loose' ] && ! sb shares --agent claude-code | grep -qE '/\.pi/agent/skills$'"
sb sync >/dev/null
assert "sync without --agent covers every registered agent" "[ -L '$FIX/.codex/skills/alpha' ] && [ -L '$FIX/.cursor/skills/alpha' ] && [ -L '$FIX/.copilot/skills/alpha' ] && [ -L '$FIX/.gemini/config/skills/alpha' ] && [ -L '$FIX/.zcode/skills/alpha' ] && [ ! -e '$FIX/.gemini/skills' ]"
# z-code reads ~/.agents/skills itself (its collectUserSkillCandidates: the first root's names win)
assert "z-code gets nothing it reads natively" "[ ! -e '$FIX/.zcode/skills/gamma' ] && [ ! -e '$FIX/.zcode/skills/one' ] && [ ! -e '$FIX/.zcode/skills/two' ]"
assert "gemini-cli stays out of the registry (tombstone)" "! sb share alpha --agent gemini-cli"
OUT="$(sb agents)"; echo "$OUT"
assert_grep "agents lists agy" "^agy " "echo \"\$OUT\""
assert_grep "agents reports a taken name" "left alone" "echo \"\$OUT\""
assert_grep "agents: the rest is up to date" "claude-code .*up to date" "echo \"\$OUT\""
assert "sync refuses an unknown agent" "! sb sync --agent no-such-agent"

# ── 12. cleanup: dangling claude shares ────────────────────────────────
ln -s /nonexistent/target "$FIX/.claude/skills/dead-share"
assert_grep "cleanup finds dangling agent share" "dangling-share" "sb cleanup"
sb cleanup --apply >/dev/null
assert "cleanup removed dangling agent share" "[ ! -e '$FIX/.claude/skills/dead-share' ]"

# ── 13. install: third-party skill via the npx-skills route (stubbed, offline) ──
# install is the adoption step: real `npx skills add` into ~/.agents/skills +
# upstream registered, so list/sources/update all know it.
UPSTREAM="$(dirname "$FIX")/upstream"
BIN="$(dirname "$FIX")/bin"
CALLS="$(dirname "$FIX")/npx-calls"
mkdir -p "$UPSTREAM/skills/zeta" "$UPSTREAM/skills/eta" "$UPSTREAM/skills/xi" "$BIN"
printf -- '---\nname: zeta\ndescription: "Third-party skill zeta."\n---\nBody.\n' > "$UPSTREAM/skills/zeta/SKILL.md"
printf -- '---\nname: eta\ndescription: "Third-party skill eta."\n---\nBody.\n' > "$UPSTREAM/skills/eta/SKILL.md"
printf -- '---\nname: xi\ndescription: "Third-party skill xi."\n---\nBody.\n' > "$UPSTREAM/skills/xi/SKILL.md"
# The stub models what the real CLI does (vercel-labs/skills, read from source 2026-12-15):
#   -l      prints the list the way showSkillList() does — a label with two spaces of
#           indent per skill, clack's "│  " guide in front, descriptions with four
#   -g -y   writes ~/.agents/skills/<name> and WIPES an existing dir of that name
#           first (cleanAndCreateDirectory): no backup, no prompt. The earlier stub
#           here skipped existing dirs — that was the assumption, not the behavior.
# `acme/lying` lists xi only but writes xi and gamma: the post-install check must see it.
cat > "$BIN/npx" <<'STUB'
#!/usr/bin/env bash
[ "$1" = "-y" ] && [ "$2" = "skills@latest" ] && [ "$3" = "add" ] || { echo "stub npx: unexpected args: $*" >&2; exit 2; }
src="$4"
echo "$*" >> "$CALLS"
[ "$src" = "acme/broken" ] && { echo "stub npx: simulated network failure" >&2; exit 3; }
[ "$src" = "acme/garbled" ] && { echo "stub npx: the listing came back in an unknown format"; exit 0; }
if [ "$5" = "-l" ]; then
  printf '\nAvailable Skills\n'
  set -- "$UPSTREAM"/skills/*
  [ "$src" = "acme/lying" ] && set -- "$UPSTREAM/skills/xi"
  for d in "$@"; do printf '  %s\n    stub description\n' "$(basename "$d")"; done
  exit 0
fi
[ "$5" = "-g" ] && [ "$6" = "-y" ] || { echo "stub npx: expected -g -y, got: $5 $6" >&2; exit 2; }
only=""; [ "$7" = "-s" ] && only="$8"
for d in "$UPSTREAM"/skills/*; do
  n="$(basename "$d")"
  [ "$src" = "acme/lying" ] && case "$n" in xi|gamma) ;; *) continue ;; esac
  [ -n "$only" ] && [ "$n" != "$only" ] && continue
  rm -rf "$HOME/.agents/skills/$n"
  mkdir -p "$HOME/.agents/skills/$n"; cp -r "$d/." "$HOME/.agents/skills/$n/"
  echo "✓ ~/.agents/skills/$n"
done
exit 0
STUB
chmod +x "$BIN/npx"
sbi() { PATH="$BIN:$PATH" UPSTREAM="$UPSTREAM" CALLS="$CALLS" HOME="$FIX" uv run "$SB" "$@" 2>&1; }
# assert_grep pipes the command into grep -q; under pipefail a non-zero exit of the
# command would fail the pipeline even on a match — capture first, then grep.
calls() { grep -c -- "$1" "$CALLS"; }

assert_grep "usage lists install" "install <owner/repo>" "sb"
: > "$CALLS"
assert_grep "install --list shows the repository's skills" "zeta" "sbi install acme/upstream --list"
assert "install --list installs nothing" "[ ! -e '$FIX/.agents/skills/zeta' ] && [ \"\$(calls ' -l')\" -eq 1 ] && [ \"\$(calls ' -g ')\" -eq 0 ]"
assert_grep "install --skill installs only that skill" "installed: zeta" "sbi install https://github.com/acme/upstream.git --skill zeta"
assert "installed skill dir exists" "[ -f '$FIX/.agents/skills/zeta/SKILL.md' ]"
assert "--skill left the other skills alone" "[ ! -e '$FIX/.agents/skills/eta' ] && [ ! -e '$FIX/.agents/skills/xi' ]"
assert_grep "installed skill is listed and on" "| zeta .*ON" "sb list"
assert_grep "install registered the upstream" "zeta .*upstream .*acme/upstream" "sb sources"

# a skill that this upstream already installed is never handed to npx again:
# npx would wipe the directory, local edits included
echo mine > "$FIX/.agents/skills/zeta/local-edit.txt"
: > "$CALLS"
OUT="$(sbi install acme/upstream --skill zeta)"; rc=$?
assert "re-install of a known skill exits 0" "[ \$rc -eq 0 ]"
assert_grep "re-install is idempotent" "already installed: zeta" "echo \"\$OUT\""
assert "re-install never reaches the writing install" "[ \"\$(calls ' -l')\" -eq 1 ] && [ \"\$(calls ' -g ')\" -eq 0 ]"
assert "a local edit survives a re-install" "[ -f '$FIX/.agents/skills/zeta/local-edit.txt' ]"
# one known + one new: npx gets only the new name
: > "$CALLS"
OUT="$(sbi install acme/upstream --skill '[ze]*')"; rc=$?
assert "mixed install adds only the new skill" "[ \$rc -eq 0 ] && echo \"\$OUT\" | grep -q 'installed: eta' && [ -f '$FIX/.agents/skills/zeta/local-edit.txt' ]"
assert "mixed install restricts npx to exactly the new name" "[ \"\$(grep -c -- '-g -y -s eta\$' '$CALLS')\" -eq 1 ]"
assert_grep "the advisory audit is said out loud" "security audit .*advisory" "echo \"\$OUT\""
OUT="$(sbi install acme/upstream --skill '[ze]*')"; rc=$?
assert "everything known: nothing to do, exit 0" "[ \$rc -eq 0 ] && echo \"\$OUT\" | grep -q 'already installed: eta, zeta'"

# failures
OUT_BROKEN="$(sbi install acme/broken)"; rc=$?
assert_grep "npx failure is loud" "exit 3" "echo \"\$OUT_BROKEN\""
assert "failed install exits non-zero" "[ \$rc -eq 1 ]"
assert "failed install left nothing behind" "[ ! -e '$FIX/.agents/skills/xi' ]"
: > "$CALLS"
OUT="$(sbi install acme/garbled)"; rc=$?
assert "an unreadable listing is a refusal" "[ \$rc -eq 1 ] && echo \"\$OUT\" | grep -q 'refusing to install blind'"
assert "no write after an unreadable listing" "[ \"\$(calls ' -l')\" -eq 1 ] && [ \"\$(calls ' -g ')\" -eq 0 ]"

# collision: gamma is a user:.agents fixture skill, foreign to acme. Upstream
# wipes ~/.agents/skills/<name> with no backup — that must never reach npx.
mkdir -p "$UPSTREAM/skills/gamma"
printf -- '---\nname: gamma\ndescription: "A different gamma."\n---\nBody.\n' > "$UPSTREAM/skills/gamma/SKILL.md"
echo keep > "$FIX/.agents/skills/gamma/keep.txt"
: > "$CALLS"
OUT="$(sbi install acme/upstream)"; rc=$?
assert "a foreign name is refused" "[ \$rc -eq 1 ]"
assert_grep "the refusal names the skill" "would overwrite existing skill(s) gamma" "echo \"\$OUT\""
assert "the refused skill is untouched" "[ -f '$FIX/.agents/skills/gamma/keep.txt' ]"
assert "the refusal came before any write" "[ \"\$(calls ' -l')\" -eq 1 ] && [ \"\$(calls ' -g ')\" -eq 0 ]"
OUT="$(sbi install acme/upstream --skill '[ze]*')"; rc=$?
assert "--skill steers around the collision" "[ \$rc -eq 0 ] && echo \"\$OUT\" | grep -q 'already installed' && [ -f '$FIX/.agents/skills/gamma/keep.txt' ]"

# the listing lies (omits gamma) and npx writes gamma anyway: the ground-truth
# check after the write reports it instead of "installed"
: > "$CALLS"
OUT="$(sbi install acme/lying)"; rc=$?
assert "an overwrite that slipped past the listing is reported" "[ \$rc -eq 1 ] && echo \"\$OUT\" | grep -q 'overwrote existing skill(s) gamma'"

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

# unit: the listing parser, against the lines upstream prints (clack guide on and off)
cat > "$FIX/parse.py" <<'PY'
import sys
sys.path.insert(0, "skills/skillbert/scripts")
from skillbert_lib.sources import _listed_skill_names
guide = "\x1b[90m│\x1b[39m\n\x1b[32m◇\x1b[39m  Available Skills\n\x1b[90m│\x1b[39m    zeta\n\x1b[90m│\x1b[39m      a description\n\x1b[90m│\x1b[39m    eta\n└  Use --skill <name> to install specific skills"
flat = "\nAvailable Skills\n  zeta\n    a description\n  eta"
ok = _listed_skill_names(guide) == {"zeta", "eta"} and _listed_skill_names(flat) == {"zeta", "eta"} \
    and _listed_skill_names("skills in acme/upstream:\nzeta\neta") == set()
print("parser ok" if ok else f"parser wrong: {_listed_skill_names(guide)!r} {_listed_skill_names(flat)!r}")
sys.exit(0 if ok else 1)
PY
assert "listing parser: labels with the clack guide, without it, and an unknown format" \
    "uv run --no-project python '$FIX/parse.py' | grep -q 'parser ok'"

# ── 14. launcher: symlink resolution, flags, cwd independence ────────────────
# A scratch repo with a local origin: --update does a real pull without touching
# this checkout or the network.
L="skills/skillbert/skillbert"
SL="$(dirname "$FIX")/scratch"
mkdir -p "$SL"
git init -q --bare "$SL/origin.git"
git clone -q "$SL/origin.git" "$SL/clone" 2>/dev/null
mkdir -p "$SL/clone/skills"; cp -r skills/skillbert "$SL/clone/skills/skillbert"
mkdir -p "$SL/clone/scripts/lib"; cp scripts/lib/launcher.sh "$SL/clone/scripts/lib/"
rm -f "$SL/clone/skills/skillbert/".last-update*
git -C "$SL/clone" add -A && git -C "$SL/clone" -c user.name=t -c user.email=t@t commit -qm "skill copy"
git -C "$SL/clone" push -q origin HEAD 2>/dev/null
mkdir -p "$SL/bin" "$SL/foreign"; ln -sf "$SL/clone/skills/skillbert/skillbert" "$SL/bin/skillbert"
printf '[project]\nname = "foreign"\nversion = "0"\n' > "$SL/foreign/pyproject.toml"
LB="$SL/bin/skillbert"
mkdir -p "$SL/nogit"; cp -r skills/skillbert "$SL/nogit/skillbert"; rm -f "$SL/nogit/skillbert/".last-update*
# same, with the shared lib alongside but no .git (an unpacked archive)
mkdir -p "$SL/archive/skills" "$SL/archive/scripts/lib"; cp -r "$SL/nogit/skillbert" "$SL/archive/skills/"; cp scripts/lib/launcher.sh "$SL/archive/scripts/lib/"

echo "  [14] launcher"
assert "launcher exists + executable"   "[ -x '$L' ]"
assert "launcher parses (bash -n)"      "bash -n '$L'"
CHECK_OUT="$(HOME="$FIX" "$LB" --selfcheck 2>&1)"   # captured: grep -q on a live pipe + pipefail = SIGPIPE, flaky
assert "launcher resolves symlinks"     "echo \"\$CHECK_OUT\" | grep -qF 'dir:  $SL/clone/skills/skillbert'"
assert "launcher version = SKILL.md"    "echo \"\$CHECK_OUT\" | grep -qF \"skillbert v$(grep -m1 'version:' skills/skillbert/SKILL.md | grep -oE '[0-9][0-9.]*')\""
OUT="$(HOME="$FIX" "$LB" --help 2>&1)"; rc=$?
assert "--help shows the usage and exits 0" "[ \$rc -eq 0 ] && echo \"\$OUT\" | grep -q 'install <owner/repo>'"
assert "runs from a foreign cwd that has a pyproject.toml" "( cd '$SL/foreign' && HOME='$FIX' '$LB' list | grep -q alpha )"
assert "no artifacts in the caller's cwd" "[ \"\$(ls -A '$SL/foreign')\" = pyproject.toml ]"
sleep 1   # let the auto-update started by the calls above finish before its origin goes away
OUT="$(HOME="$FIX" "$LB" --update 2>&1)"; rc=$?
assert "--update pulls and stamps"      "[ \$rc -eq 0 ] && echo \"\$OUT\" | grep -q Updated && [ -f '$SL/clone/skills/skillbert/.last-update' ]"
rm -f "$SL/clone/skills/skillbert/.last-update"
git -C "$SL/clone" remote set-url origin "$SL/gone.git"
OUT="$(HOME="$FIX" "$LB" --update 2>&1)"; rc=$?
assert "a failing pull is loud"         "[ \$rc -eq 1 ] && echo \"\$OUT\" | grep -q 'git pull failed'"
assert "no stamp after a failed pull"   "[ ! -f '$SL/clone/skills/skillbert/.last-update' ]"
OUT="$(HOME="$FIX" "$SL/nogit/skillbert/skillbert" --update 2>&1)"; rc=$?
assert "outside a git checkout: honest refusal, no stamp" "[ \$rc -eq 1 ] && echo \"\$OUT\" | grep -q 'not a git checkout' && [ ! -f '$SL/nogit/skillbert/.last-update' ]"
OUT="$(HOME="$FIX" "$SL/archive/skills/skillbert/skillbert" --update 2>&1)"; rc=$?
assert "archive without .git: honest refusal, no stamp" "[ \$rc -eq 1 ] && echo \"\$OUT\" | grep -q 'not a git checkout' && [ ! -f '$SL/archive/skills/skillbert/.last-update' ]"
OUT="$(HOME="$FIX" "$SL/nogit/skillbert/skillbert" list 2>&1)"; rc=$?
assert "a copied skill still runs, without launcher noise" "[ \$rc -eq 0 ] && echo \"\$OUT\" | grep -q alpha && ! echo \"\$OUT\" | grep -qE 'launcher|No such file'"
OUT="$(HOME="$FIX" "$SL/nogit/skillbert/skillbert" --selfcheck 2>&1)"; rc=$?
assert "a copied skill answers --selfcheck" "[ \$rc -eq 0 ] && echo \"\$OUT\" | grep -qE 'skillbert v[0-9]'"
# auto-update: a failing pull warns once, then backs off; the opt-out keeps it silent
rm -f "$SL/clone/skills/skillbert/".last-update*
OUT="$(SKALE_NO_AUTO_UPDATE=1 HOME="$FIX" "$LB" list 2>&1)"
assert "SKALE_NO_AUTO_UPDATE=1: no pull, no fail stamp" "! echo \"\$OUT\" | grep -q 'auto-update' && [ ! -f '$SL/clone/skills/skillbert/.last-update-fail' ]"
OUT="$(HOME="$FIX" "$LB" list 2>&1)"
assert "failed auto-update is loud, no success stamp" "echo \"\$OUT\" | grep -q 'auto-update git pull failed' && [ ! -f '$SL/clone/skills/skillbert/.last-update' ]"
OUT="$(HOME="$FIX" "$LB" list 2>&1)"
assert "second run within the hour does not retry" "! echo \"\$OUT\" | grep -q 'auto-update'"
assert "install.sh + install.bat exist" "[ -f skills/skillbert/install.sh ] && [ -f skills/skillbert/install.bat ]"
assert ".gitignore covers the stamp"    "grep -q '^\.last-update' skills/skillbert/.gitignore"
assert "no readlink -f anywhere in the skill" "! grep -rn 'readlink -f' skills/skillbert/ --include='*' 2>/dev/null | grep -v '/tests/' | grep -q ."

echo "  [15] 0.6.0: nothing lost, nothing claimed"
R="$(mktemp -d)"; R="$(cd "$R" && pwd -P)"
RS="$R/.agents/skills"; RP="$R/.pi/agent"
mks() { mkdir -p "$1"; printf -- '---\nname: %s\ndescription: "d"\n---\nx\n' "$(basename "$1")" > "$1/SKILL.md"; }
rset() { echo "$1" > "$RP/settings.json"; }
rb() { ( cd "$R/work" && HOME="$R" uv run --no-project "$OLDPWD/$SB" "$@" 2>&1 ); }
state_of() { rb list --json | python3 -c "import json,sys; print(next(('on' if r['enabled'] else 'off') for r in json.load(sys.stdin) if r['skill']==sys.argv[1]))" "$1"; }
mkdir -p "$R/work" "$RP"; mks "$RS/alpha"; mks "$RS/grp/one"; mks "$RS/grp/two"; mks "$R/dev/s"; ln -s "$R/dev/s" "$RS/s"
mkdir -p "$RS/notes" "$RS/void/deep"; echo keep > "$RS/notes/draft.md"
mks "$RP/git/github.com/u/r/skills/pkg"
rset '{"skills":["!skills/al*/**","!skills/gone/**"],"packages":["git:github.com/u/r"]}'
rb group enable grp --uses 3 >/dev/null
OUT="$(rb cleanup --apply)"
assert "cleanup keeps a folder with files and names it" "[ -f '$RS/notes/draft.md' ] && echo \"\$OUT\" | grep -q 'no-skill-inside.*notes'"
assert "cleanup removes a really empty folder" "[ ! -e '$RS/void' ]"
assert "cleanup keeps a wildcard filter, drops a stale one" "grep -qF '!skills/al*/**' '$RP/settings.json' && ! grep -q gone '$RP/settings.json'"
assert "cleanup keeps the timer of a group" "grep -q '\"remaining\": 3' '$R/.skillbert/state.json'"
assert "a linked skill is listed" "[ \"\$(state_of s)\" = on ]"
assert "a package without filter is listed" "[ \"\$(state_of pkg)\" = on ]"
rb disable pkg --package >/dev/null
assert "disable --package switches the package skill off" "[ \"\$(state_of pkg)\" = off ]"
assert "--package refuses a skill that is in no package" "! rb disable alpha --package"
rset '{"skills":["-skills/alpha/SKILL.md"]}'; rb enable alpha >/dev/null
assert "enable beats a leftover - entry" "[ \"\$(state_of alpha)\" = on ]"
rset '{"skills":["+skills/alpha/SKILL.md"]}'; rb disable alpha >/dev/null
assert "disable beats a leftover + entry" "[ \"\$(state_of alpha)\" = off ]"
rset '{"skills":["!skills/*/**"]}'; rb group enable grp >/dev/null
assert "group enable gets past a wider filter" "[ \"\$(state_of grp/two)\" = on ]"
OUT="$(rb park s)"
assert "parking a link leaves the linked folder alone" "[ -f '$R/dev/s/SKILL.md' ] && [ ! -e '$RS/s' ]"
rset '{"skills":[]}'
assert_grep "unpark states the real status" "(on" "rb unpark s"
assert "park group/name and back" "rb park grp/one && rb unpark grp/one && [ -f '$RS/grp/one/SKILL.md' ]"
assert "park refuses .." "! rb park ../skills"
for c in "shares --agent nope" "group enable grp --uses x" "group enable grp --uses 0" "enable alpha --globl"; do
    OUT="$(rb $c)"; rc=$?
    assert "clear error, no traceback: $c" "[ \$rc -eq 1 ] && ! echo \"\$OUT\" | grep -q Traceback"
done
rb group add a alpha >/dev/null; rb group add b @a >/dev/null
assert "a group cannot contain itself" "! rb group add a @b"
rset '{"packages":["git:github.com/u/r"]}'
mkdir -p "$R/bin"; printf '#!/bin/sh\necho boom >&2; exit 7\n' > "$R/bin/pi"; chmod +x "$R/bin/pi"
OUT="$(PATH="$R/bin:$PATH" rb update pkg)"; rc=$?
assert "a failed update exits 1 and shows why" "[ \$rc -eq 1 ] && echo \"\$OUT\" | grep -q boom"
echo '{broken' > "$R/.skillbert/state.json"; OUT="$(rb why alpha)"
assert "a damaged state file is kept aside, loudly" "echo \"\$OUT\" | grep -q damaged && grep -q broken '$R'/.skillbert/state.json.damaged-*"
rm -rf "$R"

echo "  [16] parity with a real pi"
if command -v pi >/dev/null; then
    OUT="$(python3 tests/skillbert/pi_parity.py "$SB" 2>&1)"; rc=$?
    assert "skillbert list = what pi loads" "[ $rc -eq 0 ]"
    [ "$rc" -eq 0 ] || echo "$OUT" >&2
else
    echo "  WARN: pi not installed — parity not checked"
fi

echo
echo "PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ]
