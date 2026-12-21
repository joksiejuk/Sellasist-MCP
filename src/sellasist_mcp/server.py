"""Punkt wejścia serwera MCP Sellasist."""

from __future__ import annotations

import sys
from pathlib import Path

from dotenv import find_dotenv, load_dotenv
from fastmcp import FastMCP
from fastmcp.server.auth import AuthProvider
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import __version__
from .auth import BearerTokenVerifier
from .client import SellasistClient
from .config import ConfigError, Settings, TransportSettings
from .tools import MODULES
from .tools._base import Registrar


def _instructions(settings: Settings) -> str:
    mode = (
        "Serwer działa w trybie TYLKO DO ODCZYTU – narzędzia zapisu są wyłączone."
        if settings.read_only
        else (
            "Narzędzia zapisu (opis zaczyna się od [ZAPIS]) i usuwania ([USUWANIE]) od razu "
            "zmieniają dane na produkcyjnym koncie Sellasist i mogą zsynchronizować się ze "
            "sklepami/marketplace'ami. Przed zapisem pobierz aktualny stan zasobu, a przy "
            "zmianach masowych lub usuwaniu potwierdź zakres z użytkownikiem."
        )
    )
    return (
        "Serwer MCP dla API Sellasist: produkty, warianty, stany magazynowe, magazyny, zdjęcia, "
        "zestawy, kategorie, producenci, atrybuty, parametry, dodatkowe pola, powiązania z "
        "ofertami, VAT, GPSR.\n\n"
        f"Limit: maksymalnie {settings.max_products_per_call} produktów/pozycji na jedno "
        "wywołanie. Listy zwracają najwyżej tyle pozycji (dalsze strony: next_offset). "
        "Zapisy masowe z dłuższą listą są odrzucane w całości – trzeba je podzielić.\n\n"
        f"{mode}"
    )


def create_server(
    settings: Settings,
    client: SellasistClient | None = None,
    *,
    auth: AuthProvider | None = None,
) -> FastMCP:
    client = client or SellasistClient(settings)
    mcp = FastMCP(
        name="sellasist",
        version=__version__,
        instructions=_instructions(settings),
        auth=auth,
    )

    @mcp.custom_route("/health", methods=["GET"], include_in_schema=False)
    async def health(_: Request) -> JSONResponse:
        # Tylko informacja, że proces żyje – bez zapytań do Sellasist i bez danych konta.
        return JSONResponse({"status": "ok"})

    registrar = Registrar(mcp, settings)
    for module in MODULES:
        module.register(registrar, client)
    return mcp


def load_env_files() -> None:
    """Wczytuje .env z bieżącego katalogu (lub wyżej) oraz z katalogu projektu.

    Zmienne już ustawione w środowisku mają pierwszeństwo.
    """
    candidates = [find_dotenv(usecwd=True), Path(__file__).resolve().parents[2] / ".env"]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            load_dotenv(candidate, override=False)


def main() -> None:
    load_env_files()
    try:
        settings = Settings.from_env()
        transport = TransportSettings.from_env()
    except ConfigError as exc:
        print(f"Błąd konfiguracji serwera Sellasist MCP: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc

    if transport.transport == "stdio":
        create_server(settings).run(show_banner=False)
        return

    auth = BearerTokenVerifier(transport.token) if transport.token else None
    if auth is None:
        print(
            "UWAGA: serwer HTTP działa bez tokena (dozwolone tylko na localhost).",
            file=sys.stderr,
        )
    create_server(settings, auth=auth).run(
        transport="http",
        host=transport.host,
        port=transport.port,
        path=transport.path,
        show_banner=False,
    )


if __name__ == "__main__":
    main()
