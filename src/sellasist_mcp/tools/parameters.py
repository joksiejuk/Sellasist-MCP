"""Parametry produktów (w API: qualities): parametry, grupy parametrów, wartości parametrów.

Przypinanie parametrów do produktów: assign_quality_to_product / unassign_quality_from_product
(moduł products).
"""

from typing import Annotated, Any

from pydantic import Field

from ..client import SellasistClient
from ._base import OptionalLimit, OptionalOffset, Registrar, Resource, register_crud, require_data

PARAMETERS_EXPLAINED = (
    " Parametr (cecha, np. 'Kolor') ma wartości (np. 'czerwony'); parametry przypina się do "
    "produktu narzędziem assign_quality_to_product."
)

QualityId = Annotated[int, Field(ge=1, description="ID parametru (quality_id).")]
ValueId = Annotated[int, Field(ge=1, description="ID wartości parametru.")]


def register(reg: Registrar, client: SellasistClient) -> None:
    # --- Parametry -------------------------------------------------------------------------
    register_crud(
        reg,
        client,
        Resource(
            path="/qualities",
            singular="quality",
            plural="qualities",
            acc="parametr produktów",
            gen="parametru",
            gen_pl="parametrów produktów (cech)",
            ops="lgcd",
            fields_doc=(
                "- name – nazwa (tekst albo obiekt wielojęzyczny); language_id – język, gdy name "
                "jest tekstem\n- properties [{name, order}] – opcjonalne wartości parametru"
            ),
            list_note=PARAMETERS_EXPLAINED,
            delete_note=" Usuwa parametr razem z jego wartościami; produkty, do których był przypięty, mogą go utracić.",
        ),
    )

    @reg.write(
        idempotent=True,
        description=(
            "[ZAPIS] Aktualizuje parametr i ZARZĄDZA jego wartościami (PUT /qualities/{id}).\n\n"
            "UWAGA: jeśli przekażesz `properties`, wartości parametru POMINIĘTE na tej liście "
            "zostaną USUNIĘTE (wg dokumentacji API). Aby tylko dodać wartość, użyj "
            "create_quality_value; aby zmienić nazwę, nie wysyłaj `properties`. Przed zmianą "
            "listy pobierz obecne wartości (get_quality) i przekaż je wszystkie.\n\n"
            "Pola `data`: name, language_id, properties [{id, name, order}] – id istniejącej "
            "wartości; id 0 lub brak = nowa wartość."
        ),
    )
    async def update_quality(
        id: QualityId,
        data: Annotated[dict[str, Any], Field(description="Pola do zmiany.")],
    ) -> Any:
        return await client.put(f"/qualities/{id}", json=require_data(data))

    # --- Grupy parametrów ------------------------------------------------------------------
    register_crud(
        reg,
        client,
        Resource(
            path="/qualitiesgroups",
            singular="quality_group",
            plural="quality_groups",
            acc="grupę parametrów",
            gen="grupy parametrów (wraz z parametrami i wartościami)",
            gen_pl="grup parametrów",
            fields_doc=(
                "- name – nazwa (zwykły tekst, wymagana przy tworzeniu)\n"
                "- order – kolejność (wymagana przy tworzeniu)\n- source, original_id – opcjonalne"
            ),
        ),
    )

    # --- Wartości parametrów (wymagają quality_id także przy odczycie i usuwaniu) -------------
    @reg.read()
    async def list_quality_values(
        quality_id: QualityId,
        offset: OptionalOffset = None,
        limit: OptionalLimit = None,
    ) -> Any:
        """Pobiera wartości wskazanego parametru (GET /qualitiesproperties). Tylko odczyt."""
        return await client.get_list(
            "/qualitiesproperties",
            params={"quality_id": quality_id, "offset": offset, "limit": limit},
        )

    @reg.read()
    async def get_quality_value(id: ValueId, quality_id: QualityId) -> Any:
        """Pobiera jedną wartość parametru (GET /qualitiesproperties/{id}). Tylko odczyt."""
        return await client.get(f"/qualitiesproperties/{id}", params={"quality_id": quality_id})

    @reg.write(
        description=(
            "[ZAPIS] Dodaje NOWĄ wartość do parametru (POST /qualitiesproperties), np. 'zielony' "
            "do parametru 'Kolor'. Istniejące wartości pozostają bez zmian."
        )
    )
    async def create_quality_value(
        quality_id: QualityId,
        name: Annotated[str, Field(min_length=1, description="Nazwa wartości.")],
        order: Annotated[int | None, Field(description="Kolejność wyświetlania.")] = None,
        language_id: Annotated[int | None, Field(description="ID języka nazwy.")] = None,
    ) -> Any:
        body = {"quality_id": quality_id, "name": name}
        if order is not None:
            body["order"] = order
        if language_id is not None:
            body["language_id"] = language_id
        return await client.post("/qualitiesproperties", json=body)

    @reg.write(
        idempotent=True,
        description=(
            "[ZAPIS] Zmienia nazwę lub kolejność wartości parametru (PUT /qualitiesproperties/{id}). "
            "Zmiana nazwy jest widoczna we wszystkich produktach, które mają tę wartość."
        ),
    )
    async def update_quality_value(
        id: ValueId,
        quality_id: QualityId,
        name: Annotated[str | None, Field(description="Nowa nazwa.")] = None,
        order: Annotated[int | None, Field(description="Nowa kolejność.")] = None,
        language_id: Annotated[int | None, Field(description="ID języka nazwy.")] = None,
    ) -> Any:
        body: dict[str, Any] = {"quality_id": quality_id}
        for key, value in (("name", name), ("order", order), ("language_id", language_id)):
            if value is not None:
                body[key] = value
        require_data({k: v for k, v in body.items() if k != "quality_id"})
        return await client.put(f"/qualitiesproperties/{id}", json=body)

    @reg.delete(
        description=(
            "[USUWANIE – nieodwracalne] Trwale usuwa wartość parametru "
            "(DELETE /qualitiesproperties/{id}). Produkty, do których była przypięta, mogą ją "
            "utracić."
        )
    )
    async def delete_quality_value(id: ValueId, quality_id: QualityId) -> Any:
        return await client.delete(f"/qualitiesproperties/{id}", params={"quality_id": quality_id})
