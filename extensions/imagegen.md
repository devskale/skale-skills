# Image Generation Extension

Pi extension with two entry points, both backed by one shared core (`generateAndSave`):

- **`generate_image` tool** — the LLM calls it autonomously when you ask for an
  image. Returns an **image content block** (not just a path), so the model sees
  its own output and can **iterate** on it — regenerate with a refined prompt,
  adjust style, try variants.
- **`/imagegen` command** (alias `/img`) — direct, no-LLM generation:
  ```
  /imagegen a red cube on white --model pollinations@flux --size 512x512
  /img a fox logo, flat vector            # alias; default = last working model (auto)
  /imagegen                               # no args → usage/help panel
  /imagegen settings                      # interactive menu: default model/size/count
  ```
  Flags: `--model`/`-m`, `--size`/`-s`, `--n`/`-n`, `--seed`. Generates
  immediately, saves to `./generated/`, and renders the image **inline** in the
  chat via a registered message renderer (`pi.registerMessageRenderer`). Zero
  model tokens — the agent loop is bypassed.

  **No-args → help.** `/imagegen` with no arguments (or `help`/`-h`) renders a
  usage panel inline instead of failing. **Settings menu** (`/imagegen settings`)
  lets you pick a default model, size, and count from the **live discovered
  catalog** (no hardcoded names) — the choice is persisted in
  `~/.pi/agent/imagegen-state.json` and overrides the auto-healed default until
  cleared.

---

## Why an extension (not a skill)

Image generation is one of the few cases where the extension model wins:

- **Model reads the result** — the tool returns
  `{ type: "image", source: { type: "base64", mediaType: ..., data: ... } }`,
  so the image enters the conversation. The model can critique it ("lighting
  is too cold") and call the tool again. A skill only returns a path string;
  the pixels never reach the model.
- **No CLI reuse needed** — unlike `fetch-url` or the reference
  `generate-image` skill, this is purely an in-agent capability. No need for
  it to run from an arbitrary shell.

When iteration is *not* wanted and shell reuse *is*, the existing
`generate-image` Node skill (aiui) remains the right tool.

---

## Backends

Any image-capable model the **uniinfer proxy** catalog offers can be used —
the extension has no backend branching and no hardcoded provider list. It
reaches every backend through one uniform call:

```http
POST https://uniinfer.skale.dev/v1/images/generations
Authorization: Bearer <provider key>   (optional for keyless providers)
Content-Type: application/json

{ "model": "provider@modelid", "prompt": "...", "size": "WxH", "n": 1 }
```

### The `provider@modelid` convention

The proxy splits the `model` field on `@`:

- first segment → **provider** (selects backend + which credgoo key to fetch)
- remainder → **model id** (passed through verbatim to the backend)

```
pollinations@dreamshaper →  GET  gen.pollinations.ai/image/<prompt>?model=dreamshaper&...
tu@qwen-image-2-1-turbo →  POST aqueduct.ai.datalab.tuwien.ac.at/v1/images/generations
openai@gpt-image-1       →  POST <openai>/images/generations
```

This is the entire routing contract — the extension just forwards `model`
unchanged. The proxy enforces which providers actually support image
generation; the extension discovers the full catalog and lets the proxy decide.

### Model discovery & auto-probing (no hardcoded names)

Model names are **never hardcoded**. The extension discovers the live catalog
and probes it, with last-used models cached for fast startup:

```
GET https://uniinfer.skale.dev/v1/image/models/<provider>   (no auth, authoritative)
GET https://uniinfer.skale.dev/v1/models                     (no auth, fallback)
```

- **Primary source** — the per-provider `/image/models/<provider>` endpoint
  returns *only* that provider's image-capable models (`{ data: [{ id }] }`),
  reliably and completely (e.g. 44 pollinations image models incl. `zimage`/
  `flux` that the general catalog misses).
- **Fallback** — if that endpoint is unreachable, it filters the general
  OpenAI-compatible `/models` catalog to image-capable entries (`type: "image"`
  or an `image` output modality).
- **Cached 1h** — the discovered list is cached so startup doesn't re-fetch
  every call.

**Auto-probing on unavailable models.** When a requested model is gone
(renamed/removed — the proxy answers `400 Invalid model or alias`, Aqueduct
`400 Unknown public model …`), the extension treats it as a **probe signal**: it falls through to the provider's
other available models instead of failing. Combined with the 402 balance
fallback below, the requested model is tried first, then the live catalog is
probed cheapest-first. The winning model becomes the cached last-good default,
so the next call self-heals.

---

## Credentials

Key resolution rides the uniinfer gateway token, in order: per-provider env
(`<PROVIDER>_API_KEY`, scoped override) → `UNIINFER_API_KEY` (gateway env) →
`credgoo unii` (the single gateway service — same name as pi's auth.json
entry, one rotation point) → `~/.pi/agent/auth.json` (`unii.key`).

Keyless providers (e.g. `ollama`) work with **no Bearer at all**
— the extension only sends `Authorization` when a key resolves. Providers that
need a key and have none will surface the proxy's error, which names the
missing credential.

**Failure behaviour (1.1.0):** every outbound fetch is timeout-capped
(generation 180 s, catalog 15 s) — a hung proxy never hangs the tool. A
gateway-token rejection (401/403 revoked) skips catalog probing, fires the
emergency pollinations-free path, and — if that also fails — returns an error
with a rotation hint (`auth.json unii.key` + `credgoo --add unii <token>`).
The gateway key is memoized per session; a restart re-resolves.

**Failure behaviour (1.1.2):** the auth/credit diagnosis comes from the RELAY
error alone. The emergency attempt has its own failures — pollinations' free tier
rate-limits to 1 image / 45 s and answers 402 — and that 402 used to be read as
"out of credits", swallowing the rotation hint after a 401. The emergency failure
is now appended to the error text, nothing more.

---

## Tool design (proposed)

```ts
pi.registerTool({
  name: "generate_image",
  parameters: Type.Object({
    prompt: Type.String(),
    model:  Type.Optional(Type.String()),  // "provider@modelid"; omitted = auto
    size:   Type.Optional(Type.String()),  // "512x512" (default)
    n:      Type.Optional(Type.Number()),  // 1–4
    seed:   Type.Optional(Type.Number()),
  }),
  async execute(toolCallId, params, signal, onUpdate, ctx) { ... },
});
```

### Return shape (the whole point)

```ts
return {
  content: [
    { type: "text", text: `Saved ${n} image(s) to ${paths.join(", ")}` },
    { type: "image", source: { type: "base64", mediaType, data: b64 } },
    // (one image block per generated image)
  ],
  details: { provider, model, size, paths },
};
```

The image block lets the model **see** the result and iterate. The saved
path lets the user (and πui, via `uploads/`) reuse the file.

The generation **prompt is embedded into the file metadata** so it travels
with the image (no external DB): PNG `tEXt` chunks (`prompt` + `parameters`),
JPEG `COM` comment, or a sidecar `<file>.txt` for formats we can't edit
in-place (WebP/GIF/BMP). Read it back with:

```bash
exiftool -parameters <png>      # PNG tEXt
exiftool -Comment <jpg>         # JPEG COM
cat <file>.txt                 # sidecar (WebP/GIF/BMP)
```

### Defaults

| Param | Default | Reason |
|---|---|---|
| `model` | auto | `/imagegen settings` choice → provider's last working model, but only while the live catalog still lists it → first catalog entry → seed `IMAGEGEN_MODEL` (pollinations free tier ignores `model` and is a last-resort fallback) |
| `size` | `512x512` | compact, broadly supported (512–640px range keeps files small) |
| output dir | `~/.cache/generated/` (or `./uploads/` if present in cwd for πui web URLs; `./generated/` elsewhere) | XDG-standard home (`$XDG_CACHE_HOME/generated`) for generated images; override with `IMAGEGEN_OUTPUT_DIR` |

### Iteration model (v1)

**Prompt-only.** The model reads the image, rewrites the prompt, calls
`generate_image` again. Works with all current backends (text-to-image).

**Image-to-image** (edit/variation with a reference image — Pollinations
`kontext`, TU edit endpoints) is a later addition: an optional `input_image`
param (path or base64) routed to the edit endpoint. Out of scope for v1.

See [Image display & ASCII fallback](#image-display--ascii-fallback) below for
what happens when the model or terminal can't show the image.

### Self-healing default model (no hardcoded models/costs)

Nothing about models or prices is hardcoded. The extension discovers and learns
dynamically, persisting state to `~/.pi/agent/imagegen-state.json`:

- **Live model list** — fetched from the per-provider `/image/models/<provider>`
  endpoint (fallback: filtered `/models` catalog), cached 1h, so new/removed
  providers and models are picked up automatically.
- **Last-good model** — whichever model last generated successfully for a
  provider is remembered and used as the next default, so the default follows
  what actually works.
- **Learned costs** — per-model pollen cost is parsed from 402 responses
  (`"costs ~0.0020 pollen"`) and persisted. Fallback ordering is cheapest-first
  by learned cost, with unknown-cost models probed last.

On a **402 insufficient balance** or a **400 model-unavailable** (renamed/removed),
the extension falls back through the provider's other available models
automatically instead of failing hard — and the winning model becomes the new
remembered default, so the next call self-heals. The static `DEFAULT_MODEL`
(seed; override with `IMAGEGEN_MODEL`) is only the first choice before learned
state exists. Other failures (auth, network, timeout) of the requested model are
surfaced as-is, not masked.

**Stale last-good (1.1.2).** The remembered model is validated against the live
catalog on every call (`resolveDefaultModel`). Once the catalog no longer lists
it — `tu` retired `z-image-turbo` on 2026-12-18 and serves `qwen-image-2-1-turbo`
only — the catalog's first entry is used instead, without a doomed request. An
explicitly requested model is always tried first (the catalog can be incomplete)
and only probed away on a 400. "Model gone" is recognised in both word orders —
`model … unknown` and Aqueduct's `Unknown public model. Use a configured model
name, its Aqueduct alias, …`; the latter ended every call as a terminal error
before. Pinned config-driven by `tests/imagegen/fixtures/unavailable-cases.json`
and `fallback-cases.json` (mock relay + runner); `tests/imagegen/test.sh --offline`
is the smoke for it.

### pollinations-free (direct API fallback)

The uniinfer relay bills pollinations behind its own "pollen" meter. When the
relay account's balance is 0, **every** pollinations image model 402s
("Insufficient balance") — even though pollinations' own API is free and
keyless. To keep `pollinations@*` usable without relay credits, the extension
has a **pollinations-free** path: on a 402 for a pollinations model, it routes
around the relay to pollinations' own public endpoint
(`https://image.pollinations.ai/prompt/<prompt>?width=&height=&model=&seed=&nologo=true`)
and generates directly — no key, no pollen balance required.

- Trigger: provider is `pollinations` **and** the relay call failed (credit-exhausted
  402, or any other relay/upstream error such as a 502). The point is to route
  pollinations around the billed *and* flaky relay entirely.
- **Emergency cross-provider fallback:** when the primary provider is a relay
  provider (`tu`, `unii`, …) and **all** its candidates fail (relay down,
  credit-exhausted, 502), pollinations-free also fires as a last resort so
  generation still succeeds even with the relay completely unusable.
- Behavior: the direct call reuses the same model id, size, n, and seed; `n>1`
  loops with distinct seeds so variants differ. Images go through the same
  save/metadata/ASCII pipeline, so they're indistinguishable from relay output.
  (Note: the free tier ignores the `model` param and serves a single default
  model — acceptable as an emergency fallback, not for quality work.)
- Success is remembered as the provider's last-good default, so subsequent
  calls self-heal straight to the direct path.
- If the direct API also fails, its error is recorded and fallback continues
  (or surfaces) normally.

---

## Image display & ASCII fallback

There are **two independent capabilities**, both of which can be missing.
The extension degrades gracefully through each.

| Capability | Means | Controlled by |
|---|---|---|
| **Terminal display** | the *user* can see the image inline | terminal image protocol (Kitty/iTerm2) surviving the multiplexer |
| **Model vision** | the *LLM* can see the image to iterate | the provider accepting image input blocks |

### herdr: enable `experimental.kitty_graphics`

The dev stack is `ghostty → herdr → pi`. herdr has a full Kitty-graphics
**relay** (it re-encodes pane image placements for the outer terminal), but
it's gated behind an experimental flag that is **off by default**:

```toml
# ~/.config/herdr/config.toml
[experimental]
kitty_graphics = true
```

- **Flag on** → herdr relays the Kitty sequences pi emits → **images render
  inline**. (`TERM_PROGRAM=ghostty` leaks through herdr, so pi's
  `detectCapabilities()` already returns `images: "kitty"` and emits Kitty;
  herdr just has to forward it.)
- **Flag off (default)** → herdr drops those sequences → nothing renders, and
  you see only the chafa fallback below.

**tmux/screen** are different: there pi itself returns `images: null` (it
disables Kitty under tmux), so the chafa fallback always applies there.

### The fallback: ASCII/ANSI via chafa (tmux/screen only)

[`chafa`](https://hpjansson.org/chafa/) is installed (`/opt/homebrew/bin/chafa`)
and renders an image to **plain text** — survives any multiplexer because it's
just characters and ANSI color, not a graphics protocol. Proven on the test
image (a red cube on white):

```
   _ _y$w= '=a_yy____ _____yygg
_g==~~        "~=@@@@@@@@@@@@@
yg@@@l              1@@@@@@@@@@@@
   ...
```

The extension detects the mux itself (it must not trust pi's
`getCapabilities()`, which has no mux detection):

```ts
function canRenderInline(): boolean {
  // tmux/screen: pi disables Kitty here (images: null). herdr is NOT special-cased —
  // it renders Kitty when the user enables experimental.kitty_graphics (off by
  // default); when off, the model-signal branch in execute() still adds ASCII.
  if (process.env.TMUX || process.env.SCREEN) return false;
  return true;
}
```

ASCII is added to the tool-result **content** (in `execute()`) when **either**
of two independent conditions holds — pi renders image blocks separately from
this text, so the two don't collide:

- **display fallback** — `!canRenderInline()` (tmux/screen): the terminal can't
  show pixels, so the user gets ANSI art instead.
- **model signal** — the active model can't see images (`!isVisionCapable`):
  pi-ai strips the image block for a non-vision model, so ASCII is the only
  visual it gets to iterate on. This fires even when pixels *do* render
  (e.g. herdr with the flag on) — redundant for the user, essential for the model.

chafa is invoked **async** via `execFile` (no shell; args as an array), so a
slow render never blocks the event loop.

`chafa` flags:
- `--format symbols` is **mandatory** — without it chafa auto-detects the
  Kitty protocol (because `TERM_PROGRAM=ghostty` is set) and emits graphics
  escapes, which the mux then strips. Forcing `symbols` keeps output as text.
- `--symbols block-half` + `--colors 256` → compact ANSI color preview.
- `--symbols ascii -c none` → pure monochrome ASCII (max compatibility).

### ASCII as a model signal (double duty)

The **model signal** is the more important of the two reasons: a text-only
LLM (the `read` tool will have reported "Current model does not support
images") gets a coarse visual signal instead of nothing — returning only an
image block would give it nothing to iterate on, since pi-ai strips image
parts for non-vision models. This fires regardless of the terminal, including
under herdr with the flag on (where the user *also* sees the real pixels).

So the tool result adapts to what the model can consume:

```ts
return {
  content: [
    { type: "text", text: `Saved to ${path}` },
    { type: "image", source: { type: "base64", mediaType, data: b64 } },
    // ALSO include ASCII when inline pixels won't reach the model/user:
    { type: "text", text: "\n" + chafaAscii },
  ],
};
```

A vision-capable model uses the image block; a text-only model still gets the
ASCII as a coarse visual signal to critique and refine against. One rendering,
two audiences.

### Preview size

ASCII previews are downscaled — `--size 64x24` is enough to convey
composition/color without flooding the transcript. The full-resolution file is
always saved to disk regardless.

---

## Reference: proven curl

Both verified working against the proxy:

```bash
# One gateway token (credgoo unii — mirrors auth.json unii.key)
TOKEN="$(credgoo unii)"

# Pollinations — fast
curl -s -X POST https://uniinfer.skale.dev/v1/images/generations \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"model":"pollinations@lykon/dreamshaper-8-lcm","prompt":"a tiny red cube on white, centered","size":"512x512"}'

# TU — model names change (z-image-turbo was retired 2026-12-18): read the live catalog first
#   curl -s https://uniinfer.skale.dev/v1/image/models/tu
curl -s -X POST https://uniinfer.skale.dev/v1/images/generations \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"model":"tu@qwen-image-2-1-turbo","prompt":"a tiny red cube on white, centered","size":"512x512"}'
```

---

## Open questions

1. **Proxy URL** — default is `https://uniinfer.skale.dev/v1`; override with the
   `UNIINFER_PROXY_URL` env var to point at your own uniinfer instance.
2. **Preview format** — default to 256-color half-blocks (nicer) or pure ASCII
   (max compatibility, also safe as a model signal)? Proposal: half-blocks for
   display, ASCII for the model-signal text block.
3. **`/imagegen` command** — **done.** `/imagegen` (alias `/img`) is implemented
   as a direct, no-LLM command: parses flags, calls the shared `generateAndSave`
   core, and renders the result inline via `pi.registerMessageRenderer`.
4. **pi upstream** — pi's `detectCapabilities()` has no herdr awareness:
   under `ghostty→herdr` it returns `images: "kitty"` whether or not herdr's
   `experimental.kitty_graphics` is on. With the flag off that's a false
   positive (pi emits Kitty sequences herdr drops). Not actionable for this
   extension — the flag is the user's lever.
