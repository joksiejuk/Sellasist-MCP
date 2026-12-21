"""Wspólne elementy rejestracji narzędzi: adnotacje, oznaczenia zapisu, fabryka CRUD."""

import inspect
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from ..client import SellasistClient
from ..config import Settings

WRITE_PREFIX = "[ZAPIS"
DELETE_PREFIX = "[USUWANIE"

READ_ANNOTATIONS = {"readOnlyHint": True, "openWorldHint": True}
DELETE_ANNOTATIONS = {
    "readOnlyHint": False,
    "destructiveHint": True,
    "idempotentHint": True,
    "openWorldHint": True,
}


def _write_annotations(idempotent: bool) -> dict[str, bool]:
    return {
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": idempotent,
        "openWorldHint": True,
    }


Offset = Annotated[int, Field(ge=0, description="Ile pozycji pominąć (paginacja).")]
OptionalOffset = Annotated[
    int | None, Field(ge=0, description="Ile pozycji pominąć (paginacja). Brak = od początku.")
]
OptionalLimit = Annotated[
    int | None,
    Field(ge=1, description="Ile pozycji zwrócić. Brak = domyślna wartość API."),
]


class Registrar:
    """Rejestruje narzędzia w FastMCP z właściwymi adnotacjami i pilnuje oznaczeń zapisu.

    W trybie tylko do odczytu (SELLASIST_READ_ONLY=true) narzędzia zapisu i usuwania
    nie są rejestrowane wcale.
    """

    def __init__(self, mcp: FastMCP, settings: Settings):
        self.mcp = mcp
        self.settings = settings

    @property
    def max_products(self) -> int:
        return self.settings.max_products_per_call

    def read(self, *, name: str | None = None, description: str | None = None) -> Callable:
        def decorator(fn: Callable) -> Callable:
            self._register(fn, name, description, READ_ANNOTATIONS, {"read"}, prefix=None)
            return fn

        return decorator

    def write(
        self,
        *,
        name: str | None = None,
        description: str | None = None,
        idempotent: bool = False,
    ) -> Callable:
        def decorator(fn: Callable) -> Callable:
            if not self.settings.read_only:
                self._register(
                    fn, name, description, _write_annotations(idempotent), {"write"}, WRITE_PREFIX
                )
            return fn

        return decorator

    def delete(self, *, name: str | None = None, description: str | None = None) -> Callable:
        def decorator(fn: Callable) -> Callable:
            if not self.settings.read_only:
                self._register(
                    fn, name, description, DELETE_ANNOTATIONS, {"write", "delete"}, DELETE_PREFIX
                )
            return fn

        return decorator

    def _register(
        self,
        fn: Callable,
        name: str | None,
        description: str | None,
        annotations: dict[str, bool],
        tags: set[str],
        prefix: str | None,
    ) -> None:
        text = description if description is not None else inspect.getdoc(fn) or ""
        tool_name = name or fn.__name__
        if prefix and not text.startswith(prefix):
            raise RuntimeError(
                f"Opis narzędzia '{tool_name}' musi zaczynać się od '{prefix}' – "
                "narzędzia zmieniające dane muszą być jednoznacznie oznaczone."
            )
        self.mcp.tool(
            fn, name=tool_name, description=text, annotations=annotations, tags=tags
        )


def require_data(data: dict[str, Any]) -> dict[str, Any]:
    if not data:
        raise ToolError("Parametr `data` jest pusty – podaj przynajmniej jedno pole do zapisania.")
    return data


def drop_none(**values: Any) -> dict[str, Any]:
    return {k: v for k, v in values.items() if v is not None}


@dataclass(frozen=True)
class Resource:
    """Opis prostego zasobu REST obsługiwanego standardowym zestawem narzędzi.

    ops: l = lista, g = szczegóły, c = tworzenie, u = aktualizacja, d = usuwanie.
    Pola acc/gen/gen_pl to nazwy zasobu w bierniku, dopełniaczu i dopełniaczu l. mn.
    """

    path: str
    singular: str
    plural: str
    acc: str
    gen: str
    gen_pl: str
    fields_doc: str = ""
    ops: str = "lgcud"
    paginated: bool = True
    list_note: str = ""
    create_note: str = ""
    update_note: str = ""
    delete_note: str = ""


def register_crud(reg: Registrar, client: SellasistClient, res: Resource) -> None:
    item_path = res.path + "/{id}"
    fields = f"\n\nPola `data`:\n{res.fields_doc}" if res.fields_doc else ""
    id_field = Annotated[int, Field(ge=1, description=f"ID ({res.gen}).")]

    if "l" in res.ops:
        list_desc = f"Pobiera listę {res.gen_pl} (GET {res.path}). Tylko odczyt.{res.list_note}"
        if res.paginated:

            async def list_paginated(
                offset: OptionalOffset = None, limit: OptionalLimit = None
            ) -> Any:
                return await client.get_list(res.path, params={"offset": offset, "limit": limit})

            reg.read(name=f"list_{res.plural}", description=list_desc)(list_paginated)
        else:

            async def list_all() -> Any:
                return await client.get_list(res.path)

            reg.read(name=f"list_{res.plural}", description=list_desc)(list_all)

    if "g" in res.ops:

        async def get_one(id: id_field) -> Any:
            return await client.get(f"{res.path}/{id}")

        reg.read(
            name=f"get_{res.singular}",
            description=f"Pobiera szczegóły {res.gen} o podanym ID (GET {item_path}). Tylko odczyt.",
        )(get_one)

    if "c" in res.ops:

        async def create(
            data: Annotated[dict[str, Any], Field(description=f"Dane do utworzenia ({res.gen}).")],
        ) -> Any:
            return await client.post(res.path, json=require_data(data))

        reg.write(
            name=f"create_{res.singular}",
            description=(
                f"[ZAPIS] Tworzy {res.acc} w Sellasist (POST {res.path}). Zmiana od razu trafia "
                f"na konto produkcyjne.{res.create_note}{fields}"
            ),
        )(create)

    if "u" in res.ops:

        async def update(
            id: id_field,
            data: Annotated[
                dict[str, Any], Field(description="Pola do zmiany – wysyłaj tylko te, które zmieniasz.")
            ],
        ) -> Any:
            return await client.put(f"{res.path}/{id}", json=require_data(data))

        reg.write(
            name=f"update_{res.singular}",
            idempotent=True,
            description=(
                f"[ZAPIS] Aktualizuje {res.acc} o podanym ID (PUT {item_path}). Przekazane pola "
                f"nadpisują obecne wartości na koncie produkcyjnym.{res.update_note}{fields}"
            ),
        )(update)

    if "d" in res.ops:

        async def delete(id: id_field) -> Any:
            return await client.delete(f"{res.path}/{id}")

        reg.delete(
            name=f"delete_{res.singular}",
            description=(
                f"[USUWANIE – nieodwracalne] Trwale usuwa {res.acc} o podanym ID "
                f"(DELETE {item_path}). Tej operacji nie da się cofnąć przez API.{res.delete_note}"
            ),
        )(delete)
