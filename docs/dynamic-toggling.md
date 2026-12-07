# Dynamic skill/extension/command toggling — cache-aware, with web lookup — idea

Status: **idea** — decided direction, deliberately not implemented. Nothing in this repo
depends on it. Listed in [ideas.md](ideas.md).

## Idea

**One sentence: `pi config`, but inside the running session — and the agent can drive it.**
Today `pi config` is an external TUI — you leave the mental context of the session to toggle a
skill, and nothing in-session tells you why something is off. The goal is the same list +
toggle + scope decisions as a slash command inside pi, the way Claude Code ships `/plugin` —
plus the agentic tier: the agent itself adds a skill mid-session when a task calls for one,
and turns skills off again when they stop earning their prompt line.

Pi's resources (skills, extensions, prompt templates = commands) are toggleable today, but
only through the static `settings.json` filter plus `/reload`. This idea captures the design
for making that **dynamic** — a catalog command with enable/disable, a cache-guard in front
of every switch, and a web-lookup tier for skills that don't exist locally yet. SOTA-checked
against Claude Code's `/plugin` + `/reload-plugins`, Anthropic's prompt-caching invalidation
table, the agentskills.io progressive-disclosure spec, and the Tool Search / code-mode
patterns (sources below).

## The agentic tier (agent-driven add/off)

The delta beyond a toggle panel: **the agent does it, not the user.** Three moves:

- **Add (ephemeral, project-scope):** agent fetches SKILL.md from a registry, writes it to
  `.pi/skills/<name>/` (gitignored playground), `/reload`, uses it for the task, deletes it
  after — or proposes adoption. No `pi install`, no settings change: project skills are
  auto-discovered after project trust, so `.pi/skills/` **is** the zero-ceremony add path.
- **Add (global, gated):** `pi install` + `skills[]` edit — agent-runnable via bash today,
  but must stay behind an explicit user vote (hard rule 2026-10-17: adoption only on user
  wish; a lookup command **never installs**).
- **Off:** agent writes a `-path` / `!pattern` entry (project settings for the session's
  repo, user settings only on request) + `/reload`. Global off = user confirmation, since
  it changes every future session.

Safety shape: the playground add is un-gated by design (project-trust already covers it,
  it's ephemeral, and scripts run only after the verdict read); global add/off carry an
  approval prompt. Hallmark risk is prompt injection via fetched SKILL.md — the verdict
  read (agent reads before anything executes) is the existing guard, same as the watchlist
  flow.

## The three layers (decision)

**L1 — Filter (persisted, source of truth).** The `skills[]` / `extensions[]` / `prompts[]`
resource arrays in `settings.json` keep their role: `!glob`, `+path`, `-path` —
deterministic, greppable, and the answer to *why is X off* is always one pattern match.
Nothing replaces this.

**L2 — Catalog (visibility + pending switch).** An extension builds a catalog over **all**
resolved skills — including currently filtered-out ones (load each resource path with
`loadSkills({ includeDefaults: false })`, like supi-skills' `skill-catalog.ts` does). A
`/skillctl list|on|off|why <name>` command writes L1 patterns and marks the change
**pending until `/reload`**. Deliberately *no* mid-session prompt mutation (see cache).

**L3 — Web lookup (discovery).** A `skill-lookup` command searches registries
(skills.sh index, GitHub) for skills that don't exist locally, caches index + metadata
(see cache), prints an SKILL.md verdict, and appends to `watchlist.jsonl`. It **never
installs** — adoption stays a user decision (hard rule 2026-10-17), the play path stays
`.pi/skills/` playgrounding per [development.md](development.md).

## The cache argument (the core)

1. **"On" is the cheap state.** An active skill costs one system-prompt line (name +
   description, ~50–80 tokens); the body loads on demand — that is the agentskills.io
   progressive-disclosure spec, now also adopted by Microsoft's Agent Framework. 20 skills
   ≈ 1.5k tokens inside the cached prefix, paid effectively once.
2. **Toggling is a cache event, not a context event.** Anthropic's invalidation table:
   changing the system prompt invalidates the system **and** message caches; changing tool
   definitions invalidates the **entire** cache. Claude Code's answer (verified Nov 2025 →
   Feb 2026 docs): `/plugin` enable/disable leaves changes **pending**, warns when a
   reload would invalidate the prompt cache, and only `/reload-plugins --force` applies
   — "which costs one uncached request". Our design copies exactly this guard.
3. **Consequence — batching rule:** switch in batches (session start, task change), never
   per message. One uncached re-prefill per batch, not per toggle.
4. **The append-only escape hatch exists** (Anthropic `inline-tools-2026-09-15` beta,
   Claude's `tool_addition` blocks; pi's equivalent is `setActiveTools()` appending tool +
   prompt deltas to the transcript): adding tools *mid-conversation via message blocks*
   keeps the cached prefix intact. In-place system-prompt edits do not. If a future pi
   extension API exposes skill advertisement as a message-block delta, mid-session skill
   activation becomes cache-safe; until then, reload-bridge is the correct mechanism.
5. **The better "off" switch for context pressure** is `disable-model-invocation: true`:
   the skill drops out of model routing but its `/skill:name` command stays — off without
   touching the prompt (no cache event at all). Filter toggles are for *inventory*
   decisions, frontmatter is for *routing* decisions.
6. **Stable ordering:** the skill advertisement block must render in stable order
   (alphabetical, deterministic), otherwise every re-scan changes the prefix even when
   nothing was toggled.

## Cache layout (lookup + filesystem)

| What | Key / invalidation | TTL |
|------|--------------------|-----|
| Registry index (skills.sh, GitHub search) | TTL only | 24h, `~/.cache/skill-lookup/` |
| Skill metadata (SKILL.md fetch) | frontmatter `version` + content hash | until version changes |
| Skill body (play) | fetched into `.pi/skills/` playground | session, gitignored |
| Discovery scan (local skills) | directory mtime | per startup (cheap, no DB) |
| Prompt prefix (provider) | system-prompt content | until a batched toggle |

No polling loops, no registry database — JSONL (watchlist) + files + TTLs, matching the
launcher `.last-update` 7-day pattern this repo already ships.

## SOTA findings (proofchecked 2026-11-25)

- **Claude Code plugins** — `/plugin` panel, Space to toggle, pending changes applied via
  `/reload-plugins`, cache-warning guard, `--force` for one uncached request; disabled
  plugins under a collapsed header. Project-scope beats user-scope for enablement (the
  inverse of our `!`-exclusion pi-priority in `link-agents.sh` — different mechanism, same
  scope-precedence idea).
- **Anthropic prompt caching** — invalidation hierarchy `tools → system → messages`;
  mid-conversation tool changes via beta message blocks preserve the prefix.
- **agentskills.io spec** — progressive disclosure (metadata → SKILL.md → bundled files)
  as the core pattern; three-tier model widely adopted (Microsoft Agent Framework,
  Vercel skills, find-skills @ 4.5M installs).
- **Tool Search Tool / MCP tool search** (Anthropic "advanced tool use", in Claude Code
  since Feb 2026) — search returns references, definitions expand on demand; code-mode
  file-tree variant cuts context by up to 98.7%. Validates L3's lazy tier and pi's
  `setActiveTools`.

## Why not implemented

Two build routes, deliberately not chosen yet:

- **Own extension** (the `/skillctl` sketch) — pi extensions can register commands, render
  panels, and write settings; fully in our control. This is what supi-skills
  (`@mrclrchtr/supi-skills`, inspected, then uninstalled on request 2026-11-25) did for
  skills — catalog + settings-controller + pending-disable, but pulling a 16 MB node tree
  with `@google/genai`: the reference, not the dependency.
- **Upstream feature request to pi** — `/config` as a built-in in-session command would
  serve skills, extensions, prompts, and models for every pi user, not just us. The honest
  first move if this ever itches: file it upstream (pi repo) instead of building a
  private shim. A private extension is the fallback, not the default.

## If we ever build it

First: file the upstream request — `/config` in-session for pi (list/toggle/why, pending
changes, cache warning, `/reload` bridge, and the ephemeral `.pi/skills/` add path the agent
can drive). If pi takes it, delete this doc's build sketch.
If not, `/skillctl` as one lean extension (catalog + `why` + settings writer + reload hint, no
runtime prompt mutation) + `skill-lookup` as a skill (search → verdict → `.pi/skills/`
playground or watchlist, never install). Tests: filter-pattern round-trip, pending-toggle
state, cache-guard warning on toggle-with-warm-cache, playground add/remove lifecycle.
Rule into [installation.md](installation.md) at build time: batch toggling,
`disable-model-invocation` before filter, stable advertisement order.
