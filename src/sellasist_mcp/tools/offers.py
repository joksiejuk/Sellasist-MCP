"""Powiązania produktów/wariantów z ofertami w serwisach zewnętrznych (Allegro, sklepy itd.)."""

from typing import Annotated, Any

from fastmcp.exceptions import ToolError
from pydantic import Field

from ..client import SellasistClient
from ..limits import ensure_batch_size, paginated, resolve_limit
from ._base import Offset, Registrar, drop_none


def _check_link(item: dict[str, Any], label: str) -> None:
    account = item.get("external_account_id") or item.get("account_id")
    if not account or not item.get("external_offer_id"):
        raise ToolError(
            f"{label}: wymagane są external_account_id i external_offer_id. Nic nie zostało wysłane."
        )
    if not (item.get("product_id") or item.get("variant_id") or item.get("product_variant_id")):
        raise ToolError(f"{label}: podaj product_id lub variant_id. Nic nie zostało wysłane.")


def register(reg: Registrar, client: SellasistClient) -> None:
    max_n = reg.max_products

    @reg.read()
    async def list_external_accounts() -> Any:
        """Pobiera listę kont w serwisach zewnętrznych (GET /external_accounts) – ich ID
        (external_account_id) są potrzebne przy powiązaniach ofert. Tylko odczyt."""
        return await client.get_list("/external_accounts")

    @reg.read()
    async def list_product_offers(
        offset: Offset = 0,
        limit: Annotated[
            int | None,
            Field(ge=1, description=f"Ile pozycji zwrócić. Domyślnie i maksymalnie {max_n}."),
        ] = None,
        product_id: Annotated[int | None, Field(ge=1, description="ID produktu.")] = None,
        variant_id: Annotated[int | None, Field(ge=1, description="ID wariantu produktu.")] = None,
        external_account_id: Annotated[
            int | None, Field(ge=1, description="ID konta integracji (list_external_accounts).")
        ] = None,
        external_offer_id: Annotated[
            str | None, Field(description="Zewnętrzny numer oferty, np. aukcji Allegro.")
        ] = None,
        integration: Annotated[str | None, Field(description="Typ integracji.")] = None,
    ) -> dict[str, Any]:
        """Pobiera powiązania ofert zewnętrznych z produktami i wariantami (GET /products_offers).
        Tylko odczyt."""
        applied = resolve_limit(limit, max_n)
        data = await client.get_list(
            "/products_offers",
            params={
                "offset": offset,
                "limit": applied,
                "product_id": product_id,
                "variant_id": variant_id,
                "external_account_id": external_account_id,
                "external_offer_id": external_offer_id,
                "integration": integration,
            },
        )
        return paginated(data, offset=offset, limit=applied, requested=limit, maximum=max_n)

    @reg.write(
        description=(
            "[ZAPIS] Tworzy NOWE powiązanie oferty zewnętrznej (np. aukcji Allegro) z produktem "
            "lub wariantem Sellasist (POST /products_offers). Od tej chwili sprzedaż z tej oferty "
            "i synchronizacja stanów/cen będą dotyczyć wskazanego produktu. Jeśli oferta jest "
            "już powiązana, użyj relink_product_offers. Gdy podasz tylko variant_id, produkt "
            "zostanie uzupełniony automatycznie."
        )
    )
    async def link_product_offer(
        external_account_id: Annotated[
            int, Field(ge=1, description="ID konta integracji (list_external_accounts).")
        ],
        external_offer_id: Annotated[str, Field(min_length=1, description="Zewnętrzny numer oferty.")],
        product_id: Annotated[int | None, Field(ge=1, description="ID produktu.")] = None,
        variant_id: Annotated[int | None, Field(ge=1, description="ID wariantu.")] = None,
    ) -> Any:
        body = drop_none(
            external_account_id=external_account_id,
            external_offer_id=external_offer_id,
            product_id=product_id,
            variant_id=variant_id,
        )
        _check_link(body, "Powiązanie")
        return await client.post("/products_offers", json=body)

    @reg.write(
        idempotent=True,
        description=(
            f"[ZAPIS – MASOWY] Przepina istniejące oferty zewnętrzne pod inny produkt lub wariant "
            f"(PUT /products_offers). Maksymalnie {max_n} pozycji na wywołanie – dłuższa lista "
            "jest ODRZUCANA w całości i nic nie zostaje wysłane. Po przepięciu sprzedaż "
            "i synchronizacja stanów/cen tych ofert dotyczą NOWEGO produktu.\n\n"
            "Pozycja: external_account_id, external_offer_id (wymagane) oraz docelowy "
            "product_id lub variant_id."
        ),
    )
    async def relink_product_offers(
        items: Annotated[
            list[dict[str, Any]], Field(description=f"Oferty do przepięcia (maks. {max_n}).")
        ],
    ) -> Any:
        ensure_batch_size(items, max_n, "ofert")
        for index, item in enumerate(items):
            _check_link(item, f"Pozycja nr {index + 1}")
        return await client.put("/products_offers", json=items)
