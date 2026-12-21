"""Atrybuty produktów: grupy atrybutów, atrybuty, właściwości atrybutów."""

from ..client import SellasistClient
from ._base import Registrar, Resource, register_crud

ATTRIBUTES_EXPLAINED = (
    " Struktura: grupa atrybutów (przypisywana do produktu polem attributes_group_id) → "
    "atrybut (np. 'Materiał') → właściwość atrybutu (np. 'bawełna')."
)


def register(reg: Registrar, client: SellasistClient) -> None:
    register_crud(
        reg,
        client,
        Resource(
            path="/attributes_groups",
            singular="attribute_group",
            plural="attribute_groups",
            acc="grupę atrybutów",
            gen="grupy atrybutów",
            gen_pl="grup atrybutów",
            fields_doc="- name – nazwa grupy",
            list_note=ATTRIBUTES_EXPLAINED,
            delete_note=" Sprawdź wcześniej, czy grupa nie jest przypisana do produktów (attributes_group_id).",
        ),
    )
    register_crud(
        reg,
        client,
        Resource(
            path="/attributes",
            singular="attribute",
            plural="attributes",
            acc="atrybut",
            gen="atrybutu",
            gen_pl="atrybutów",
            fields_doc=(
                "- group_id – ID grupy atrybutów (tylko przy tworzeniu)\n- name – nazwa atrybutu"
            ),
            list_note=ATTRIBUTES_EXPLAINED,
        ),
    )
    register_crud(
        reg,
        client,
        Resource(
            path="/attributes_properties",
            singular="attribute_property",
            plural="attribute_properties",
            acc="właściwość atrybutu",
            gen="właściwości atrybutu",
            gen_pl="właściwości atrybutów",
            fields_doc=(
                "- attribute_id – ID atrybutu (tylko przy tworzeniu)\n- name – nazwa właściwości"
            ),
            list_note=ATTRIBUTES_EXPLAINED,
        ),
    )
