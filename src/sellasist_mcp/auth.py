"""Uwierzytelnianie transportu HTTP stałym tokenem Bearer."""

from __future__ import annotations

import hmac

from fastmcp.server.auth import AccessToken, TokenVerifier


class BearerTokenVerifier(TokenVerifier):
    """Akceptuje dokładnie jeden token (nagłówek `Authorization: Bearer <token>`).

    Porównanie odbywa się w stałym czasie, żeby nie dało się odgadywać tokena po czasie
    odpowiedzi.
    """

    def __init__(self, token: str):
        super().__init__()
        self._token = token.encode()

    async def verify_token(self, token: str) -> AccessToken | None:
        if not hmac.compare_digest(token.encode(), self._token):
            return None
        return AccessToken(token=token, client_id="sellasist-mcp-client", scopes=[])
