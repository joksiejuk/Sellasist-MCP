import asyncio
import json

import httpx
import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from sellasist_mcp.server import create_server
from sellasist_mcp.tools import quality_assignments

from .conftest import API_KEY, make_settings

pytestmark = pytest.mark.anyio

PATH = r"/products_qualities/(?P<pid>\d+)$"
NOTHING_SENT = "Nic nie zostało wysłane."


@pytest.fixture
def delays(monkeypatch):
    """Zamiast czekać między ponowieniami zapisuje żądane przerwy."""
    recorded: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        recorded.append(seconds)

    monkeypatch.setattr(quality_assignments, "_sleep", fake_sleep)
    return recorded


@pytest.fixture
async def big_client():
    """Klient z limitem 10, gdy test potrzebuje więcej par niż domyślne 3."""
    async with Client(create_server(make_settings(max_products_per_call=10))) as client:
        yield client


def bodies_by_product(route) -> dict[int, dict]:
    return {
        int(call.request.url.path.rsplit("/", 1)[1]): json.loads(call.request.content)
        for call in route.calls
    }


async def call(client, items):
    return (await client.call_tool("bulk_assign_qualities", {"items": items})).data


# --- Rozwinięcie i treść żądań -----------------------------------------------------------


async def test_expands_items_and_sends_expected_bodies(api, mcp_client, delays):
    route = api.post(path__regex=PATH).respond(json={"status": "ok"})
    result = await call(
        mcp_client,
        [
            {"product_ids": [11, 12], "quality_id": 5, "property_ids": [7, 8]},
            {"product_ids": [13], "quality_id": 6, "property_ids": [9]},
        ],
    )

    assert bodies_by_product(route) == {
        11: {"quality_id": 5, "properties_id": [7, 8]},
        12: {"quality_id": 5, "properties_id": [7, 8]},
        13: {"quality_id": 6, "properties_id": [9]},
    }
    assert result == {"requested": 3, "succeeded": 3, "failed": [], "uncertain": [], "not_sent": []}
    assert delays == []


async def test_same_product_with_different_qualities_is_allowed(api, mcp_client, delays):
    route = api.post(path__regex=PATH).respond(json={})
    result = await call(
        mcp_client,
        [
            {"product_ids": [11], "quality_id": 5, "property_ids": [7]},
            {"product_ids": [11], "quality_id": 6, "property_ids": [9]},
        ],
    )
    assert result["succeeded"] == 2
    assert route.call_count == 2


# --- Walidacja przed wysłaniem ------------------------------------------------------------


async def test_limit_is_counted_after_expansion(api, mcp_client):
    route = api.post(path__regex=PATH).respond(json={})
    items = [
        {"product_ids": [1, 2], "quality_id": 5, "property_ids": [7]},
        {"product_ids": [3, 4], "quality_id": 5, "property_ids": [7]},
    ]  # 2 pozycje, ale 4 pary > limit 3
    with pytest.raises(ToolError, match="przekazano 4 par.*limit na jedno wywołanie to 3"):
        await call(mcp_client, items)
    assert not route.called


async def test_empty_property_ids_is_rejected(api, mcp_client):
    route = api.post(path__regex=PATH).respond(json={})
    items = [
        {"product_ids": [1], "quality_id": 5, "property_ids": [7]},
        {"product_ids": [2], "quality_id": 5, "property_ids": []},
    ]
    with pytest.raises(ToolError) as excinfo:
        await call(mcp_client, items)
    message = str(excinfo.value)
    assert "Pozycja nr 2" in message
    assert "property_ids" in message
    assert message.endswith(NOTHING_SENT)
    assert not route.called


@pytest.mark.parametrize(
    ("item", "field"),
    [
        ({"quality_id": 5, "property_ids": [7]}, "product_ids"),
        ({"product_ids": [], "quality_id": 5, "property_ids": [7]}, "product_ids"),
        ({"product_ids": [0], "quality_id": 5, "property_ids": [7]}, "product_ids"),
        ({"product_ids": [True], "quality_id": 5, "property_ids": [7]}, "product_ids"),
        ({"product_ids": ["12"], "quality_id": 5, "property_ids": [7]}, "product_ids"),
        ({"product_ids": [1], "property_ids": [7]}, "quality_id"),
        ({"product_ids": [1], "quality_id": -3, "property_ids": [7]}, "quality_id"),
        ({"product_ids": [1], "quality_id": 5}, "property_ids"),
        ({"product_ids": [1], "quality_id": 5, "property_ids": [7, 0]}, "property_ids"),
    ],
)
async def test_invalid_items_are_rejected(api, mcp_client, item, field):
    route = api.post(path__regex=PATH).respond(json={})
    with pytest.raises(ToolError) as excinfo:
        await call(mcp_client, [item])
    message = str(excinfo.value)
    assert "Pozycja nr 1" in message
    assert field in message
    assert message.endswith(NOTHING_SENT)
    assert not route.called


async def test_empty_items_is_rejected(api, mcp_client):
    route = api.post(path__regex=PATH).respond(json={})
    with pytest.raises(ToolError, match=NOTHING_SENT):
        await call(mcp_client, [])
    assert not route.called


async def test_duplicate_pair_across_items_is_rejected(api, mcp_client):
    route = api.post(path__regex=PATH).respond(json={})
    items = [
        {"product_ids": [1], "quality_id": 5, "property_ids": [7]},
        {"product_ids": [2, 1], "quality_id": 5, "property_ids": [8]},
    ]
    with pytest.raises(ToolError) as excinfo:
        await call(mcp_client, items)
    message = str(excinfo.value)
    assert "Pozycja nr 2" in message
    assert "produkt 1 + parametr 5" in message
    assert "pozycji nr 1" in message
    assert message.endswith(NOTHING_SENT)
    assert not route.called


async def test_duplicate_product_within_item_is_rejected(api, mcp_client):
    route = api.post(path__regex=PATH).respond(json={})
    with pytest.raises(ToolError, match="w tej samej pozycji"):
        await call(mcp_client, [{"product_ids": [1, 1], "quality_id": 5, "property_ids": [7]}])
    assert not route.called


# --- Wysyłanie ---------------------------------------------------------------------------


async def test_partial_failure_does_not_stop_other_pairs(api, mcp_client, delays):
    def respond(request, pid):
        if pid == "12":
            return httpx.Response(422, json={"message": "Nieprawidłowa wartość"})
        return httpx.Response(200, json={})

    route = api.post(path__regex=PATH).mock(side_effect=respond)
    result = await call(
        mcp_client, [{"product_ids": [11, 12, 13], "quality_id": 5, "property_ids": [7]}]
    )

    assert route.call_count == 3
    assert result["requested"] == 3
    assert result["succeeded"] == 2
    assert [(f["product_id"], f["quality_id"]) for f in result["failed"]] == [(12, 5)]
    assert "422" in result["failed"][0]["error"]
    assert result["uncertain"] == [] and result["not_sent"] == []


async def test_retries_after_429_respecting_retry_after(api, mcp_client, delays):
    route = api.post(path__regex=PATH).mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "5"}, json={"message": "Too many"}),
            httpx.Response(429, json={"message": "Too many"}),
            httpx.Response(200, json={}),
        ]
    )
    result = await call(mcp_client, [{"product_ids": [11], "quality_id": 5, "property_ids": [7]}])

    assert route.call_count == 3
    assert result["succeeded"] == 1 and result["failed"] == []
    # Pierwsza przerwa z Retry-After (5 s > 1 s), druga z rosnącego opóźnienia (2 s).
    assert delays == [5.0, 2.0]


async def test_gives_up_after_repeated_429(api, mcp_client, delays):
    route = api.post(path__regex=PATH).respond(429, json={"message": "Too many"})
    result = await call(mcp_client, [{"product_ids": [11], "quality_id": 5, "property_ids": [7]}])

    assert route.call_count == quality_assignments.MAX_RETRIES_429 + 1
    assert delays == [1.0, 2.0, 4.0, 8.0]
    assert result["succeeded"] == 0
    assert "429" in result["failed"][0]["error"]


async def test_timeout_is_uncertain_and_not_retried(api, mcp_client, delays):
    def respond(request, pid):
        if pid == "11":
            raise httpx.ReadTimeout("timed out")
        return httpx.Response(200, json={})

    route = api.post(path__regex=PATH).mock(side_effect=respond)
    result = await call(mcp_client, [{"product_ids": [11, 12], "quality_id": 5, "property_ids": [7]}])

    assert route.call_count == 2  # 11 tylko raz, bez ponowienia
    assert delays == []
    assert result["succeeded"] == 1
    assert [(u["product_id"], u["quality_id"]) for u in result["uncertain"]] == [(11, 5)]
    assert "get_product" in result["uncertain"][0]["error"]
    assert result["failed"] == []


async def test_connect_error_is_failed_not_uncertain(api, mcp_client, delays):
    api.post(path__regex=PATH).mock(side_effect=httpx.ConnectError("no route"))
    result = await call(mcp_client, [{"product_ids": [11], "quality_id": 5, "property_ids": [7]}])
    assert result["uncertain"] == []
    assert result["failed"][0]["product_id"] == 11


async def test_stops_after_401_and_reports_rest_as_not_sent(api, big_client, delays):
    async def respond(request, pid):
        if pid == "1":
            await asyncio.sleep(0)  # druga para zdąży wystartować
            return httpx.Response(401, json={"message": f"Unauthorized, key={API_KEY}"})
        await asyncio.sleep(0.01)  # odpowiedź dla pary w drodze przychodzi po 401
        return httpx.Response(200, json={})

    route = api.post(path__regex=PATH).mock(side_effect=respond)
    result = await call(
        big_client, [{"product_ids": [1, 2, 3, 4, 5], "quality_id": 5, "property_ids": [7]}]
    )

    # Para 2 była już w drodze (2 równoległe żądania), kolejne nie zostały wysłane.
    assert route.call_count == 2
    assert result["requested"] == 5
    assert result["succeeded"] == 1
    assert [f["product_id"] for f in result["failed"]] == [1]
    assert "401" in result["failed"][0]["error"]
    assert [n["product_id"] for n in result["not_sent"]] == [3, 4, 5]
    assert API_KEY not in json.dumps(result)


async def test_403_also_stops_sending(api, big_client, delays):
    route = api.post(path__regex=PATH).respond(403, json={"message": "Forbidden"})
    result = await call(big_client, [{"product_ids": [1, 2, 3, 4], "quality_id": 5, "property_ids": [7]}])

    sent = {int(c.request.url.path.rsplit("/", 1)[1]) for c in route.calls}
    assert 1 <= len(sent) <= 2  # najwyżej pary, które były już w drodze
    assert {f["product_id"] for f in result["failed"]} == sent
    assert {n["product_id"] for n in result["not_sent"]} == {1, 2, 3, 4} - sent
    assert result["succeeded"] == 0


async def test_at_most_two_requests_in_flight(api, big_client, delays):
    in_flight = 0
    peak = 0

    async def respond(request, pid):
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.01)
        in_flight -= 1
        return httpx.Response(200, json={})

    api.post(path__regex=PATH).mock(side_effect=respond)
    result = await call(
        big_client, [{"product_ids": list(range(1, 11)), "quality_id": 5, "property_ids": [7]}]
    )
    assert result["succeeded"] == 10
    assert peak == quality_assignments.MAX_CONCURRENCY == 2


# --- Rejestracja --------------------------------------------------------------------------


async def test_registered_as_bulk_write(mcp_client):
    tools = {t.name: t for t in await mcp_client.list_tools()}
    tool = tools["bulk_assign_qualities"]
    assert tool.description.startswith("[ZAPIS – MASOWY]")
    assert "POST /products_qualities/{product_id}" in tool.description
    assert "Maksymalnie 3 par" in tool.description
    assert tool.annotations.read_only_hint is False
    assert tool.annotations.idempotent_hint is True
    assert tool.annotations.destructive_hint is False


async def test_disabled_in_read_only_mode():
    async with Client(create_server(make_settings(read_only=True))) as client:
        names = {t.name for t in await client.list_tools()}
    assert "bulk_assign_qualities" not in names
    assert "list_products" in names


# --- Retry-After ---------------------------------------------------------------------------


def test_parse_retry_after():
    from datetime import datetime, timedelta, timezone
    from email.utils import format_datetime

    from sellasist_mcp.client import _parse_retry_after

    assert _parse_retry_after("7") == 7.0
    assert _parse_retry_after(None) is None
    assert _parse_retry_after("nonsense") is None
    in_ten = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=10), usegmt=True)
    assert 8 <= _parse_retry_after(in_ten) <= 10
    past = format_datetime(datetime.now(timezone.utc) - timedelta(seconds=30), usegmt=True)
    assert _parse_retry_after(past) == 0.0
