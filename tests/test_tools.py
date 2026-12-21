import base64
import json

import httpx
import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from sellasist_mcp.server import create_server

from .conftest import API_KEY, make_settings

pytestmark = pytest.mark.anyio


# --- Rejestracja i opisy ------------------------------------------------------------------


async def test_write_tools_are_clearly_labelled(mcp_client):
    tools = await mcp_client.list_tools()
    assert tools
    for tool in tools:
        ann = tool.annotations
        if ann.read_only_hint:
            assert not tool.description.startswith("[ZAPIS"), tool.name
            continue
        assert tool.description.startswith(("[ZAPIS", "[USUWANIE")), tool.name
        if tool.description.startswith("[USUWANIE"):
            assert ann.destructive_hint is True, tool.name
        else:
            assert ann.destructive_hint is False, tool.name


async def test_read_only_mode_registers_no_write_tools():
    async with Client(create_server(make_settings(read_only=True))) as client:
        tools = await client.list_tools()
    names = {t.name for t in tools}
    assert "list_products" in names
    assert "update_product" not in names
    assert all(t.annotations.read_only_hint for t in tools)


async def test_bulk_tool_description_mentions_limit(mcp_client):
    tools = {t.name: t for t in await mcp_client.list_tools()}
    assert "Maksymalnie 3 pozycji" in tools["bulk_update_products"].description


# --- Odczyt i limit ------------------------------------------------------------------------


async def test_list_products_sends_api_key_and_caps_limit(api, mcp_client):
    route = api.get("/products").respond(json=[{"id": 1}, {"id": 2}, {"id": 3}])
    result = await mcp_client.call_tool("list_products", {"limit": 5000, "ean": "590"})

    request = route.calls.last.request
    assert request.headers["apiKey"] == API_KEY
    assert request.url.params["limit"] == "3"
    assert request.url.params["ean"] == "590"
    assert request.url.params["offset"] == "0"
    data = result.data
    assert data["count"] == 3
    assert data["next_offset"] == 3
    assert "5000" in data["note"]


async def test_list_products_truncates_when_api_ignores_limit(api, mcp_client):
    api.get("/products").respond(json=[{"id": i} for i in range(10)])
    result = await mcp_client.call_tool("list_products", {"limit": 2})
    assert result.data["count"] == 2
    assert "obcięty" in result.data["note"]


async def test_list_products_last_page(api, mcp_client):
    api.get("/products").respond(json=[{"id": 1}])
    result = await mcp_client.call_tool("list_products", {"offset": 6})
    assert result.data["next_offset"] is None
    assert "note" not in result.data


async def test_category_ids_are_joined(api, mcp_client):
    route = api.get("/products").respond(json=[])
    await mcp_client.call_tool("list_products", {"category_ids": [4, 7]})
    assert route.calls.last.request.url.params["category_id"] == "4,7"


async def test_list_product_sets_paginates_locally(api, mcp_client):
    api.get("/sets_bulk").respond(json=[{"id": i} for i in range(7)])
    result = await mcp_client.call_tool("list_product_sets", {"offset": 3})
    assert [i["id"] for i in result.data["items"]] == [3, 4, 5]
    assert result.data["total"] == 7
    assert result.data["next_offset"] == 6
    assert "note" not in result.data


async def test_list_product_sets_last_page(api, mcp_client):
    api.get("/sets_bulk").respond(json=[{"id": i} for i in range(6)])
    result = await mcp_client.call_tool("list_product_sets", {"offset": 3})
    assert result.data["count"] == 3
    assert result.data["next_offset"] is None


async def test_empty_list_404_returns_empty_result(api, mcp_client):
    api.get("/products_variants").respond(404, json={"message": "No records found"})
    result = await mcp_client.call_tool("list_product_variants", {})
    assert result.data["items"] == []
    assert result.data["next_offset"] is None


# --- Zapis masowy powyżej limitu jest odrzucany ---------------------------------------------


@pytest.mark.parametrize(
    ("tool", "args", "path"),
    [
        ("update_product_stock", {"items": [{"id": i, "quantity": 1} for i in range(4)]}, "/products_stock"),
        ("bulk_update_products", {"items": [{"product_id": i} for i in range(1, 5)]}, "/products_bulk"),
        ("bulk_update_product_sets", {"items": [{"id": i} for i in range(4)]}, "/sets_bulk"),
        (
            "relink_product_offers",
            {
                "items": [
                    {"external_account_id": 1, "external_offer_id": str(i), "product_id": 1}
                    for i in range(4)
                ]
            },
            "/products_offers",
        ),
    ],
)
async def test_bulk_writes_over_limit_are_rejected(api, mcp_client, tool, args, path):
    route = api.put(path).respond(json={"status": "ok"})
    with pytest.raises(ToolError, match="limit na jedno wywołanie to 3"):
        await mcp_client.call_tool(tool, args)
    assert not route.called


async def test_stock_update_within_limit(api, mcp_client):
    route = api.put("/products_stock").respond(json={"status": "ok"})
    items = [{"id": 1, "quantity": 5}, {"ean": "590", "quantity": 0}]
    await mcp_client.call_tool("update_product_stock", {"items": items})
    assert json.loads(route.calls.last.request.content) == {"products": items}


@pytest.mark.parametrize(
    "item", [{"quantity": 5}, {"id": 1}, {"id": 1, "quantity": "5"}, {"id": 1, "quantity": True}]
)
async def test_stock_update_validates_items(api, mcp_client, item):
    route = api.put("/products_stock").respond(json={})
    with pytest.raises(ToolError, match="Nic nie zostało wysłane"):
        await mcp_client.call_tool("update_product_stock", {"items": [item]})
    assert not route.called


async def test_bulk_update_requires_target(api, mcp_client):
    route = api.put("/products_bulk").respond(json={})
    with pytest.raises(ToolError, match="product_id"):
        await mcp_client.call_tool("bulk_update_products", {"items": [{"price": 10}]})
    assert not route.called


# --- Pojedyncze zapisy -------------------------------------------------------------------


async def test_update_product_passes_replacement_modes(api, mcp_client):
    route = api.put("/products/12").respond(json={"status": "ok"})
    await mcp_client.call_tool(
        "update_product",
        {"product_id": 12, "data": {"price": 9.99}, "images_replacement_mode": 1},
    )
    request = route.calls.last.request
    assert json.loads(request.content) == {"price": 9.99}
    assert request.url.params["images_replacement_mode"] == "1"
    assert "categories_replacement_mode" not in request.url.params


async def test_empty_data_is_rejected(api, mcp_client):
    route = api.post("/categories").respond(json={})
    with pytest.raises(ToolError, match="pusty"):
        await mcp_client.call_tool("create_category", {"data": {}})
    assert not route.called


async def test_unassign_quality_sends_body_with_delete(api, mcp_client):
    route = api.delete("/products_qualities/5").respond(json={"status": "ok"})
    await mcp_client.call_tool(
        "unassign_quality_from_product", {"product_id": 5, "quality_id": 2, "property_ids": [8]}
    )
    assert json.loads(route.calls.last.request.content) == {"quality_id": 2, "properties_id": [8]}


async def test_add_image_from_file(api, mcp_client, tmp_path):
    image = tmp_path / "foto.png"
    image.write_bytes(b"\x89PNG fake")
    route = api.post("/images").respond(json={"id": 77})
    await mcp_client.call_tool("add_product_image", {"product_id": 3, "image_path": str(image)})
    body = json.loads(route.calls.last.request.content)
    assert body["product_id"] == 3
    assert base64.b64decode(body["image_content"]) == b"\x89PNG fake"


async def test_add_image_rejects_other_files(api, mcp_client, tmp_path):
    other = tmp_path / "secret.txt"
    other.write_text("x")
    with pytest.raises(ToolError, match="png"):
        await mcp_client.call_tool("add_product_image", {"product_id": 3, "image_path": str(other)})


# --- Błędy API -----------------------------------------------------------------------------


async def test_api_error_is_readable_and_hides_key(api, mcp_client):
    api.get("/products/999").respond(
        404, json={"message": f"Not found (key {API_KEY})"}
    )
    with pytest.raises(ToolError) as excinfo:
        await mcp_client.call_tool("get_product", {"product_id": 999})
    message = str(excinfo.value)
    assert "404" in message
    assert "GET /products/999" in message
    assert API_KEY not in message


async def test_network_error(api, mcp_client):
    api.get("/products/1").mock(side_effect=httpx.ConnectError("boom"))
    with pytest.raises(ToolError, match="Nie udało się połączyć"):
        await mcp_client.call_tool("get_product", {"product_id": 1})
