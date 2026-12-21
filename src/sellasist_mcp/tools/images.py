"""Obrazy produktów."""

import base64
import binascii
from pathlib import Path
from typing import Annotated, Any

from fastmcp.exceptions import ToolError
from pydantic import Field

from ..client import SellasistClient
from ._base import Registrar, drop_none

_ALLOWED_SUFFIXES = {".png", ".jpg", ".jpeg"}
_MAX_IMAGE_BYTES = 10 * 1024 * 1024

ImageId = Annotated[int, Field(ge=1, description="ID obrazu (z list_product_images).")]


def _load_image(image_base64: str | None, image_path: str | None) -> str:
    if bool(image_base64) == bool(image_path):
        raise ToolError("Podaj dokładnie jedno: `image_base64` albo `image_path`.")

    if image_path:
        path = Path(image_path).expanduser()
        if path.suffix.lower() not in _ALLOWED_SUFFIXES:
            raise ToolError("Obsługiwane są tylko pliki .png, .jpg i .jpeg.")
        if not path.is_file():
            raise ToolError(f"Nie znaleziono pliku: {path}")
        size = path.stat().st_size
        if size > _MAX_IMAGE_BYTES:
            raise ToolError(f"Plik ma {size / 1_048_576:.1f} MB – limit to 10 MB.")
        return base64.b64encode(path.read_bytes()).decode("ascii")

    assert image_base64 is not None
    content = image_base64.split(",", 1)[1] if image_base64.startswith("data:") else image_base64
    try:
        base64.b64decode(content, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ToolError("`image_base64` nie jest poprawnym ciągiem base64.") from exc
    return content


def register(reg: Registrar, client: SellasistClient) -> None:
    @reg.read()
    async def list_product_images(
        product_id: Annotated[int, Field(ge=1, description="ID produktu.")],
    ) -> Any:
        """Pobiera listę obrazów produktu (GET /images/{product_id}): ID, adresy URL, miniatury.
        Tylko odczyt."""
        return await client.get_list(f"/images/{product_id}")

    @reg.write(
        description=(
            "[ZAPIS] Dodaje NOWE zdjęcie do istniejącego produktu (POST /images). Zdjęcie od razu "
            "pojawia się w galerii produktu na koncie produkcyjnym; każde wywołanie dodaje "
            "kolejne zdjęcie. Podaj obraz jako `image_path` (lokalny plik .png/.jpg, maks. 10 MB) "
            "albo `image_base64`. Aby dodać zdjęcia z adresów URL, użyj update_product z polem "
            "`images`."
        )
    )
    async def add_product_image(
        product_id: Annotated[int, Field(ge=1, description="ID produktu.")],
        image_path: Annotated[
            str | None, Field(description="Ścieżka do lokalnego pliku PNG/JPG.")
        ] = None,
        image_base64: Annotated[
            str | None, Field(description="Obraz PNG/JPG zakodowany w base64.")
        ] = None,
        title: Annotated[str | None, Field(description="Tytuł obrazu.")] = None,
        alt: Annotated[str | None, Field(description="Tekst alternatywny.")] = None,
        order: Annotated[int | None, Field(ge=0, description="Pozycja w galerii.")] = None,
    ) -> Any:
        content = _load_image(image_base64, image_path)
        body = drop_none(product_id=product_id, image_content=content, title=title, alt=alt, order=order)
        return await client.post("/images", json=body)

    @reg.write(
        idempotent=True,
        description=(
            "[ZAPIS] Zmienia opis lub kolejność istniejącego zdjęcia (PUT /images/{image_id}): "
            "tytuł, tekst alternatywny, pozycję w galerii. Sam plik obrazu się nie zmienia."
        ),
    )
    async def update_product_image(
        image_id: ImageId,
        title: Annotated[str | None, Field(description="Nowy tytuł.")] = None,
        alt: Annotated[str | None, Field(description="Nowy tekst alternatywny.")] = None,
        order: Annotated[int | None, Field(ge=0, description="Nowa pozycja w galerii.")] = None,
    ) -> Any:
        body = drop_none(title=title, alt=alt, order=order)
        if not body:
            raise ToolError("Podaj przynajmniej jedno z pól: title, alt, order.")
        return await client.put(f"/images/{image_id}", json=body)

    @reg.delete(
        description=(
            "[USUWANIE – nieodwracalne] Trwale usuwa zdjęcie produktu (DELETE /images/{image_id}). "
            "Zdjęcie zniknie z galerii produktu; nie da się go przywrócić przez API."
        )
    )
    async def delete_product_image(image_id: ImageId) -> Any:
        return await client.delete(f"/images/{image_id}")
