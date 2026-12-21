"""Konfiguracja serwera czytana ze zmiennych środowiskowych."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit, urlunsplit

# Endpointy masowe Sellasist (PUT /products_bulk, PUT /products_stock, PUT /products_offers)
# przyjmują maksymalnie 1000 pozycji – wyżej nie ma sensu ustawiać limitu.
HARD_MAX_PRODUCTS_PER_CALL = 1000
DEFAULT_MAX_PRODUCTS_PER_CALL = 100
DEFAULT_TIMEOUT_SECONDS = 30.0
API_PATH = "/api/v1"


class ConfigError(ValueError):
    """Błędna lub niepełna konfiguracja."""


@dataclass(frozen=True)
class Settings:
    api_key: str = field(repr=False)
    base_url: str
    max_products_per_call: int = DEFAULT_MAX_PRODUCTS_PER_CALL
    read_only: bool = False
    timeout: float = DEFAULT_TIMEOUT_SECONDS

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env

        api_key = (env.get("SELLASIST_API_KEY") or "").strip()
        if not api_key:
            raise ConfigError(
                "Brak zmiennej SELLASIST_API_KEY. Klucz wygenerujesz w Sellasist: "
                "Integracje > Klucze API."
            )

        raw_url = (env.get("SELLASIST_URL") or "").strip()
        if not raw_url:
            raise ConfigError(
                "Brak zmiennej SELLASIST_URL. Podaj nazwę konta (np. 'mojsklep') "
                "lub adres (np. 'https://mojsklep.sellasist.pl')."
            )

        return cls(
            api_key=api_key,
            base_url=normalize_base_url(raw_url),
            max_products_per_call=_parse_max(env.get("SELLASIST_MAX_PRODUCTS_PER_CALL")),
            read_only=_parse_bool(env.get("SELLASIST_READ_ONLY")),
            timeout=_parse_timeout(env.get("SELLASIST_TIMEOUT")),
        )


MIN_TOKEN_LENGTH = 32
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


@dataclass(frozen=True)
class TransportSettings:
    """Jak serwer MCP wystawia narzędzia: stdio (domyślnie) albo HTTP (np. w kontenerze)."""

    transport: str = "stdio"
    host: str = "127.0.0.1"
    port: int = 8000
    path: str = "/mcp"
    token: str | None = field(default=None, repr=False)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> TransportSettings:
        env = os.environ if env is None else env

        transport = (env.get("SELLASIST_MCP_TRANSPORT") or "stdio").strip().lower()
        if transport not in {"stdio", "http"}:
            raise ConfigError(
                f"SELLASIST_MCP_TRANSPORT musi mieć wartość 'stdio' albo 'http' (podano {transport!r})."
            )

        host = (env.get("SELLASIST_MCP_HOST") or "127.0.0.1").strip()
        raw_port = (env.get("SELLASIST_MCP_PORT") or "8000").strip()
        try:
            port = int(raw_port)
        except ValueError as exc:
            raise ConfigError(f"SELLASIST_MCP_PORT musi być liczbą (podano {raw_port!r}).") from exc
        if not 1 <= port <= 65535:
            raise ConfigError(f"SELLASIST_MCP_PORT poza zakresem 1–65535 (podano {port}).")

        token = (env.get("SELLASIST_MCP_TOKEN") or "").strip() or None
        if transport == "http":
            if token is not None and len(token) < MIN_TOKEN_LENGTH:
                raise ConfigError(
                    f"SELLASIST_MCP_TOKEN musi mieć co najmniej {MIN_TOKEN_LENGTH} znaki. "
                    "Wygeneruj go np. poleceniem: openssl rand -hex 32"
                )
            if token is None and host not in LOOPBACK_HOSTS:
                raise ConfigError(
                    f"Serwer HTTP nasłuchuje na {host!r}, więc wymaga SELLASIST_MCP_TOKEN – bez "
                    "niego każdy z dostępem do portu mógłby zmieniać dane w Sellasist. "
                    "Wygeneruj token: openssl rand -hex 32"
                )

        return cls(transport=transport, host=host, port=port, token=token)


def normalize_base_url(value: str) -> str:
    """Zamienia nazwę konta lub adres organizacji na bazowy URL API.

    'mojsklep'                              -> https://mojsklep.sellasist.pl/api/v1
    'mojsklep.sellasist.pl'                 -> https://mojsklep.sellasist.pl/api/v1
    'https://mojsklep.sellasist.pl/'        -> https://mojsklep.sellasist.pl/api/v1
    'https://mojsklep.sellasist.pl/api/v1'  -> bez zmian
    """
    value = value.strip().rstrip("/")
    if not value:
        raise ConfigError("SELLASIST_URL jest pusty.")

    if "://" not in value:
        host_part = value if "." in value else f"{value}.sellasist.pl"
        value = f"https://{host_part}"

    parts = urlsplit(value)
    if parts.scheme != "https":
        raise ConfigError(
            f"SELLASIST_URL musi używać https (podano schemat '{parts.scheme}'), "
            "inaczej klucz API szedłby otwartym tekstem."
        )
    if not parts.hostname:
        raise ConfigError(f"Nie rozpoznano hosta w SELLASIST_URL: {value!r}")
    if parts.query or parts.fragment:
        raise ConfigError("SELLASIST_URL nie może zawierać parametrów zapytania ani fragmentu (#).")

    path = parts.path.rstrip("/")
    if path in ("", "/api"):
        path = API_PATH
    elif not path.endswith(API_PATH):
        raise ConfigError(
            f"Nieoczekiwana ścieżka w SELLASIST_URL: {parts.path!r}. "
            "Podaj sam adres konta, np. https://mojsklep.sellasist.pl"
        )

    return urlunsplit(("https", parts.netloc, path, "", ""))


def _parse_bool(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "tak", "on"}


def _parse_max(value: str | None) -> int:
    if value is None or not value.strip():
        return DEFAULT_MAX_PRODUCTS_PER_CALL
    try:
        number = int(value.strip())
    except ValueError as exc:
        raise ConfigError(
            f"SELLASIST_MAX_PRODUCTS_PER_CALL musi być liczbą całkowitą (podano {value!r})."
        ) from exc
    if not 1 <= number <= HARD_MAX_PRODUCTS_PER_CALL:
        raise ConfigError(
            f"SELLASIST_MAX_PRODUCTS_PER_CALL musi mieścić się w zakresie "
            f"1–{HARD_MAX_PRODUCTS_PER_CALL} (podano {number})."
        )
    return number


def _parse_timeout(value: str | None) -> float:
    if value is None or not value.strip():
        return DEFAULT_TIMEOUT_SECONDS
    try:
        number = float(value.strip())
    except ValueError as exc:
        raise ConfigError(f"SELLASIST_TIMEOUT musi być liczbą sekund (podano {value!r}).") from exc
    if number <= 0:
        raise ConfigError("SELLASIST_TIMEOUT musi być większy od zera.")
    return number
