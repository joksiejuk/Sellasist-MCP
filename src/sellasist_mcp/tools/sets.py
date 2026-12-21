"""Zestawy produktowe (produkt główny złożony z innych produktów/wariantów)."""

from typing import Annotated, Any

from pydantic import Field

from ..client import SellasistClient
from ..limits import ensure_batch_size, paginated, resolve_limit
from ._base import Offset, Registrar

MainProductId = Annotated[
    int, Field(ge=1, description="ID produktu będącego zestawem (produkt główny, as_set=1).")
]


def register(reg: Registrar, client: SellasistClient) -> None:
    max_n = reg.max_products

    @reg.read()
    async def get_product_set(main_product_id: MainProductId) -> Any:
        """Pobiera zawartość zestawu produktowego (GET /sets/{main_product_id}): pozycje
        z ID powiązania, produktem/wariantem, ilością i ceną. Tylko odczyt."""
        return await client.get_list(f"/sets/{main_product_id}")

    @reg.read()
    async def list_product_sets(
        offset: Offset = 0,
        limit: Annotated[
            int | None,
            Field(ge=1, description=f"Ile pozycji zwrócić. Domyślnie i maksymalnie {max_n}."),
        ] = None,
    ) -> dict[str, Any]:
        """Pobiera pozycje wszystkich zestawów produktowych (GET /sets_bulk). API zwraca całość
        naraz, więc paginacja (offset/limit) jest wykonywana po stronie serwera MCP.
        Tylko odczyt."""
        applied = resolve_limit(limit, max_n)
        data = await client.get_list("/sets_bulk")
        if not isinstance(data, list):
            return paginated(data, offset=offset, limit=applied, requested=limit, maximum=max_n)
        page = data[offset : offset + applied]
        result = paginated(page, offset=offset, limit=applied, requested=limit, maximum=max_n)
        # Znamy pełną liczbę pozycji, więc next_offset można policzyć dokładnie.
        result["total"] = len(data)
        result["next_offset"] = offset + len(page) if offset + len(page) < len(data) else None
        return result

    @reg.write(
        description=(
            f"[ZAPIS] Dodaje produkty/warianty do zestawu (POST /sets/{{main_product_id}}). "
            f"Maksymalnie {max_n} pozycji na wywołanie – dłuższa lista jest ODRZUCANA. Każde "
            "wywołanie dodaje nowe pozycje (nie scala z istniejącymi) – najpierw sprawdź zestaw "
            "przez get_product_set. Zmiana składu zestawu wpływa na jego dostępny stan.\n\n"
            "Pozycja: product_id, productvariant_id (opcjonalnie, dla wariantu), quantity "
            "(ile sztuk w zestawie), price (cena składnika w zestawie)."
        )
    )
    async def add_products_to_set(
        main_product_id: MainProductId,
        items: Annotated[
            list[dict[str, Any]], Field(description=f"Pozycje do dodania (maks. {max_n}).")
        ],
    ) -> Any:
        ensure_batch_size(items, max_n, "pozycji zestawu")
        return await client.post(f"/sets/{main_product_id}", json=items)

    @reg.write(
        idempotent=True,
        description=(
            f"[ZAPIS] Zmienia ilość lub cenę istniejących pozycji zestawu "
            f"(PUT /sets/{{main_product_id}}). Maksymalnie {max_n} pozycji – dłuższa lista jest "
            "ODRZUCANA.\n\nPozycja: id (ID powiązania z get_product_set – wymagane), quantity, price."
        ),
    )
    async def update_product_set(
        main_product_id: MainProductId,
        items: Annotated[
            list[dict[str, Any]], Field(description=f"Pozycje do zmiany (maks. {max_n}).")
        ],
    ) -> Any:
        ensure_batch_size(items, max_n, "pozycji zestawu")
        return await client.put(f"/sets/{main_product_id}", json=items)

    @reg.write(
        idempotent=True,
        description=(
            f"[ZAPIS – MASOWY] Aktualizuje pozycje wielu zestawów naraz (PUT /sets_bulk). "
            f"Maksymalnie {max_n} pozycji – dłuższa lista jest ODRZUCANA w całości i nic nie "
            "zostaje wysłane.\n\nPozycja: id (ID powiązania), main_product_id, product_id lub "
            "product_symbol, productvariant_id, quantity, price."
        ),
    )
    async def bulk_update_product_sets(
        items: Annotated[
            list[dict[str, Any]], Field(description=f"Pozycje zestawów (maks. {max_n}).")
        ],
    ) -> Any:
        ensure_batch_size(items, max_n, "pozycji zestawów")
        return await client.put("/sets_bulk", json=items)

    @reg.delete(
        description=(
            "[USUWANIE – nieodwracalne] Usuwa jedną pozycję z zestawu produktowego "
            "(DELETE /sets_items/{item_id}). `item_id` to ID powiązania z get_product_set, "
            "a nie ID produktu. Sam produkt-składnik nie jest usuwany."
        )
    )
    async def delete_set_item(
        item_id: Annotated[int, Field(ge=1, description="ID powiązania w zestawie.")],
    ) -> Any:
        return await client.delete(f"/sets_items/{item_id}")
