# statusline

Built-in pi footer + **machine name always first on line 1**, **Z.ai quota** (with time-to-window), and progressive narrow-terminal compaction.

```
jMacAir ~/code/my-project (main) • session-name
↑102k ↓20k R2.0M W50.3k CH80.2% $0.042 28.5%/205k (auto)     zai 6% (4h09m) glm-5.1 • low
```

## What it shows

### Line 1 — `machineName` always first
- `machineName` (accent) — **never dropped, even on narrow terminals**.
- `~/cwd (git-branch) • sessionName`
- On narrow terminals, progressively drops `sessionName → branch`, then truncates cwd. Machine name stays.

### Line 2 left — token/context stats
- `↑in ↓out RcacheRead WcacheWrite CHhitRate% $cost (sub)`
- Context `%`/window, colored: **warning >70%**, **error >90%**
- `xp` marker when `PI_EXPERIMENTAL=1` (parity with built-in, pi ≥ 0.79.5)
- On narrow terminals, progressively skips: `(auto) → CH → R`

### Line 2 right — model + Z.ai/uniinfer quota
- `zai {pct}% ({time-to-window-reset})` — **leads the cluster so it survives truncation**, color-coded: **accent <50%**, **warning ≥50%**, **error ≥80%**.
- `uni {hour}:{day}% ({time-to-hour-reset})` — uniinfer usage, **pool-getrieben für den Provider des aktuellen Modells** (`tu@…` → TU-Pool, z. B. 2 TU-Keys = 100/3000/30000). Zwei Layer nebeneinander (Stunde:Tag, Config `UNII_DISPLAY_WINDOWS`, Minute bewusst raus — Burst-Guard, tickt nur); Countdown läuft auf die Stunde (nahe Grenze), Farbe nach dem bindenden Layer. Kein Provider-Suffix im Label — die Model-ID zeigt ihn eh. Provider ohne bekannte Limits → Fallback auf die aggregierten `windows` (Richtwert). Same color thresholds. Only polled on `unii` providers; `(unii)` prefix dropped while shown.
- `claude {session}:{week}% ({time-to-reset})` — Claude Pro/Max-Abonnement-Quota via undokumentiertem OAuth-Endpoint `api.anthropic.com/api/oauth/usage` (community-discovered, anthropics/claude-code#13585). Zwei Layer: 5-Stunden-Session (fehlt, solange kein Fenster offen ist) : 7-Tage-Woche. Countdown auf die Session-Reset-Zeit (bzw. Woche, wenn keine Session läuft). Same color thresholds. Only polled on `anthropic` providers; `(anthropic)` prefix dropped while shown.
- Example: `zai 6% (4h09m) uni 1% (59m) claude 12:34% (2h41m) glm-5.1 • low`

### Line 3 — extension statuses (via `ctx.ui.setStatus()`)

## Narrow-terminal behavior

Two independent compaction layers keep the important things visible as the terminal shrinks:

| Layer | Drop order (most expendable first) | Always kept |
|-------|------------------------------------|-------------|
| Line 1 | `sessionName → branch → cwd…` | **machineName** |
| Line 2 left | `(auto) → CH → R` | `↑ ↓ W $ ctx%` |
| Line 2 right | model truncates from the right | **zai %/time** (leads) |

## Z.ai quota refresh

- Fetched on `session_start`, every `model_select`, and after each `turn_end`.
- A periodic background poll every **3 min** keeps the time-to-window fresh while idle (timer is `.unref()`'d so it never keeps the process alive; cleared on `session_shutdown`).
- 30 s cooldown between fetches; 8 s request timeout; on error the previous cached value is kept.

> Only active when the current model's provider starts with `zai` (e.g. `glm-5.x`). Requires a `zai` API key in `auth.json` / credgoo.
>
> `claude` quota is active on `anthropic` providers with an OAuth login (Claude Pro/Max subscription, `pi login anthropic`) — no API key needed, the access token from auth.json is used.

## Install

Add to pi settings:

**Global** (`~/.pi/agent/settings.json`):
```json
{
  "extensions": ["~/.pi/agent/extensions/skale-skills/extensions/statusline.ts"]
}
```

**Project** (`.pi/settings.json`):
```json
{
  "extensions": [".pi/extensions/statusline.ts"]
}
```

**Quick test**:
```bash
pi -e ./extensions/statusline.ts
```

## Requirements

- pi ≥ 0.79
- macOS, Linux, or Windows (uses `scutil` on macOS, `hostname` on Windows, falls back to `os.hostname()` on Linux)

## Caveat

`(auto)` is appended after the context % only when auto-compaction is actually enabled. `ExtensionContext` does not expose `session.autoCompactionEnabled` (`ReadonlySessionManager` is a read-only `Pick` without settings access), so the extension reads the same source of truth pi's settings manager uses — the merged `compaction.enabled` flag from the **user + project settings files** (`~/.pi/agent/settings.json`, `<cwd>/.pi/settings.json`) — and caches it for 60 s. Absent key means enabled, which is pi's own default.
