"""Dane pomocnicze dla produktów: stawki VAT, opcje, hurtownie, GPSR."""

from typing import Annotated, Any, Literal

from pydantic import Field

from ..client import SellasistClient
from ._base import Registrar, Resource, register_crud

GPSR_PERSON_FIELDS = """\
- name, own_name – nazwa i nazwa własna
- street, postal_code, city, country_code (np. 'PL')
- phone_number
- email lub form_url – wymagane jest jedno z nich"""

GPSR_PRODUCER_FIELDS = """\
- manufacturer_id – ID producenta (wymagane przy tworzeniu)
- name, trade_name – nazwa i nazwa handlowa
- street, postal_code, city, country_code (np. 'PL'), phone_number
- email lub form_url – wymagane jest jedno z nich"""


def register(reg: Registrar, client: SellasistClient) -> None:
    # --- Stawki VAT (tylko odczyt) ---------------------------------------------------------
    register_crud(
        reg,
        client,
        Resource(
            path="/vat_rates",
            singular="vat_rate",
            plural="vat_rates",
            acc="stawkę VAT",
            gen="stawki VAT",
            gen_pl="stawek VAT skonfigurowanych w systemie",
            ops="lg",
            paginated=False,
        ),
    )

    # --- Opcje produktów (API: tylko odczyt) -----------------------------------------------
    for path, singular, plural, gen, gen_pl in (
        ("/options_groups", "option_group", "option_groups", "grupy opcji", "grup opcji"),
        ("/options", "option", "options", "opcji", "opcji produktów"),
        (
            "/options_properties",
            "option_property",
            "option_properties",
            "właściwości opcji",
            "właściwości opcji",
        ),
    ):
        register_crud(
            reg,
            client,
            Resource(
                path=path,
                singular=singular,
                plural=plural,
                acc=gen,
                gen=gen,
                gen_pl=gen_pl,
                ops="lg",
            ),
        )

    @reg.read()
    async def list_suppliers() -> Any:
        """Pobiera listę aktywnych hurtowni (GET /suppliers) – ich ID (supplier_id) służą do
        ustawiania stanów hurtowni w produkcie (pole suppliers). Tylko odczyt."""
        return await client.get_list("/suppliers")

    # --- GPSR: osoby i producenci odpowiedzialni (API bez usuwania) -------------------------
    Sort = Annotated[Literal["asc", "desc"] | None, Field(description="Kierunek sortowania.")]
    Limit = Annotated[int, Field(ge=1, le=100, description="Ile pozycji (maks. 100 wg API).")]
    Off = Annotated[int, Field(ge=0, description="Ile pozycji pominąć.")]

    @reg.read()
    async def list_responsible_persons(offset: Off = 0, limit: Limit = 100, sort: Sort = None) -> Any:
        """Pobiera listę osób odpowiedzialnych GPSR (GET /responsiblepersons). Tylko odczyt."""
        return await client.get_list(
            "/responsiblepersons", params={"offset": offset, "limit": limit, "sort": sort}
        )

    @reg.read()
    async def list_responsible_producers(
        offset: Off = 0,
        limit: Limit = 100,
        sort: Sort = None,
        manufacturer_id: Annotated[int | None, Field(ge=1, description="ID producenta.")] = None,
    ) -> Any:
        """Pobiera listę producentów odpowiedzialnych GPSR (GET /responsibleproducers).
        Tylko odczyt."""
        return await client.get_list(
            "/responsibleproducers",
            params={
                "offset": offset,
                "limit": limit,
                "sort": sort,
                "manufacturer_id": manufacturer_id,
            },
        )

    register_crud(
        reg,
        client,
        Resource(
            path="/responsiblepersons",
            singular="responsible_person",
            plural="responsible_persons",
            acc="osobę odpowiedzialną GPSR",
            gen="osoby odpowiedzialnej GPSR",
            gen_pl="osób odpowiedzialnych GPSR",
            ops="gcu",
            fields_doc=GPSR_PERSON_FIELDS,
        ),
    )
    register_crud(
        reg,
        client,
        Resource(
            path="/responsibleproducers",
            singular="responsible_producer",
            plural="responsible_producers",
            acc="producenta odpowiedzialnego GPSR",
            gen="producenta odpowiedzialnego GPSR",
            gen_pl="producentów odpowiedzialnych GPSR",
            ops="gcu",
            fields_doc=GPSR_PRODUCER_FIELDS,
        ),
    )
