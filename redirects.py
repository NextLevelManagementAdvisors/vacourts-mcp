"""Redirect-URI policy for the OAuth proxy (which MCP clients may receive authorization codes).

The proxy does open Dynamic Client Registration (and Client ID Metadata Documents), so anyone can
register a client with any redirect URI. The redirect allowlist is what stops a phishing page from
getting an allow-listed user to approve a client whose callback is an attacker's URL. Security still
comes from: the Google email/domain gate + PKCE (S256) + the consent page. This list only decides
which *client callbacks* may receive codes.

Built-in list = the callbacks documented by each AI client vendor (sources in docs/client-auth.md).
Env (all optional):
  MCP_ALLOWED_REDIRECTS  comma-separated patterns that REPLACE the built-in list ("any" = no
                         restriction, not recommended). Blank/unset = built-in list.
  MCP_EXTRA_REDIRECTS    comma-separated patterns ADDED to whichever list is in effect.
Patterns use FastMCP matching: exact scheme+host, `:*` = any port, `*.example.com` = subdomains,
`/path/*` = path prefix. Userinfo, dot-segments and javascript:/data:/file: URIs never match.
"""
from __future__ import annotations

import os
from collections.abc import Mapping

KNOWN_CLIENT_REDIRECTS: dict[str, list[str]] = {
    # claude.ai web, Claude Desktop, mobile, Cowork: one fixed callback (claude.com is the new domain).
    "claude-hosted": [
        "https://claude.ai/api/mcp/auth_callback",
        "https://claude.com/api/mcp/auth_callback",
    ],
    # Claude Code, Cursor desktop (http://localhost:8787/callback), Codex CLI and other RFC 8252
    # native clients: loopback on any port.
    "loopback-native": [
        "http://localhost:*",
        "http://127.0.0.1:*",
    ],
    # Cursor web agents / cloud agents (what Grok Bot's MCP connectors use).
    "cursor-hosted": [
        "https://www.cursor.com/agents/mcp/oauth/callback",
        "https://cursor.com/agents/mcp/oauth/callback",
    ],
    # ChatGPT connectors: stable URI when the AS advertises RFC 9207 issuer identification, otherwise the
    # per-connector callback-ID URI. FastMCP does not emit `iss`, so the callback-ID form is what is used.
    "chatgpt": [
        "https://chatgpt.com/connector_platform_oauth_redirect",
        "https://chatgpt.com/connector/oauth/*",
    ],
}

ANY = {"*", "any"}


def _csv(value: str | None) -> list[str]:
    return [x.strip() for x in (value or "").split(",") if x.strip()]


def default_redirects() -> list[str]:
    return [u for urls in KNOWN_CLIENT_REDIRECTS.values() for u in urls]


def resolve_allowed_redirects(environ: Mapping[str, str] | None = None) -> list[str] | None:
    """Patterns for FastMCP's `allowed_client_redirect_uris`, or None for "no restriction"."""
    env = os.environ if environ is None else environ
    override = (env.get("MCP_ALLOWED_REDIRECTS") or "").strip()
    if override.lower() in ANY:
        return None
    patterns = _csv(override) or default_redirects()
    patterns += _csv(env.get("MCP_EXTRA_REDIRECTS"))
    return list(dict.fromkeys(patterns))
