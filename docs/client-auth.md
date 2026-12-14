# Connecting AI clients to vacourts

Endpoint: `https://vacourts.nlma.io/mcp` (streamable HTTP). Sign-in is Google OAuth, limited to the Google accounts in `ALLOWED_GOOGLE_EMAILS` / `ALLOWED_GOOGLE_DOMAINS` (plus the org registry at status.nlma.io). Every client uses the same flow: discovery (`/.well-known/oauth-protected-resource/mcp` then `/.well-known/oauth-authorization-server`), Dynamic Client Registration (`/register`) or a Client ID Metadata Document, authorization code + PKCE S256, a consent page on this server, then Google sign-in.

## Why clients were limited

The OAuth proxy allows open DCR, so anyone can register a client with any callback URL. A redirect allowlist stops a phishing page from getting an allow-listed user to approve a client whose callback is an attacker's URL (the attacker holds the PKCE verifier, so the stolen code would be redeemable). It originally listed only Claude and loopback callbacks (vacode commit 934ca22, Sep 24 2026). Cursor was added to the production `.env` only (Nov 3 2026), and ChatGPT was never listed. The Google email/domain gate, PKCE and the consent page are unchanged.

## Callback URLs (built in)

| Client | Registration | Redirect URI(s) | Source |
|---|---|---|---|
| Claude (claude.ai web, Claude Desktop, mobile, Cowork) | CIMD (preferred) or DCR | `https://claude.ai/api/mcp/auth_callback` (also `https://claude.com/api/mcp/auth_callback`) | https://claude.com/docs/connectors/building/authentication |
| Claude Code | CIMD (loopback) | `http://localhost:<port>/callback`, `http://127.0.0.1:<port>/callback` (random port) | same page, "Callback URLs" |
| Cursor desktop | DCR (or static client id in mcp.json) | `http://localhost:8787/callback` | https://cursor.com/docs/mcp, "Static redirect URL" |
| Cursor web/cloud agents, **Grok Bot** MCP connectors | DCR | `https://www.cursor.com/agents/mcp/oauth/callback` | same Cursor page; also seen live in the server logs on Dec 14 2026 (User-Agent `Cursor/1.0.0` for /register, `undici` for /token) |
| ChatGPT connectors | CIMD (`https://chatgpt.com/oauth/client.json` or `/oauth/{callback_id}/client.json`) or DCR | `https://chatgpt.com/connector_platform_oauth_redirect` (stable; only when the server advertises RFC 9207 `iss`), otherwise `https://chatgpt.com/connector/oauth/{callback_id}` | https://developers.openai.com/plugins/build/auth, "Redirect URL". **Not yet verified live against ChatGPT.** |

FastMCP does not return the RFC 9207 `iss` parameter, so ChatGPT should use the per-connector `/connector/oauth/{callback_id}` form. Both forms are allowed. Codex shares ChatGPT's authorization contract (same doc) but its exact callback is unverified here; loopback is allowed.

## Connecting

- **Claude (claude.ai / Desktop):** Settings, Connectors, Add custom connector, URL `https://vacourts.nlma.io/mcp`, no client id/secret. Sign in with an allow-listed Google account.
- **Claude Code:** `claude mcp add --transport http vacourts https://vacourts.nlma.io/mcp`, then `/mcp`, Authenticate.
- **Cursor:** `mcp.json`: `{"mcpServers": {"vacourts": {"url": "https://vacourts.nlma.io/mcp"}}}`, then Connect/Authenticate.
- **Grok Bot:** add a custom MCP connector with URL `https://vacourts.nlma.io/mcp` and approve the sign-in (shows as `user-vacourts` once connected).
- **ChatGPT:** Settings, Connectors (Developer mode), add an MCP server with URL `https://vacourts.nlma.io/mcp`, authentication OAuth. Leave client id/secret blank.

## Adding another client

Add its exact callback to `MCP_EXTRA_REDIRECTS` (comma-separated patterns, appended to the built-in list), then restart the container. `MCP_ALLOWED_REDIRECTS` replaces the built-in list entirely; `MCP_ALLOWED_REDIRECTS=any` removes the restriction (not recommended: any registered https or custom-scheme callback can then receive codes). Patterns: `:*` any port, `*.example.com` subdomains, `/path/*` path prefix; userinfo, dot-segments and `javascript:`/`data:`/`file:` never match. The effective list is logged at startup.

## Deploy / rollback
Before this change vacourts had no redirect allowlist at all (FastMCP default: any non-script callback is accepted). This makes it match vacode: the built-in client list above, plus `MCP_EXTRA_REDIRECTS`, or `MCP_ALLOWED_REDIRECTS=any` to keep the old open behaviour.
1. `cd /opt/vacourts-mcp && git pull --ff-only` (the container bind-mounts the checkout; untracked files such as `authmod.py` and `.env` are unaffected).
2. `docker restart vacourts-mcp` (compose command and override unchanged; code is loaded at start). Existing registrations and tokens persist in `data/fastmcp`.
3. Check: `curl -s -o /dev/null -w '%{http_code}' https://vacourts.nlma.io/health` is 200, `curl -si https://vacourts.nlma.io/mcp` is 401 with `WWW-Authenticate`, then connect one client.
4. Rollback: `git checkout 04154ed && docker restart vacourts-mcp`.
Env names touched: `MCP_ALLOWED_REDIRECTS` (unset today), optional `MCP_EXTRA_REDIRECTS`.
