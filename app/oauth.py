from __future__ import annotations

import hmac
import secrets
import time
from threading import RLock

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    RefreshToken,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl


class OAuthConfigurationError(RuntimeError):
    pass


class OAuthProvider:
    def __init__(
        self,
        *,
        resource_url: str,
        api_key: str = "",
        client_id: str = "chatgpt-mcp",
        client_secret: str = "",
        allowed_redirect_uri: str = (
            "https://chatgpt.com/connector/oauth/callback"
        ),
        access_token_lifetime_seconds: int = 3600,
        refresh_token_lifetime_seconds: int = 2592000,
    ) -> None:
        self.resource_url = resource_url.rstrip("/")
        self.api_key = api_key
        if not client_secret:
            raise OAuthConfigurationError(
                "OAuth client credentials are missing. Set MCP_API_KEY "
                "or OAUTH_CLIENT_SECRET."
            )
        self.access_token_lifetime_seconds = access_token_lifetime_seconds
        self.refresh_token_lifetime_seconds = refresh_token_lifetime_seconds
        self._lock = RLock()
        self._clients: dict[str, OAuthClientInformationFull] = {}
        self._authorization_codes: dict[str, AuthorizationCode] = {}
        self._access_tokens: dict[str, dict[str, object]] = {}
        self._refresh_tokens: dict[str, RefreshToken] = {}
        self._clients[client_id] = OAuthClientInformationFull(
            redirect_uris=[AnyUrl(allowed_redirect_uri)],
            token_endpoint_auth_method="client_secret_post",
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
            scope="mcp",
            client_name="ChatGPT",
            client_id=client_id,
            client_secret=client_secret,
        )

    async def get_client(
        self, client_id: str
    ) -> OAuthClientInformationFull | None:
        with self._lock:
            return self._clients.get(client_id)

    async def register_client(
        self, client_info: OAuthClientInformationFull
    ) -> None:
        raise NotImplementedError(
            "Dynamic client registration is disabled"
        )

    async def authorize(
        self,
        client: OAuthClientInformationFull,
        params: AuthorizationParams,
    ) -> str:
        if params.resource and params.resource != self.resource_url:
            raise AuthorizeError(
                error="invalid_request",
                error_description="resource is not this MCP server",
            )
        if client.client_id is None:
            raise ValueError("client_id is required")
        code = secrets.token_urlsafe(32)
        scopes = params.scopes or ["mcp"]
        authorization_code = AuthorizationCode(
            code=code,
            scopes=scopes,
            expires_at=time.time() + 300,
            client_id=client.client_id,
            code_challenge=params.code_challenge,
            redirect_uri=params.redirect_uri,
            redirect_uri_provided_explicitly=(
                params.redirect_uri_provided_explicitly
            ),
            resource=self.resource_url,
            subject="chatgpt",
        )
        with self._lock:
            self._authorization_codes[code] = authorization_code
        return construct_redirect_uri(
            str(params.redirect_uri),
            code=code,
            state=params.state,
        )

    async def load_authorization_code(
        self,
        client: OAuthClientInformationFull,
        authorization_code: str,
    ) -> AuthorizationCode | None:
        with self._lock:
            code = self._authorization_codes.get(authorization_code)
        if code is None or code.client_id != client.client_id:
            return None
        return code

    async def exchange_authorization_code(
        self,
        client: OAuthClientInformationFull,
        authorization_code: AuthorizationCode,
    ) -> OAuthToken:
        with self._lock:
            stored = self._authorization_codes.pop(
                authorization_code.code, None
            )
        if stored is None or stored.client_id != client.client_id:
            raise TokenError(
                error="invalid_grant",
                error_description="authorization code does not exist",
            )
        return self._issue_tokens(
            client_id=client.client_id,
            scopes=stored.scopes,
            subject=stored.subject,
        )

    async def load_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: str,
    ) -> RefreshToken | None:
        with self._lock:
            token = self._refresh_tokens.get(refresh_token)
        if token is None or token.client_id != client.client_id:
            return None
        return token

    async def exchange_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: RefreshToken,
        scopes: list[str],
    ) -> OAuthToken:
        with self._lock:
            stored = self._refresh_tokens.pop(refresh_token.token, None)
        if stored is None or stored.client_id != client.client_id:
            raise TokenError(
                error="invalid_grant",
                error_description="refresh token does not exist",
            )
        return self._issue_tokens(
            client_id=client.client_id,
            scopes=scopes,
            subject=stored.subject,
        )

    async def load_access_token(self, token: str) -> AccessToken | None:
        if self.api_key and hmac.compare_digest(token, self.api_key):
            return AccessToken(
                token=token,
                client_id="api-key",
                scopes=["mcp"],
                expires_at=None,
                resource=self.resource_url,
                subject="api-key",
            )

        with self._lock:
            stored = self._access_tokens.get(token)
        if stored is None:
            return None
        if stored["expires_at"] <= time.time():
            with self._lock:
                self._access_tokens.pop(token, None)
            return None
        return AccessToken.model_validate(stored)

    async def revoke_token(self, token) -> None:
        token_value = token.token
        with self._lock:
            self._access_tokens.pop(token_value, None)
            self._refresh_tokens.pop(token_value, None)

    def _issue_tokens(
        self,
        *,
        client_id: str | None,
        scopes: list[str],
        subject: str | None,
    ) -> OAuthToken:
        if client_id is None:
            raise ValueError("client_id is required")
        access_token = secrets.token_urlsafe(32)
        refresh_token = secrets.token_urlsafe(32)
        expires_at = int(time.time()) + self.access_token_lifetime_seconds
        refresh_expires_at = int(time.time()) + self.refresh_token_lifetime_seconds

        with self._lock:
            self._access_tokens[access_token] = {
                "token": access_token,
                "client_id": client_id,
                "scopes": scopes,
                "expires_at": expires_at,
                "resource": self.resource_url,
                "subject": subject,
                "claims": None,
            }
            self._refresh_tokens[refresh_token] = RefreshToken(
                token=refresh_token,
                client_id=client_id,
                scopes=scopes,
                expires_at=refresh_expires_at,
                resource=self.resource_url,
                subject=subject,
            )

        return OAuthToken(
            access_token=access_token,
            token_type="Bearer",
            expires_in=self.access_token_lifetime_seconds,
            scope=" ".join(scopes),
            refresh_token=refresh_token,
        )
