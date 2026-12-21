import pytest

from sellasist_mcp.auth import BearerTokenVerifier

pytestmark = pytest.mark.anyio


async def test_accepts_only_exact_token():
    verifier = BearerTokenVerifier("x" * 32)
    assert await verifier.verify_token("x" * 32) is not None
    assert await verifier.verify_token("x" * 31) is None
    assert await verifier.verify_token("") is None
