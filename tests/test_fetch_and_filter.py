"""응답 해석과 노선 필터링 동작을 고정한다."""
import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.seoul_bus.api import async_fetch_station_items
from custom_components.seoul_bus.const import CONF_INCLUDE_BUSES, DOMAIN

from .conftest import API_URL, DECODED_KEY, STATION_ID, item_xml, make_entry, ok_xml


@pytest.mark.parametrize(
    ("body", "expected_count"),
    [("", 0), (item_xml("100100344", "7211"), 1)],
    ids=["msgBody_비어_있음", "itemList_한_건"],
)
async def test_msgBody가_비었거나_itemList가_한_건이어도_목록으로_돌려준다(hass, aioclient_mock, body, expected_count):
    # Given: msgBody가 비어 있거나 itemList가 한 건(dict)인 응답이 오고
    aioclient_mock.get(API_URL, text=ok_xml(body))
    session = async_get_clientsession(hass)

    # When: 조회하면
    items = await async_fetch_station_items(session, DECODED_KEY, STATION_ID)

    # Then: 항상 리스트로 받는다
    assert isinstance(items, list)
    assert len(items) == expected_count


async def test_include_buses는_노선_번호와_노선_ID_둘_다로_거른다(hass, aioclient_mock):
    # Given: 세 노선이 오고, 필터에 노선 번호 하나와 노선 ID 하나를 넣었을 때
    aioclient_mock.get(
        API_URL,
        text=ok_xml(
            item_xml("100100344", "7211") + item_xml("100100118", "753") + item_xml("111111111", "9999")
        ),
    )
    entry = make_entry(**{CONF_INCLUDE_BUSES: "7211, 100100118"})
    entry.add_to_hass(hass)

    # When: 통합을 설정해 첫 조회를 하면
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Then: 필터에 맞는 두 노선만 남는다
    coordinator = hass.data[DOMAIN][entry.entry_id]
    assert sorted(i["busRouteId"] for i in coordinator.data["items"]) == ["100100118", "100100344"]
