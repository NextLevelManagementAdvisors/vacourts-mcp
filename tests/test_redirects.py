import base64
import hashlib

import pytest
from starlette.testclient import TestClient
from fastmcp import FastMCP

from redirects import default_redirects, resolve_allowed_redirects
from server import AllowlistGoogleProvider

CLIENTS = {
    "claude.ai": "https://claude.ai/api/mcp/auth_callback",
    "claude.com": "https://claude.com/api/mcp/auth_callback",
    "claude-code": "http://localhost:3118/callback",
    "claude-code-127": "http://127.0.0.1:41234/callback",
    "cursor-web / Grok Bot": "https://www.cursor.com/agents/mcp/oauth/callback",
    "cursor-web-apex": "https://cursor.com/agents/mcp/oauth/callback",
    "cursor-desktop": "http://localhost:8787/callback",
    "chatgpt-stable": "https://chatgpt.com/connector_platform_oauth_redirect",
    "chatgpt-callback-id": "https://chatgpt.com/connector/oauth/9f2c1d7e",
}
REJECTED = [
    "http://evil.example/callback",
    "https://evil.example/api/mcp/auth_callback",
    "https://claude.ai.evil.example/api/mcp/auth_callback",
    "https://chatgpt.com.evil.example/connector/oauth/x",
    "https://chatgpt.com/connector/oauth/../../steal",
    "http://localhost@evil.example/cb",
    "cursor://anysphere.cursor-retrieval/oauth/user-x/callback",
    "javascript:alert(1)",
]


def _provider(redirects):
    kw = {} if redirects is None else {"allowed_client_redirect_uris": redirects}
    return AllowlistGoogleProvider(
        client_id="x.apps.googleusercontent.com", client_secret="s", base_url="https://t.example",
        allowed_emails={"a@example.com"}, allowed_domains=set(), jwt_signing_key="k" * 40,
        required_scopes=["openid", "email", "profile"], **kw)


def _challenge():
    return base64.urlsafe_b64encode(hashlib.sha256(b"v" * 43).digest()).decode().rstrip("=")


def _register_and_authorize(client, uri):
    r = client.post("/register", json={
        "redirect_uris": [uri], "client_name": "t", "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"]})
    if r.status_code != 201:
        return r.status_code, None
    a = client.get("/authorize", params={
        "response_type": "code", "client_id": r.json()["client_id"], "redirect_uri": uri,
        "code_challenge": _challenge(), "code_challenge_method": "S256", "state": "s",
        "resource": "https://t.example/mcp"})
    return r.status_code, a


@pytest.fixture
def clean_env(monkeypatch):
    monkeypatch.delenv("MCP_ALLOWED_REDIRECTS", raising=False)
    monkeypatch.delenv("MCP_EXTRA_REDIRECTS", raising=False)


class TestResolve:
    def test_default_covers_every_known_client(self, clean_env):
        patterns = resolve_allowed_redirects({})
        assert set(default_redirects()) == set(patterns)
        for url in ("https://claude.ai/api/mcp/auth_callback", "https://www.cursor.com/agents/mcp/oauth/callback",
                    "https://chatgpt.com/connector_platform_oauth_redirect", "http://localhost:*"):
            assert url in patterns

    def test_override_replaces_defaults(self):
        assert resolve_allowed_redirects({"MCP_ALLOWED_REDIRECTS": "https://a.example/cb, https://b.example/cb"}) == [
            "https://a.example/cb", "https://b.example/cb"]

    def test_extra_appends_and_dedupes(self):
        got = resolve_allowed_redirects({"MCP_EXTRA_REDIRECTS": "https://new.example/cb,http://localhost:*"})
        assert got[-1] == "https://new.example/cb"
        assert got.count("http://localhost:*") == 1

    def test_blank_override_falls_back_to_defaults(self):
        assert resolve_allowed_redirects({"MCP_ALLOWED_REDIRECTS": "  "}) == default_redirects()

    @pytest.mark.parametrize("value", ["any", "ANY", "*"])
    def test_any_means_unrestricted(self, value):
        assert resolve_allowed_redirects({"MCP_ALLOWED_REDIRECTS": value}) is None


class TestProviderEnforcesAllowlist:
    def _client(self, redirects):
        mcp = FastMCP("t", auth=_provider(redirects))
        return TestClient(mcp.http_app(), base_url="https://t.example", follow_redirects=False)

    @pytest.mark.parametrize("name,uri", list(CLIENTS.items()))
    def test_known_clients_reach_consent(self, name, uri, clean_env):
        with self._client(resolve_allowed_redirects({})) as c:
            reg, az = _register_and_authorize(c, uri)
            assert reg == 201, name
            assert az.status_code == 302 and "/consent" in az.headers["location"], name

    @pytest.mark.parametrize("uri", REJECTED)
    def test_other_redirects_rejected_at_registration(self, uri, clean_env):
        with self._client(resolve_allowed_redirects({})) as c:
            reg, az = _register_and_authorize(c, uri)
            assert reg == 400
            assert az is None

    def test_extra_env_allows_a_new_client(self):
        redirects = resolve_allowed_redirects({"MCP_EXTRA_REDIRECTS": "https://new-ai.example/oauth/cb"})
        with self._client(redirects) as c:
            reg, az = _register_and_authorize(c, "https://new-ai.example/oauth/cb")
            assert reg == 201 and az.status_code == 302

    def test_any_accepts_https_but_still_blocks_script_schemes(self):
        with self._client(None) as c:
            assert _register_and_authorize(c, "https://anything.example/cb")[0] == 201
            assert _register_and_authorize(c, "javascript:alert(1)")[0] == 400

    def test_metadata_still_advertises_pkce_s256_and_cimd(self):
        with self._client(resolve_allowed_redirects({})) as c:
            m = c.get("/.well-known/oauth-authorization-server").json()
            assert m["code_challenge_methods_supported"] == ["S256"]
            assert m["client_id_metadata_document_supported"] is True
