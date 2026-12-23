"""Asynchroniczny klient HTTP dla Sellasist REST API."""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
from fastmcp.exceptions import ToolError

from . import __version__
from .config import Settings

_MAX_ERROR_BODY = 1500


class SellasistHTTPError(ToolError):
    """Odpowiedź API z kodem błędu (4xx/5xx).

    Dla narzędzi to zwykły ToolError z tym samym komunikatem; narzędzia, które muszą
    rozpoznać kod (np. ponawianie po 429), czytają `status_code` i `retry_after`.
    """

    def __init__(self, message: str, *, status_code: int, retry_after: float | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


class SellasistTransportError(ToolError):
    """Brak odpowiedzi API: przekroczony czas oczekiwania albo błąd połączenia.

    `request_may_have_been_sent` mówi, czy żądanie mogło dotrzeć do API (np. timeout przy
    odczycie odpowiedzi) – wtedy zapis mógł się wykonać mimo błędu.
    """

    def __init__(self, message: str, *, timed_out: bool, request_may_have_been_sent: bool):
        super().__init__(message)
        self.timed_out = timed_out
        self.request_may_have_been_sent = request_may_have_been_sent

_STATUS_HINTS = {
    401: "Sprawdź SELLASIST_API_KEY oraz to, czy SELLASIST_URL wskazuje właściwe konto.",
    403: "Klucz API nie ma uprawnień do tej operacji.",
    404: "Zasób nie istnieje – sprawdź podane ID.",
    413: "Za dużo pozycji w jednym żądaniu.",
    422: "API odrzuciło dane wejściowe – popraw pola wskazane w komunikacie.",
    429: "Przekroczono limit zapytań API – odczekaj chwilę i spróbuj ponownie.",
}


class SellasistClient:
    """Cienka warstwa nad httpx: autoryzacja nagłówkiem apiKey i czytelne błędy."""

    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None):
        self._settings = settings
        self._transport = transport
        self._http: httpx.AsyncClient | None = None

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(
                base_url=self._settings.base_url,
                headers={
                    "apiKey": self._settings.api_key,
                    "Accept": "application/json",
                    "User-Agent": f"sellasist-mcp/{__version__}",
                },
                timeout=self._settings.timeout,
                transport=self._transport,
            )
        return self._http

    async def aclose(self) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    async def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return await self.request("GET", path, params=params)

    async def get_list(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """GET dla endpointów listowych. Sellasist zwraca 404 'No records found', gdy lista
        jest pusta – zamieniamy to na pustą listę zamiast błędu."""
        return await self.request("GET", path, params=params, empty_on_no_records=True)

    async def post(self, path: str, json: Any = None, params: dict[str, Any] | None = None) -> Any:
        return await self.request("POST", path, json=json, params=params)

    async def put(self, path: str, json: Any = None, params: dict[str, Any] | None = None) -> Any:
        return await self.request("PUT", path, json=json, params=params)

    async def delete(self, path: str, json: Any = None, params: dict[str, Any] | None = None) -> Any:
        return await self.request("DELETE", path, json=json, params=params)

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
        empty_on_no_records: bool = False,
    ) -> Any:
        kwargs: dict[str, Any] = {"params": _clean_params(params)}
        if json is not None:
            kwargs["json"] = json

        try:
            response = await self._client().request(method, path, **kwargs)
        except httpx.TimeoutException as exc:
            hint = (
                " Przy operacji zapisu sprawdź przed ponowieniem, czy zmiana nie została już zastosowana."
                if method != "GET"
                else ""
            )
            raise SellasistTransportError(
                f"Przekroczono czas oczekiwania ({self._settings.timeout:g} s) na odpowiedź Sellasist "
                f"dla {method} {path}.{hint}",
                timed_out=True,
                # Przy timeoucie nawiązywania połączenia żądanie nie zostało wysłane.
                request_may_have_been_sent=not isinstance(exc, httpx.ConnectTimeout),
            ) from exc
        except httpx.RequestError as exc:
            raise SellasistTransportError(
                f"Nie udało się połączyć z Sellasist dla {method} {path}: {type(exc).__name__}.",
                timed_out=False,
                request_may_have_been_sent=not isinstance(exc, httpx.ConnectError),
            ) from exc

        if (
            empty_on_no_records
            and response.status_code == 404
            and "no records" in _extract_error_detail(response).lower()
        ):
            return []
        if response.is_error:
            raise SellasistHTTPError(
                self._error_message(response, method, path),
                status_code=response.status_code,
                retry_after=_parse_retry_after(response.headers.get("Retry-After")),
            )
        return _parse_body(response)

    def _error_message(self, response: httpx.Response, method: str, path: str) -> str:
        detail = _extract_error_detail(response)
        detail = self._redact(detail)
        message = f"Sellasist API zwróciło błąd {response.status_code} dla {method} {path}"
        if detail:
            message += f": {detail}"
        hint = _STATUS_HINTS.get(response.status_code)
        if hint:
            message += f" ({hint})"
        return message

    def _redact(self, text: str) -> str:
        key = self._settings.api_key
        return text.replace(key, "***") if key else text


def _clean_params(params: dict[str, Any] | None) -> dict[str, Any] | None:
    if not params:
        return None
    cleaned: dict[str, Any] = {}
    for key, value in params.items():
        if value is None:
            continue
        if isinstance(value, bool):
            cleaned[key] = "true" if value else "false"
        elif isinstance(value, (list, tuple)):
            cleaned[key] = ",".join(str(v) for v in value)
        else:
            cleaned[key] = value
    return cleaned or None


def _parse_retry_after(value: str | None) -> float | None:
    """Nagłówek Retry-After: liczba sekund albo data HTTP. Błędna wartość = brak."""
    if not value:
        return None
    value = value.strip()
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
        if when is None:
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        seconds = (when - datetime.now(timezone.utc)).total_seconds()
    return max(seconds, 0.0)


def _parse_body(response: httpx.Response) -> Any:
    if response.status_code == 204 or not response.content:
        return {"status": "ok", "http_status": response.status_code}
    try:
        return response.json()
    except ValueError:
        return {"http_status": response.status_code, "raw": response.text[:_MAX_ERROR_BODY]}


def _extract_error_detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text.strip()[:_MAX_ERROR_BODY]
    if isinstance(body, dict):
        for key in ("message", "error", "errors", "detail"):
            if body.get(key):
                value = body[key]
                text = value if isinstance(value, str) else repr(value)
                return text[:_MAX_ERROR_BODY]
    return repr(body)[:_MAX_ERROR_BODY]
