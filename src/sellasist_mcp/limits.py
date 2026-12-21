"""Limit liczby produktów na jedno wywołanie narzędzia.

Odczyt: limit większy niż dopuszczalny jest obniżany, a wynik zawiera informację,
jak pobrać kolejną stronę.
Zapis masowy: lista dłuższa niż limit jest odrzucana w całości, zanim cokolwiek
zostanie wysłane do Sellasist.
"""

from __future__ import annotations

from typing import Any

from fastmcp.exceptions import ToolError


def resolve_limit(requested: int | None, maximum: int) -> int:
    """Zwraca limit, który faktycznie zostanie wysłany do API."""
    if requested is None or requested > maximum:
        return maximum
    return requested


def ensure_batch_size(items: list[Any], maximum: int, what: str) -> None:
    """Odrzuca wywołanie, jeśli lista jest pusta albo przekracza limit."""
    if not items:
        raise ToolError(f"Lista {what} jest pusta – nie ma czego wysłać.")
    if len(items) > maximum:
        raise ToolError(
            f"Odrzucono: przekazano {len(items)} {what}, a limit na jedno wywołanie to {maximum} "
            f"(SELLASIST_MAX_PRODUCTS_PER_CALL). Nic nie zostało wysłane do Sellasist. "
            f"Podziel dane na części po maksymalnie {maximum} pozycji."
        )


def paginated(
    data: Any,
    *,
    offset: int,
    limit: int,
    requested: int | None,
    maximum: int,
) -> dict[str, Any]:
    """Ujednolica odpowiedź listy i pilnuje, by nie zwrócić więcej niż `limit` pozycji."""
    meta: dict[str, Any] = {}
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict) and isinstance(data.get("data"), list):
        items = data["data"]
        meta = {k: v for k, v in data.items() if k != "data"}
    else:
        return {"result": data, "offset": offset, "limit": limit}

    api_returned_more = len(items) > limit
    items = items[:limit]
    full_page = len(items) >= limit

    result: dict[str, Any] = {
        "items": items,
        "count": len(items),
        "offset": offset,
        "limit": limit,
        "next_offset": offset + len(items) if full_page else None,
    }

    notes = []
    if requested is not None and requested > maximum:
        notes.append(
            f"Żądany limit {requested} przekracza limit serwera ({maximum}); zwrócono co najwyżej "
            f"{maximum} pozycji."
        )
    if api_returned_more:
        notes.append(f"API zwróciło więcej pozycji niż {limit}; nadmiar został obcięty.")
    if notes:
        if full_page:
            notes.append(f"Kolejną porcję pobierzesz z offset={offset + len(items)}.")
        result["note"] = " ".join(notes)
    if meta:
        result["meta"] = meta
    return result
