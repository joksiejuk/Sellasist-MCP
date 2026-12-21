"""Produkty: lista, szczegóły, tworzenie, aktualizacja (także masowa), logi, parametry."""

from typing import Annotated, Any, Literal

from fastmcp.exceptions import ToolError
from pydantic import Field

from ..client import SellasistClient
from ..limits import ensure_batch_size, paginated, resolve_limit
from ._base import Offset, Registrar, drop_none, require_data

ProductId = Annotated[int, Field(ge=1, description="ID produktu w Sellasist.")]

PRODUCT_FIELDS_DOC = """\
- title – nazwa produktu (PL); description, description_short – opisy (HTML)
- price, price_promo, promotion (0/1), currency (np. "pln"), vat (np. 23), vat_rates {"DE": 19, ...}
- prices [{currency, price, price_promo}] – ceny w innych walutach
- pricesfieldsvalues [{pricesfield_id, value, currency}] – dodatkowe pola cenowe
- ean, additional_eans, symbol, catalog (numer katalogowy), pack_ean
- quantity, weight (kg), volume, unit_id, step, alert (minimalny stan), location
- status (1 = aktywny, 0 = nieaktywny), bestseller (0/1), new (0/1), priority
- category_id, categories (lista ID), manufacturer_id, variants_group_id, attributes_group_id
- descriptions [{datacell_id, content}], meta {title, keywords, description}
- images – lista adresów URL zdjęć
- storages [{storage_id, quantity, rack_id, shelf_id, product_variant_id}]
- suppliers [{supplier_id, quantity}], availability_id, shipment_template_id
- additional_fields [{field_id, field_value}] – dodatkowe pola produktu (list_product_fields)
- packages {normal: {width, length, height}, collective: {...}}
- variants {group_name, options: [{name, catalog, quantity, price, price_promo}]}
- responsibleperson_id, before_gpsr (0/1) – dane GPSR; as_set (0/1) – produkt jest zestawem"""

PRODUCT_UPDATE_EXTRA_DOC = """\
- locations [{storage_id, shelf_id, rack_id, quantity, expiration_date}]
- shops_settings [{shop_id, price, price_promo, promotion, promotion_end}] – ceny per sklep
- external_shops_mappings [{shop_id, foreign_id}]
- additional_eans [{id, ean, delete}] – dodanie/zmiana/usunięcie (delete=true) dodatkowego EAN"""


def register(reg: Registrar, client: SellasistClient) -> None:
    max_n = reg.max_products
    ProductLimit = Annotated[
        int | None,
        Field(
            ge=1,
            description=(
                f"Ile pozycji zwrócić. Domyślnie i maksymalnie {max_n} (limit serwera MCP – "
                "większa wartość zostanie obniżona)."
            ),
        ),
    ]

    @reg.read()
    async def list_products(
        offset: Offset = 0,
        limit: ProductLimit = None,
        status: Annotated[
            Literal["active"] | None,
            Field(description="'active' = tylko aktywne. Brak = wszystkie produkty."),
        ] = None,
        manufacturer: Annotated[
            str | None, Field(description="Dokładna nazwa producenta.")
        ] = None,
        category_ids: Annotated[
            list[int] | None, Field(description="ID kategorii (jedno lub kilka).")
        ] = None,
        ean: Annotated[str | None, Field(description="Dokładny kod EAN.")] = None,
        symbol: Annotated[str | None, Field(description="Dokładny symbol produktu.")] = None,
        catalog_number: Annotated[str | None, Field(description="Dokładny numer katalogowy.")] = None,
        from_id: Annotated[
            int | None, Field(ge=0, description="Zwróć tylko produkty o ID większym niż podane.")
        ] = None,
        auction_id: Annotated[
            str | None,
            Field(description="ID oferty w zewnętrznym serwisie (np. numer aukcji Allegro)."),
        ] = None,
        sort: Annotated[
            Literal["asc", "desc"] | None, Field(description="Kierunek sortowania po ID.")
        ] = None,
        sort_date: Annotated[
            Literal["asc", "desc"] | None,
            Field(description="Sortowanie po dacie utworzenia (ma pierwszeństwo przed `sort`)."),
        ] = None,
    ) -> dict[str, Any]:
        """Pobiera listę produktów (GET /products) z filtrami i paginacją. Tylko odczyt.

        Zwraca {items, count, offset, limit, next_offset}. Gdy next_offset nie jest null,
        kolejną stronę pobierzesz, podając go jako offset."""
        applied = resolve_limit(limit, max_n)
        data = await client.get_list(
            "/products",
            params={
                "offset": offset,
                "limit": applied,
                "status": status,
                "manufacturer": manufacturer,
                "category_id": category_ids,
                "ean": ean,
                "symbol": symbol,
                "catalog_number": catalog_number,
                "from_id": from_id,
                "auction_id": auction_id,
                "sort": sort,
                "sort_date": sort_date,
            },
        )
        return paginated(data, offset=offset, limit=applied, requested=limit, maximum=max_n)

    @reg.read()
    async def get_product(product_id: ProductId) -> Any:
        """Pobiera pełne dane jednego produktu (GET /products/{product_id}): ceny, stany, opisy,
        kategorie, parametry, warianty, zdjęcia. Tylko odczyt."""
        return await client.get(f"/products/{product_id}")

    @reg.read()
    async def list_products_bulk(offset: Offset = 0, limit: ProductLimit = None) -> dict[str, Any]:
        """Pobiera produkty i warianty w skróconym formacie masowym (GET /products_bulk): ceny,
        stany, lokalizacje, magazyny, pola cenowe, powiązane oferty. Tylko odczyt.
        Przydatne przed `bulk_update_products`."""
        applied = resolve_limit(limit, max_n)
        data = await client.get_list("/products_bulk", params={"offset": offset, "limit": applied})
        return paginated(data, offset=offset, limit=applied, requested=limit, maximum=max_n)

    @reg.read()
    async def list_bestsellers(
        page: Annotated[int, Field(ge=1, description="Numer strony.")] = 1,
        limit: ProductLimit = None,
    ) -> dict[str, Any]:
        """Pobiera najlepiej sprzedające się produkty z ostatniego miesiąca (GET /products_bestsellers).
        Paginacja stronami (page). Tylko odczyt."""
        applied = resolve_limit(limit, max_n)
        data = await client.get_list("/products_bestsellers", params={"page": page, "limit": applied})
        result = paginated(data, offset=0, limit=applied, requested=limit, maximum=max_n)
        result.pop("offset", None)
        has_more = result.pop("next_offset", None) is not None
        result["page"] = page
        result["next_page"] = page + 1 if has_more else None
        return result

    @reg.read()
    async def list_product_logs(
        offset: Offset = 0,
        limit: ProductLimit = None,
        product_ids: Annotated[
            list[int] | None, Field(description="Ogranicz do tych produktów.")
        ] = None,
        date_from: Annotated[
            str | None, Field(description="Data akcji od, np. '2026-12-01 00:00:00'.")
        ] = None,
        date_to: Annotated[str | None, Field(description="Data akcji do.")] = None,
        operation_tag: Annotated[
            Literal["product_stock_update"] | None, Field(description="Typ operacji.")
        ] = None,
        has_operation_tag: Annotated[
            bool | None, Field(description="Tylko wpisy z/bez operation_tag.")
        ] = None,
        sort: Annotated[Literal["asc", "desc"] | None, Field(description="Kierunek sortowania.")] = None,
    ) -> dict[str, Any]:
        """Pobiera historię zmian produktów (GET /products_logs): kto, kiedy i co zmienił.
        Tylko odczyt."""
        applied = resolve_limit(limit, max_n)
        data = await client.get_list(
            "/products_logs",
            params={
                "offset": offset,
                "limit": applied,
                "products": product_ids,
                "date_from": date_from,
                "date_to": date_to,
                "operation_tag": operation_tag,
                "has_operation_tag": has_operation_tag,
                "sort": sort,
            },
        )
        return paginated(data, offset=offset, limit=applied, requested=limit, maximum=max_n)

    @reg.write(
        description=(
            "[ZAPIS] Tworzy NOWY produkt w Sellasist (POST /products). Produkt powstaje od razu "
            "na koncie produkcyjnym i – zależnie od ustawień integracji – może trafić do "
            "podpiętych sklepów/marketplace'ów. Narzędzie nie sprawdza duplikatów: najpierw "
            "wyszukaj produkt po EAN/symbolu (list_products). Każde wywołanie tworzy kolejny "
            "produkt – nie ponawiaj go po niejasnym błędzie bez sprawdzenia.\n\n"
            f"Najważniejsze pola `data`:\n{PRODUCT_FIELDS_DOC}"
        )
    )
    async def create_product(
        data: Annotated[dict[str, Any], Field(description="Dane nowego produktu (patrz opis narzędzia).")],
    ) -> Any:
        return await client.post("/products", json=require_data(data))

    @reg.write(
        idempotent=True,
        description=(
            "[ZAPIS] Aktualizuje istniejący produkt (PUT /products/{product_id}). Przekazane pola "
            "nadpisują obecne wartości na koncie produkcyjnym – wysyłaj tylko pola, które "
            "zmieniasz. Zmiana ceny lub stanu może zostać zsynchronizowana do podpiętych sklepów "
            "i ofert.\n\n"
            "categories_replacement_mode / images_replacement_mode: 0 = dopisz do istniejących, "
            "1 = ZASTĄP całą listę (kategorie/zdjęcia spoza `data` zostaną odpięte). "
            "Brak = zachowanie domyślne API.\n\n"
            f"Pola `data`:\n{PRODUCT_FIELDS_DOC}\n{PRODUCT_UPDATE_EXTRA_DOC}"
        ),
    )
    async def update_product(
        product_id: ProductId,
        data: Annotated[dict[str, Any], Field(description="Pola do zmiany.")],
        categories_replacement_mode: Annotated[
            Literal[0, 1] | None, Field(description="0 = dopisz kategorie, 1 = zastąp wszystkie.")
        ] = None,
        images_replacement_mode: Annotated[
            Literal[0, 1] | None, Field(description="0 = dopisz zdjęcia, 1 = zastąp całą galerię.")
        ] = None,
    ) -> Any:
        return await client.put(
            f"/products/{product_id}",
            json=require_data(data),
            params=drop_none(
                categories_replacement_mode=categories_replacement_mode,
                images_replacement_mode=images_replacement_mode,
            ),
        )

    @reg.write(
        idempotent=True,
        description=(
            f"[ZAPIS – MASOWY] Aktualizuje wiele produktów i wariantów jednym żądaniem "
            f"(PUT /products_bulk). Maksymalnie {max_n} pozycji na wywołanie – dłuższa lista jest "
            "ODRZUCANA w całości i nic nie zostaje wysłane. Zmiany od razu trafiają na konto "
            "produkcyjne i mogą zostać zsynchronizowane do sklepów/ofert.\n\n"
            "Każda pozycja musi wskazywać cel: `product_id` (produkt) albo `variant_id` (wariant). "
            "Pozostałe pola pozycji: title, ean, location, price, price_promo, promotion (0/1), "
            "vat, quantity, volume, availability_id, "
            "storages [{storage_id, quantity, rack_id, shelf_id}], "
            "pricesfieldsvalues [{pricesfield_id, value, currency}], "
            "additional_fields [{field_id, field_value}] (tylko w pozycji produktu – podane pola "
            "są nadpisywane, pozostałe zostają). Gdy pola dodatkowego nie da się zapisać, reszta "
            "pozycji i tak się zapisuje, a problem wraca w `warnings` – sprawdź je w odpowiedzi."
        ),
    )
    async def bulk_update_products(
        items: Annotated[
            list[dict[str, Any]],
            Field(description=f"Pozycje do aktualizacji (maks. {max_n})."),
        ],
    ) -> Any:
        ensure_batch_size(items, max_n, "pozycji produktów")
        for index, item in enumerate(items):
            if not item.get("product_id") and not item.get("variant_id"):
                raise ToolError(
                    f"Pozycja nr {index + 1} nie ma `product_id` ani `variant_id` – nie wiadomo, "
                    "co zaktualizować. Nic nie zostało wysłane."
                )
        return await client.put("/products_bulk", json=items)

    @reg.write(
        idempotent=True,
        description=(
            "[ZAPIS] Przypina parametr (cechę) do produktu (POST /products_qualities/{product_id}). "
            "Bez `property_ids` przypina WSZYSTKIE wartości parametru, z listą – tylko wskazane. "
            "ID parametrów: list_qualities, ID wartości: list_quality_values."
        ),
    )
    async def assign_quality_to_product(
        product_id: ProductId,
        quality_id: Annotated[int, Field(ge=1, description="ID parametru (list_qualities).")],
        property_ids: Annotated[
            list[int] | None,
            Field(description="ID wartości parametru do przypięcia. Brak = wszystkie wartości."),
        ] = None,
    ) -> Any:
        body = drop_none(quality_id=quality_id, properties_id=property_ids)
        return await client.post(f"/products_qualities/{product_id}", json=body)

    @reg.delete(
        description=(
            "[USUWANIE] Odpina parametr (cechę) lub jego wybrane wartości od produktu "
            "(DELETE /products_qualities/{product_id}). Bez `property_ids` odpina WSZYSTKIE "
            "wartości tego parametru od produktu. Sam parametr nie jest usuwany ze słownika."
        )
    )
    async def unassign_quality_from_product(
        product_id: ProductId,
        quality_id: Annotated[int, Field(ge=1, description="ID parametru.")],
        property_ids: Annotated[
            list[int] | None,
            Field(description="ID wartości do odpięcia. Brak = wszystkie wartości parametru."),
        ] = None,
    ) -> Any:
        body = drop_none(quality_id=quality_id, properties_id=property_ids)
        return await client.delete(f"/products_qualities/{product_id}", json=body)
