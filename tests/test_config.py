import pytest

from sellasist_mcp.config import ConfigError, Settings, normalize_base_url


@pytest.mark.parametrize(
    "raw",
    [
        "mojsklep",
        "mojsklep.sellasist.pl",
        "https://mojsklep.sellasist.pl",
        "https://mojsklep.sellasist.pl/",
        "https://mojsklep.sellasist.pl/api",
        "https://mojsklep.sellasist.pl/api/v1/",
        "  mojsklep  ",
    ],
)
def test_normalize_base_url(raw):
    assert normalize_base_url(raw) == "https://mojsklep.sellasist.pl/api/v1"


@pytest.mark.parametrize(
    "raw",
    ["http://mojsklep.sellasist.pl", "https://mojsklep.sellasist.pl/panel", "https://x.pl/?a=1"],
)
def test_normalize_base_url_rejects(raw):
    with pytest.raises(ConfigError):
        normalize_base_url(raw)


def test_from_env_defaults():
    s = Settings.from_env({"SELLASIST_API_KEY": "abc", "SELLASIST_URL": "demo"})
    assert s.base_url == "https://demo.sellasist.pl/api/v1"
    assert s.max_products_per_call == 100
    assert s.read_only is False


def test_from_env_options():
    s = Settings.from_env(
        {
            "SELLASIST_API_KEY": "abc",
            "SELLASIST_URL": "demo",
            "SELLASIST_MAX_PRODUCTS_PER_CALL": "250",
            "SELLASIST_READ_ONLY": "true",
            "SELLASIST_TIMEOUT": "5",
        }
    )
    assert (s.max_products_per_call, s.read_only, s.timeout) == (250, True, 5.0)


@pytest.mark.parametrize(
    "env",
    [
        {"SELLASIST_URL": "demo"},
        {"SELLASIST_API_KEY": "abc"},
        {"SELLASIST_API_KEY": "abc", "SELLASIST_URL": "demo", "SELLASIST_MAX_PRODUCTS_PER_CALL": "0"},
        {"SELLASIST_API_KEY": "abc", "SELLASIST_URL": "demo", "SELLASIST_MAX_PRODUCTS_PER_CALL": "1001"},
        {"SELLASIST_API_KEY": "abc", "SELLASIST_URL": "demo", "SELLASIST_MAX_PRODUCTS_PER_CALL": "x"},
    ],
)
def test_from_env_invalid(env):
    with pytest.raises(ConfigError):
        Settings.from_env(env)


def test_repr_hides_api_key():
    s = Settings.from_env({"SELLASIST_API_KEY": "super-secret", "SELLASIST_URL": "demo"})
    assert "super-secret" not in repr(s)


# --- Transport HTTP --------------------------------------------------------------------------

from sellasist_mcp.config import TransportSettings  # noqa: E402

TOKEN = "a" * 32


def test_transport_defaults_to_stdio():
    t = TransportSettings.from_env({})
    assert (t.transport, t.host, t.port, t.token) == ("stdio", "127.0.0.1", 8000, None)


def test_http_on_public_host_requires_token():
    with pytest.raises(ConfigError, match="SELLASIST_MCP_TOKEN"):
        TransportSettings.from_env({"SELLASIST_MCP_TRANSPORT": "http", "SELLASIST_MCP_HOST": "0.0.0.0"})


def test_http_on_localhost_without_token_is_allowed():
    t = TransportSettings.from_env({"SELLASIST_MCP_TRANSPORT": "http"})
    assert t.token is None


def test_http_with_token():
    t = TransportSettings.from_env(
        {"SELLASIST_MCP_TRANSPORT": "http", "SELLASIST_MCP_HOST": "0.0.0.0", "SELLASIST_MCP_TOKEN": TOKEN}
    )
    assert t.token == TOKEN
    assert TOKEN not in repr(t)


@pytest.mark.parametrize(
    "env",
    [
        {"SELLASIST_MCP_TRANSPORT": "sse"},
        {"SELLASIST_MCP_PORT": "abc"},
        {"SELLASIST_MCP_PORT": "70000"},
        {"SELLASIST_MCP_TRANSPORT": "http", "SELLASIST_MCP_TOKEN": "short"},
    ],
)
def test_transport_invalid(env):
    with pytest.raises(ConfigError):
        TransportSettings.from_env(env)
