"""Stany magazynowe produktów i magazyny."""

from typing import Annotated, Any

from fastmcp.exceptions import ToolError
from pydantic import Field

from ..client import SellasistClient
from ..limits import ensure_batch_size, paginated, resolve_limit
from ._base import Offset, Registrar, Resource, register_crud

_IDENTIFIERS = ("id", "ean", "symbol", "catalog_number")


def register(reg: Registrar, client: SellasistClient) -> None:
    max_n = reg.max_products

    @reg.read()
    async def get_product_stock(
        product_id: Annotated[
            int | None, Field(ge=1, description="ID produktu (najwyższy priorytet).")
        ] = None,
        ean: Annotated[str | None, Field(description="Kod EAN.")] = None,
        symbol: Annotated[str | None, Field(description="Symbol produktu.")] = None,
        catalog_number: Annotated[str | None, Field(description="Numer katalogowy.")] = None,
        offset: Offset = 0,
        limit: Annotated[
            int | None,
            Field(ge=1, description=f"Ile pozycji zwrócić. Domyślnie i maksymalnie {max_n}."),
        ] = None,
    ) -> dict[str, Any]:
        """Pobiera stany magazynowe (GET /products_stock). Podaj jeden identyfikator
        (product_id, ean, symbol lub catalog_number – liczy się pierwszy w tej kolejności),
        aby sprawdzić jeden produkt, albo żaden, aby pobrać listę z paginacją. Tylko odczyt."""
        applied = resolve_limit(limit, max_n)
        data = await client.get_list(
            "/products_stock",
            params={
                "id": product_id,
                "ean": ean,
                "symbol": symbol,
                "catalog_number": catalog_number,
                "offset": offset,
                "limit": applied,
            },
        )
        return paginated(data, offset=offset, limit=applied, requested=limit, maximum=max_n)

    @reg.write(
        idempotent=True,
        description=(
            f"[ZAPIS – MASOWY] USTAWIA stan magazynowy produktów (PUT /products_stock). Podana "
            f"`quantity` zastępuje obecny stan (nie jest dodawana). Maksymalnie {max_n} pozycji "
            "na wywołanie – dłuższa lista jest ODRZUCANA w całości i nic nie zostaje wysłane. "
            "Nowe stany od razu trafiają na konto produkcyjne i mogą zsynchronizować się "
            "z ofertami w sklepach/marketplace'ach (np. wyzerowanie stanu może zakończyć ofertę).\n\n"
            "Każda pozycja: `quantity` (liczba całkowita, wymagana) oraz co najmniej jeden "
            "identyfikator: `id` (ID produktu), `ean`, `symbol` lub `catalog_number`. "
            "Stany w konkretnych magazynach/lokalizacjach zmienisz przez update_product "
            "(pole storages) lub bulk_update_products."
        ),
    )
    async def update_product_stock(
        items: Annotated[
            list[dict[str, Any]],
            Field(description=f"Pozycje {{id|ean|symbol|catalog_number, quantity}} (maks. {max_n})."),
        ],
    ) -> Any:
        ensure_batch_size(items, max_n, "pozycji stanów magazynowych")
        for index, item in enumerate(items):
            quantity = item.get("quantity")
            if not isinstance(quantity, int) or isinstance(quantity, bool):
                raise ToolError(
                    f"Pozycja nr {index + 1}: `quantity` musi być liczbą całkowitą. "
                    "Nic nie zostało wysłane."
                )
            if not any(item.get(key) not in (None, "") for key in _IDENTIFIERS):
                raise ToolError(
                    f"Pozycja nr {index + 1} nie ma identyfikatora (id, ean, symbol lub "
                    "catalog_number). Nic nie zostało wysłane."
                )
        return await client.put("/products_stock", json={"products": items})

    register_crud(
        reg,
        client,
        Resource(
            path="/storages",
            singular="storage",
            plural="storages",
            acc="magazyn",
            gen="magazynu",
            gen_pl="magazynów",
            paginated=False,
            fields_doc=(
                "- title – nazwa magazynu\n- address – adres\n"
                "- delivery_time – czas dostawy w dniach\n- supply_price – cena dostawy\n"
                "- external_id – identyfikator zewnętrzny\n"
                "- data_url – adres bramki XML do zaczytywania danych"
            ),
            delete_note=(
                " Usunięcie magazynu może usunąć zapisane w nim stany produktów – sprawdź je "
                "wcześniej (get_product_stock / get_product)."
            ),
        ),
    )
