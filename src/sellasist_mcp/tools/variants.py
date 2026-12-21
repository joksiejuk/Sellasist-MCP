"""Warianty produktów oraz słowniki wariantów (grupy, warianty, właściwości)."""

from typing import Annotated, Any

from pydantic import Field

from ..client import SellasistClient
from ..limits import paginated, resolve_limit
from ._base import Offset, Registrar, Resource, register_crud, require_data

VARIANTS_EXPLAINED = (
    " Słownik wariantów: grupa wariantów (np. 'Odzież') → wariant (np. 'Rozmiar') → "
    "właściwość wariantu (np. 'XL'). Wariant produktu to konkretna kombinacja właściwości "
    "w danym produkcie (narzędzia *_product_variant*)."
)


def register(reg: Registrar, client: SellasistClient) -> None:
    max_n = reg.max_products
    VariantId = Annotated[int, Field(ge=1, description="ID wariantu produktu (product_variant_id).")]

    @reg.read()
    async def list_product_variants(
        offset: Offset = 0,
        limit: Annotated[
            int | None,
            Field(ge=1, description=f"Ile pozycji zwrócić. Domyślnie i maksymalnie {max_n}."),
        ] = None,
        ean: Annotated[str | None, Field(description="Kod EAN wariantu.")] = None,
        symbol: Annotated[str | None, Field(description="Symbol wariantu.")] = None,
        catalog_number: Annotated[str | None, Field(description="Numer katalogowy wariantu.")] = None,
        auction_id: Annotated[
            str | None, Field(description="ID oferty w zewnętrznym serwisie.")
        ] = None,
    ) -> dict[str, Any]:
        """Pobiera listę wariantów produktów (GET /products_variants), np. do odszukania wariantu
        po EAN. Tylko odczyt."""
        applied = resolve_limit(limit, max_n)
        data = await client.get_list(
            "/products_variants",
            params={
                "offset": offset,
                "limit": applied,
                "ean": ean,
                "symbol": symbol,
                "catalog_number": catalog_number,
                "auction_id": auction_id,
            },
        )
        return paginated(data, offset=offset, limit=applied, requested=limit, maximum=max_n)

    @reg.read()
    async def get_product_variant(product_variant_id: VariantId) -> Any:
        """Pobiera szczegóły wariantu produktu (GET /products_variants/{id}). Tylko odczyt."""
        return await client.get(f"/products_variants/{product_variant_id}")

    @reg.write(
        description=(
            "[ZAPIS] Dodaje NOWY wariant do istniejącego produktu (POST /products_variants). "
            "Każde wywołanie tworzy kolejny wariant na koncie produkcyjnym.\n\n"
            "Pola `data`: product_id (wymagany w praktyce), "
            "variants_properties [{variants_property_id}] – kombinacja właściwości "
            "(list_variant_properties), catalog, ean, price, price_promo, promotion (0/1), "
            "quantity, status (1/0), weight, pricesfieldsvalues [{pricesfield_id, value, currency}]."
            + VARIANTS_EXPLAINED
        )
    )
    async def create_product_variant(
        data: Annotated[dict[str, Any], Field(description="Dane nowego wariantu.")],
    ) -> Any:
        return await client.post("/products_variants", json=require_data(data))

    @reg.write(
        idempotent=True,
        description=(
            "[ZAPIS] Aktualizuje wariant produktu (PUT /products_variants/{id}). Przekazane pola "
            "nadpisują obecne wartości na koncie produkcyjnym; zmiana stanu/ceny może trafić "
            "do sklepów i ofert.\n\n"
            "Pola `data`: catalog, ean, symbol, quantity, status (1/0), promotion (0/1), "
            "pricesfieldsvalues [{id, pricesfield_id, value, currency}], "
            "external_shops_mappings [{shop_id, foreign_id}]. "
            "Ceny wariantów zmienisz też masowo przez bulk_update_products (variant_id)."
        ),
    )
    async def update_product_variant(
        product_variant_id: VariantId,
        data: Annotated[dict[str, Any], Field(description="Pola do zmiany.")],
    ) -> Any:
        return await client.put(f"/products_variants/{product_variant_id}", json=require_data(data))

    # Słowniki wariantów – API pozwala tylko na odczyt i tworzenie.
    register_crud(
        reg,
        client,
        Resource(
            path="/variants_groups",
            singular="variant_group",
            plural="variant_groups",
            acc="grupę wariantów",
            gen="grupy wariantów",
            gen_pl="grup wariantów",
            ops="lgc",
            fields_doc="- name – nazwa grupy",
            list_note=VARIANTS_EXPLAINED,
        ),
    )
    register_crud(
        reg,
        client,
        Resource(
            path="/variants",
            singular="variant",
            plural="variants",
            acc="wariant w słowniku (np. 'Rozmiar')",
            gen="wariantu ze słownika",
            gen_pl="wariantów ze słownika (np. 'Rozmiar', 'Kolor')",
            ops="lgc",
            fields_doc="- group_id – ID grupy wariantów\n- name – nazwa wariantu",
            list_note=VARIANTS_EXPLAINED,
        ),
    )
    register_crud(
        reg,
        client,
        Resource(
            path="/variants_properties",
            singular="variant_property",
            plural="variant_properties",
            acc="właściwość wariantu (np. 'XL')",
            gen="właściwości wariantu",
            gen_pl="właściwości wariantów (np. 'XL', 'czerwony')",
            ops="lgc",
            fields_doc="- variant_id – ID wariantu ze słownika\n- name – nazwa właściwości",
            list_note=VARIANTS_EXPLAINED,
        ),
    )
