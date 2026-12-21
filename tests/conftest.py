import pytest
import respx
from fastmcp import Client

from sellasist_mcp.config import Settings
from sellasist_mcp.server import create_server

BASE_URL = "https://demo.sellasist.pl/api/v1"
API_KEY = "test-secret-key"


@pytest.fixture
def anyio_backend():
    return "asyncio"


def make_settings(**overrides) -> Settings:
    values = {"api_key": API_KEY, "base_url": BASE_URL, "max_products_per_call": 3}
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def api():
    with respx.mock(base_url=BASE_URL, assert_all_called=False) as mock:
        yield mock


@pytest.fixture
async def mcp_client():
    async with Client(create_server(make_settings())) as client:
        yield client
