"""Masowe przypinanie parametrów (qualities) do produktów.

API Sellasist nie ma endpointu masowego, więc każda para produkt + parametr to osobne
żądanie POST /products_qualities/{product_id}. Pojedyncze przypięcie: assign_quality_to_product
(moduł products).
"""

import asyncio
from dataclasses import dataclass
from typing import Annotated, Any

from fastmcp.exceptions import ToolError
from pydantic import Field

from ..client import SellasistClient, SellasistHTTPError, SellasistTransportError
from ..limits import ensure_batch_size
from ._base import Registrar

# Przy więcej niż 3 równoległych żądaniach API zwracało 429 – zostawiamy zapas.
MAX_CONCURRENCY = 2
# Ponowienia po 429 (łącznie najwyżej MAX_RETRIES_429 + 1 prób jednej pary).
MAX_RETRIES_429 = 4
BASE_RETRY_DELAY = 1.0
MAX_RETRY_DELAY = 60.0
# Komunikaty błędów w wyniku są skracane, żeby wynik dla wielu par pozostał zwięzły.
MAX_ERROR_LENGTH = 300

NOTHING_SENT = "Nic nie zostało wysłane."

# Podmieniane w testach, żeby nie czekać naprawdę między ponowieniami.
_sleep = asyncio.sleep


@dataclass(frozen=True)
class _Pair:
    item_no: int
    product_id: int
    quality_id: int
    property_ids: tuple[int, ...]

    def ref(self) -> dict[str, int]:
        return {"product_id": self.product_id, "quality_id": self.quality_id}


def _is_id(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _id_list(item: dict[str, Any], key: str, item_no: int, what: str) -> list[int]:
    value = item.get(key)
    if not isinstance(value, list) or not value:
        raise ToolError(
            f"Pozycja nr {item_no}: `{key}` musi być niepustą listą {what}. {NOTHING_SENT}"
        )
    for element in value:
        if not _is_id(element):
            raise ToolError(
                f"Pozycja nr {item_no}: `{key}` zawiera {element!r} – ID musi być liczbą "
                f"całkowitą >= 1. {NOTHING_SENT}"
            )
    return value


def expand_items(items: list[Any], maximum: int) -> list[_Pair]:
    """Waliduje pozycje i rozwija je na pary produkt + parametr. Nie wysyła niczego."""
    if not items:
        raise ToolError(f"Lista `items` jest pusta – nie ma czego przypiąć. {NOTHING_SENT}")

    pairs: list[_Pair] = []
    for index, item in enumerate(items):
        item_no = index + 1
        if not isinstance(item, dict):
            raise ToolError(
                f"Pozycja nr {item_no} musi być obiektem {{product_ids, quality_id, property_ids}}. "
                f"{NOTHING_SENT}"
            )
        product_ids = _id_list(item, "product_ids", item_no, "ID produktów")
        quality_id = item.get("quality_id")
        if not _is_id(quality_id):
            raise ToolError(
                f"Pozycja nr {item_no}: `quality_id` jest wymagane i musi być liczbą całkowitą "
                f">= 1 (podano {quality_id!r}). {NOTHING_SENT}"
            )
        # Puste property_ids byłoby groźne: API przypina wtedy WSZYSTKIE wartości parametru.
        property_ids = tuple(_id_list(item, "property_ids", item_no, "ID wartości parametru"))
        for product_id in product_ids:
            pairs.append(_Pair(item_no, product_id, quality_id, property_ids))

    ensure_batch_size(pairs, maximum, "par produkt + parametr (po rozwinięciu product_ids)")

    seen: dict[tuple[int, int], int] = {}
    for pair in pairs:
        key = (pair.product_id, pair.quality_id)
        if key in seen:
            first = seen[key]
            where = "w tej samej pozycji" if first == pair.item_no else f"także w pozycji nr {first}"
            raise ToolError(
                f"Pozycja nr {pair.item_no}: para produkt {pair.product_id} + parametr "
                f"{pair.quality_id} występuje {where}. Połącz wartości w jedną pozycję. {NOTHING_SENT}"
            )
        seen[key] = pair.item_no
    return pairs


def _short(message: str) -> str:
    return message if len(message) <= MAX_ERROR_LENGTH else message[: MAX_ERROR_LENGTH - 1] + "…"


def _retry_delay(retry_no: int, retry_after: float | None) -> float:
    backoff = BASE_RETRY_DELAY * (2**retry_no)
    return min(max(backoff, retry_after or 0.0), MAX_RETRY_DELAY)


async def assign_pairs(client: SellasistClient, pairs: list[_Pair]) -> dict[str, Any]:
    """Wysyła pary (najwyżej MAX_CONCURRENCY naraz) i zbiera zwięzły wynik."""
    outcomes: list[tuple[str, dict[str, Any]] | None] = [None] * len(pairs)
    state = {"next": 0, "stop": None}

    async def send(pair: _Pair) -> tuple[str, dict[str, Any]]:
        body = {"quality_id": pair.quality_id, "properties_id": list(pair.property_ids)}
        retry_no = 0
        while True:
            try:
                await client.post(f"/products_qualities/{pair.product_id}", json=body)
                return "succeeded", pair.ref()
            except SellasistHTTPError as exc:
                if exc.status_code in (401, 403):
                    state["stop"] = exc.status_code
                    return "failed", {**pair.ref(), "error": _short(str(exc))}
                if exc.status_code != 429 or retry_no >= MAX_RETRIES_429:
                    return "failed", {**pair.ref(), "error": _short(str(exc))}
                await _sleep(_retry_delay(retry_no, exc.retry_after))
                retry_no += 1
                if state["stop"] is not None:
                    return "failed", {
                        **pair.ref(),
                        "error": (
                            f"Nie zapisano (API zwróciło 429), a ponawianie przerwano po błędzie "
                            f"{state['stop']}."
                        ),
                    }
            except SellasistTransportError as exc:
                if exc.request_may_have_been_sent:
                    # Nie ponawiamy: zapis mógł się wykonać. Do sprawdzenia przez get_product.
                    return "uncertain", {
                        **pair.ref(),
                        "error": _short(f"{exc} Sprawdź produkt przez get_product."),
                    }
                return "failed", {**pair.ref(), "error": _short(str(exc))}
            except Exception as exc:  # noqa: BLE001 – błąd jednej pary nie przerywa pozostałych
                # Bez treści wyjątku, żeby nie przenieść do wyniku niczego poza typem błędu.
                return "uncertain", {
                    **pair.ref(),
                    "error": f"Nieoczekiwany błąd ({type(exc).__name__}). Sprawdź produkt przez get_product.",
                }

    async def worker() -> None:
        while state["stop"] is None and state["next"] < len(pairs):
            index = state["next"]
            state["next"] += 1
            outcomes[index] = await send(pairs[index])

    await asyncio.gather(*(worker() for _ in range(min(MAX_CONCURRENCY, len(pairs)))))

    result: dict[str, Any] = {
        "requested": len(pairs),
        "succeeded": 0,
        "failed": [],
        "uncertain": [],
        "not_sent": [],
    }
    for pair, outcome in zip(pairs, outcomes):
        if outcome is None:
            result["not_sent"].append(pair.ref())
        elif outcome[0] == "succeeded":
            result["succeeded"] += 1
        else:
            result[outcome[0]].append(outcome[1])
    return result


def register(reg: Registrar, client: SellasistClient) -> None:
    max_n = reg.max_products

    @reg.write(
        idempotent=True,
        description=(
            "[ZAPIS – MASOWY] Przypina wybrane wartości parametrów (cech) do wielu produktów "
            "w jednym wywołaniu. API nie ma endpointu masowego, więc narzędzie wysyła osobne "
            "żądanie POST /products_qualities/{product_id} dla każdej pary produkt + parametr "
            f"(najwyżej {MAX_CONCURRENCY} równolegle, z ponawianiem po błędzie 429). "
            f"Maksymalnie {max_n} par na wywołanie, liczonych PO ROZWINIĘCIU `product_ids` – "
            "dłuższa lista jest ODRZUCANA w całości i nic nie zostaje wysłane. Zmiany od razu "
            "trafiają na konto produkcyjne.\n\n"
            "Pary są zapisywane niezależnie: część może się zapisać mimo błędów innych. Wynik: "
            "{requested, succeeded, failed, uncertain, not_sent}. `uncertain` = brak odpowiedzi "
            "(przekroczony czas oczekiwania) – zmiana mogła się zapisać, więc NIE jest ponawiana; "
            "sprawdź produkt przez get_product przed ponowieniem. Po błędzie 401/403 wysyłanie "
            "jest przerywane, a pary, których nie wysłano, trafiają do `not_sent`.\n\n"
            "Dokumentacja API nie określa, czy przypięcie zastępuje wartości tego parametru "
            "przypięte wcześniej, czy je uzupełnia – przy wątpliwościach sprawdź to najpierw na "
            "jednym produkcie (assign_quality_to_product + get_product).\n\n"
            "Pozycja `items`: {product_ids: [ID produktów], quality_id: ID parametru "
            "(list_qualities), property_ids: [ID wartości (list_quality_values)]} – wszystkie pola "
            "wymagane i niepuste. Puste `property_ids` jest odrzucane, bo API przypięłoby wtedy "
            "WSZYSTKIE wartości parametru. Ta sama para produkt + parametr nie może wystąpić "
            "dwa razy."
        ),
    )
    async def bulk_assign_qualities(
        items: Annotated[
            list[dict[str, Any]],
            Field(
                description=(
                    "Pozycje {product_ids: [int], quality_id: int, property_ids: [int]}: przypnij "
                    f"te wartości parametru do wszystkich podanych produktów. Łącznie maks. {max_n} "
                    "par produkt + parametr."
                )
            ),
        ],
    ) -> dict[str, Any]:
        pairs = expand_items(items, max_n)
        return await assign_pairs(client, pairs)
