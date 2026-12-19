# Google Drive MCP — Setup Guide

## What

Google's official remote MCP server for Drive (`drivemcp.googleapis.com`). 18 tools:
`search_files`, `read_file_content`, `get_file_metadata`, `get_file_permissions`,
`create_file`, `upload_file_revision`, `copy_file`, `share_file`, `request_access`,
`add_comment_reply`, `resolve_comment_thread`, `trash_file`, `update_file`,
`list_recent_files`, `list_file_revisions`, `list_shared_drives`, `get_shared_drive_metadata`,
`download_file_content`.

pi loads it from `~/.pi/agent/mcp.json` (Tier 1) as server `drive` → tools appear as `drive_*`
in every project. Account here: **jwamind@gmail.com**.

**GA since late 2026** — the Workspace Developer Preview is no longer required for Drive
(only Classroom and Universal Search are still gated). Don't chase a whitelist.

## Status quo (this machine)

| Piece | Where | State 2026-12-19 |
|---|---|---|
| Server config | `~/.pi/agent/mcp.json` → `mcpServers.drive` | ✔ global, every cwd |
| OAuth token | macOS Keychain, service `pi-mcp-adapter.oauth`, account `sha256-7062520c…` (= `sha256("drive")`) | ✔ refresh token, auto-refresh |
| Client secret | `credgoo GOOGLE_DRIVE_MCP_CLIENT_SECRET` (fp `GOCSPX-s…TTpn`) **and** in the mcp.json | ✔ |
| OAuth client | GCP project `mcp-oauth-513216`, `657221167228-c57vefirvppcm6jln7ccd78b4q4o02b7`, redirect `http://127.0.0.1:8765/callback` | ✔ |
| Enabled APIs | `drivemcp.googleapis.com` + `drive.googleapis.com` in that project | ✔ (verified via 200 on tools/call) |

Verify: `cd ~/code && pi -p "call drive_list_recent_files with pageSize 2"` → returns files owned by jwamind@gmail.com.

## Config block (the part that matters)

```json
"drive": {
  "url": "https://drivemcp.googleapis.com/mcp/v1",
  "oauth": {
    "clientId": "657221167228-c57vefirvppcm6jln7ccd78b4q4o02b7.apps.googleusercontent.com",
    "clientSecret": "<credgoo GOOGLE_DRIVE_MCP_CLIENT_SECRET>",
    "scope": "https://www.googleapis.com/auth/drive https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/drive.file",
    "callbackPort": 8765
  }
}
```

pi-mcp-adapter v7 **schema — nothing else is accepted**:

| Key | Accepted | Ignored silently | Consequence of the ignored one |
|---|---|---|---|
| `oauth.callbackPort` (number) or `oauth.callbackUrl` | ✔ | — | — |
| `oauth.redirectUri` | — | ✘ | adapter listens on **19876** → Google: `redirect_uri_mismatch` |
| `oauth.authorizationParams` (`access_type`, `prompt`) | — | ✘ | lost; adapter adds `access_type=offline` itself |
| `oauth.scope` (one string, space-separated) | ✔ | — | — |
| `clientId`, `clientSecret`, `clientName` | ✔ | — | — |

File must be `0600` (it holds the secret in plaintext — same tier as `~/.pi/agent/auth.json`).

## Re-auth (token revoked, new account, new machine)

pi's built-in `/mcp-auth drive` fails on two counts, so do it by hand:

1. **Listener must own port 8765** (the only redirect Google knows) and must **stay alive** until the
   browser returns. `pi -p` exits immediately → listener dead. `pi` interactive + `MCP_OAUTH_CALLBACK_PORT=8765`
   works; a throw-away Python listener is faster.
2. **Exchange the code immediately.** Codes are single-use, short-lived. A second attempt answers
   `invalid_grant` / `Invalid code verifier`.
3. **Write the keychain entry with the secret.** Without `clientInfo.clientSecret` the next refresh
   dies with `invalid_client` — that was the original breakage on 2026-10-30.

Minimal flow:

```bash
# 0. stale listener? → pkill -f gauth_catch ; lsof -iTCP:8765
# 1. PKCE
python3 -c "import secrets,hashlib,base64;v=secrets.token_urlsafe(64);open('/tmp/v','w').write(v);print(base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b'=').decode())" > /tmp/c
# 2. open URL (login_hint picks the account)
open "https://accounts.google.com/o/oauth2/v2/auth?response_type=code&client_id=657221167228-c57vefirvppcm6jln7ccd78b4q4o02b7.apps.googleusercontent.com&redirect_uri=http%3A%2F%2F127.0.0.1%3A8765%2Fcallback&scope=https%3A%2F%2Fwww.googleapis.com%2Fauth%2Fdrive+https%3A%2F%2Fwww.googleapis.com%2Fauth%2Fdrive.readonly+https%3A%2F%2Fwww.googleapis.com%2Fauth%2Fdrive.file&access_type=offline&prompt=consent&code_challenge=$(cat /tmp/c)&code_challenge_method=S256&login_hint=jwamind%40gmail.com"
# 3. catch ?code= on 127.0.0.1:8765/callback  → POST oauth2.googleapis.com/token (code, client_id, client_secret, redirect_uri, grant_type=authorization_code, code_verifier=/tmp/v)
# 4. keychain write (helper has read|write|remove):
echo '{"operation":"write","service":"pi-mcp-adapter.oauth","account":"sha256-7062520c5a0ea9deac825278c9f4f0cbad48864b2c7d0c7f1ebccdb752afb058","payload":"<json below>"}' \
  | node ~/.pi/agent/npm/node_modules/pi-mcp-adapter/mcp-keyring-helper.cjs
```

`payload` = JSON string of:

```json
{"tokens":{"accessToken":"…","refreshToken":"…","expiresAt":<unix s>,"scope":"…","issuer":"https://accounts.google.com"},
 "clientInfo":{"clientId":"657221167228-…","clientSecret":"…","issuer":"https://accounts.google.com","configPreRegistered":true,"redirectUris":["http://127.0.0.1:8765/callback"]},
 "serverUrl":"https://drivemcp.googleapis.com/mcp/v1"}
```

pi picks it up on next start. `/mcp-auth drive` in an interactive session re-runs the flow and
invalidates a dead entry on its own (`[mcp-sdk] OAuth "invalid_grant" — invalidating…`).

## Troubleshooting — `tools/call` fails

Run the call and read the **HTTP status**, never the body: Google serves the full tools catalog
with 200 (no token), 401 (bad token) and 403 (not enabled) alike. `tools/list` succeeding proves nothing.

| Status / message | Cause | Fix |
|---|---|---|
| 401 `Request had invalid authentication credentials` | no/expired bearer, or token minted for a **different** OAuth client (e.g. gog's `667256544145…`) | re-auth with this client |
| 403 `The caller does not have permission` | `drivemcp.googleapis.com` or `drive.googleapis.com` off in `mcp-oauth-513216`; client lacks *„Use this client for an AI-powered agent“*; scopes too narrow | Console → APIs enable; Auth Platform → Clients → flag; re-auth |
| `invalid_client` on refresh | secret wrong / missing in keychain | `credgoo GOOGLE_DRIVE_MCP_CLIENT_SECRET`, rewrite entry |
| `invalid_grant` on refresh | refresh token revoked (>7 months) or app access removed at myaccount.google.com/connections | re-auth |
| hangs, `HTTP 000` | cross-client token (server waits, never answers) | use the token of client `657221167228` only |

## Limits

- **One token per server name.** Second Google account = second entry (`"drive-hv"`), own keychain
  slot (`sha256("drive-hv")`), same client. Or use `gog -a <account>` for multi-account routing.
- `drive.file` scope only sees files this app created; `drive` sees everything — that's why both are requested.
- Server-side form-elicitation prompts (send/share/trash) need a host that supports MCP forms; `/mcp/v1self` is the fallback endpoint without them.

## Related

- `gog` (openclaw/gogcli, brew): local CLI, account hans@vervewatermobility.com, multi-account via `-a`. Prefer it for Gmail/Calendar/Sheets bulk and scripts.
- Google docs: <https://developers.google.com/workspace/guides/configure-mcp-servers>
- History of the 2026-10-30 breakage: `~/code/brewings/gitignored/gdrive-mcp/FINDINGS.md`
