"""Katalog: kategorie, producenci, dodatkowe pola produktów."""

from typing import Annotated, Any

from pydantic import Field

from ..client import SellasistClient
from ._base import Registrar, Resource, register_crud

CATEGORY_FIELDS = """\
- languages [{language_id, title}] – nazwa w danym języku (polski: language_id = 2)
- parent – ID kategorii nadrzędnej (brak/0 = kategoria główna)
- status – 1 aktywna, 0 nieaktywna
- datacells [{datacell_id, language_id, text}] – dodatkowe opisy"""

MANUFACTURER_FIELDS = """\
- languages [{language_id, title, text, text_short, text_bottom, image, image_title, image_alt,
  meta_title, meta_description, meta_keywords, title_url}] – language_id i title wymagane
- list_style – 'default' | 'box' | 'box_small' | 'list'
- responsibleperson_id – osoba odpowiedzialna GPSR (list_responsible_persons)
- responsibleproducer {name, trade_name, country_code, street, postal_code, city,
  phone_number, email lub form_url} – producent odpowiedzialny GPSR"""

PRODUCT_FIELD_FIELDS = """\
- name – nazwa pola
- type – 'text' | 'number' | 'files' | 'option' | 'checkbox'
- values – lista wartości (tylko option i checkbox)
- option_type – 'one' | 'multiple' (tylko option)
- min, max – zakres (tylko number)
- file_type – 'image' | 'document' (tylko files)"""


def register(reg: Registrar, client: SellasistClient) -> None:
    register_crud(
        reg,
        client,
        Resource(
            path="/categories",
            singular="category",
            plural="categories",
            acc="kategorię",
            gen="kategorii",
            gen_pl="kategorii produktów",
            fields_doc=CATEGORY_FIELDS,
            delete_note=(
                " Przed usunięciem sprawdź, czy kategoria nie ma produktów "
                "(list_products z category_ids) ani podkategorii."
            ),
        ),
    )

    # Producenci: API nie udostępnia usuwania. Lista ma własny limit API (maks. 500).
    register_crud(
        reg,
        client,
        Resource(
            path="/manufacturers",
            singular="manufacturer",
            plural="manufacturers",
            acc="producenta",
            gen="producenta",
            gen_pl="producentów",
            ops="gcu",
            fields_doc=MANUFACTURER_FIELDS,
            update_note=(
                " Odpowiedź get_manufacturer można po modyfikacji wysłać z powrotem jako `data`."
            ),
        ),
    )

    @reg.read()
    async def list_manufacturers(
        offset: Annotated[int, Field(ge=0, description="Ile pozycji pominąć.")] = 0,
        limit: Annotated[
            int, Field(ge=1, le=500, description="Ile pozycji zwrócić (maks. 500 wg API).")
        ] = 100,
    ) -> Any:
        """Pobiera listę producentów (GET /manufacturers). Tylko odczyt.
        Do filtrowania produktów po producencie użyj list_products(manufacturer=<nazwa>)."""
        return await client.get_list("/manufacturers", params={"offset": offset, "limit": limit})

    register_crud(
        reg,
        client,
        Resource(
            path="/products_fields",
            singular="product_field",
            plural="product_fields",
            acc="dodatkowe pole produktu (definicję pola)",
            gen="dodatkowego pola produktu",
            gen_pl="dodatkowych pól produktów (definicji)",
            paginated=False,
            fields_doc=PRODUCT_FIELD_FIELDS,
            list_note=(
                " Wartości pól dla konkretnego produktu ustawiasz w update_product / "
                "bulk_update_products (additional_fields)."
            ),
            delete_note=" Pole zniknie z kartoteki produktów – zapisane w nim wartości mogą zostać utracone we wszystkich produktach.",
        ),
    )
