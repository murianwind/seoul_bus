"""필터 없이 쓸 때 새로 보이는 노선의 센서를 실행 중에 추가하는 동작을 고정한다 (#5)."""
from homeassistant.helpers import entity_registry as er

from custom_components.seoul_bus.const import CONF_INCLUDE_BUSES, DOMAIN

from .conftest import API_URL, STATION_ID, item_xml, make_entry, ok_xml, result_xml


def _bus_unique_ids(hass, entry):
    return sorted(
        e.unique_id
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if e.unique_id.endswith("_bus_sensor")
    )


async def _setup(hass, aioclient_mock, first_body):
    aioclient_mock.get(API_URL, text=first_body)
    entry = make_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, hass.data[DOMAIN][entry.entry_id]


async def _refresh_with(hass, aioclient_mock, coordinator, body):
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL, text=body)
    coordinator.api_enabled = True
    await coordinator.async_refresh()
    await hass.async_block_till_done()


async def test_실행_중_새_노선이_보이면_그_노선_센서를_추가한다(hass, aioclient_mock):
    # Given: 필터 없이 한 노선으로 설정이 끝났고
    entry, coordinator = await _setup(hass, aioclient_mock, ok_xml(item_xml("100100344", "7211")))

    # When: 다음 갱신에서 새 노선이 함께 오면
    await _refresh_with(
        hass, aioclient_mock, coordinator,
        ok_xml(item_xml("100100344", "7211") + item_xml("100100118", "753", "5분후[3번째 전]")),
    )

    # Then: 새 노선 센서가 생기고 도착 정보를 보여준다
    state = hass.states.get(f"sensor.{DOMAIN}_{STATION_ID}_100100118")
    assert state is not None
    assert state.state == "5분후[3번째 전]"
    assert state.name == "753 (불광역)"


async def test_첫_응답이_비었어도_나중에_노선이_오면_센서를_만든다(hass, aioclient_mock):
    # Given: 필터 없이 운행 종료(8)로 빈 목록이 와서 버스 센서 없이 설정됐고
    entry, coordinator = await _setup(hass, aioclient_mock, result_xml("8", "운행 종료"))
    assert _bus_unique_ids(hass, entry) == []

    # When: 다음 갱신에서 노선이 오면
    await _refresh_with(hass, aioclient_mock, coordinator, ok_xml(item_xml("100100344", "7211")))

    # Then: 그 노선 센서가 만들어진다
    assert _bus_unique_ids(hass, entry) == [f"{DOMAIN}_{STATION_ID}_100100344_bus_sensor"]


async def test_같은_노선이_계속_와도_센서를_한_번만_만든다(hass, aioclient_mock):
    # Given: 필터 없이 한 노선으로 설정이 끝났고
    entry, coordinator = await _setup(hass, aioclient_mock, ok_xml(item_xml("100100344", "7211")))

    # When: 같은 노선이 두 번 더 오면
    for _ in range(2):
        await _refresh_with(hass, aioclient_mock, coordinator, ok_xml(item_xml("100100344", "7211")))

    # Then: 버스 센서는 하나뿐이다
    assert _bus_unique_ids(hass, entry) == [f"{DOMAIN}_{STATION_ID}_100100344_bus_sensor"]


async def test_노선_ID가_빈_항목으로는_센서를_만들지_않는다(hass, aioclient_mock):
    # Given / When: 노선 ID가 빈 항목이 섞인 응답으로 설정하고 다시 갱신해도
    entry, coordinator = await _setup(
        hass, aioclient_mock, ok_xml(item_xml("", "유령") + item_xml("100100344", "7211"))
    )
    await _refresh_with(
        hass, aioclient_mock, coordinator, ok_xml(item_xml("", "유령") + item_xml("100100344", "7211"))
    )

    # Then: 실제 노선 하나만 센서가 있다
    assert _bus_unique_ids(hass, entry) == [f"{DOMAIN}_{STATION_ID}_100100344_bus_sensor"]


async def test_설정을_내린_뒤에는_새_노선이_와도_센서를_추가하지_않는다(hass, aioclient_mock):
    # Given: 필터 없이 설정했다가 내렸으면
    entry, coordinator = await _setup(hass, aioclient_mock, ok_xml(item_xml("100100344", "7211")))
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    # When: 코디네이터가 새 노선 데이터를 알려도
    coordinator.async_set_updated_data({"status": "active", "items": [{"busRouteId": "100100118", "rtNm": "753"}]})
    await hass.async_block_till_done()

    # Then: 코디네이터에 남은 리스너가 없고, 새 센서도 생기지 않는다
    assert not coordinator._listeners
    assert f"{DOMAIN}_{STATION_ID}_100100118_bus_sensor" not in _bus_unique_ids(hass, entry)


async def test_실행_중_빠졌던_노선이_다시_오면_같은_센서를_그대로_쓴다(hass, aioclient_mock):
    # Given: 필터 없이 두 노선으로 설정이 끝났고
    entry, coordinator = await _setup(
        hass, aioclient_mock, ok_xml(item_xml("100100344", "7211") + item_xml("100100118", "753"))
    )
    entity_id = f"sensor.{DOMAIN}_{STATION_ID}_100100118"

    # When: 다음 갱신에 한 노선만 오면
    await _refresh_with(hass, aioclient_mock, coordinator, ok_xml(item_xml("100100344", "7211")))

    # Then: 빠진 노선 센서는 지워지지 않고 '정보 없음'이다
    assert hass.states.get(entity_id).state == "정보 없음"

    # When: 그 노선이 다시 오면
    await _refresh_with(
        hass, aioclient_mock, coordinator,
        ok_xml(item_xml("100100344", "7211") + item_xml("100100118", "753", "1분후[1번째 전]")),
    )

    # Then: 같은 entity_id의 센서가 도착 정보를 보여주고, 센서가 중복되지 않는다
    assert hass.states.get(entity_id).state == "1분후[1번째 전]"
    assert _bus_unique_ids(hass, entry) == sorted([
        f"{DOMAIN}_{STATION_ID}_100100344_bus_sensor",
        f"{DOMAIN}_{STATION_ID}_100100118_bus_sensor",
    ])


async def test_필터를_지정했으면_필터에_없는_노선이_와도_센서를_추가하지_않는다(hass, aioclient_mock):
    # Given: include_buses로 한 노선만 지정해 설정했고
    aioclient_mock.get(API_URL, text=ok_xml(item_xml("100100344", "7211")))
    entry = make_entry(**{CONF_INCLUDE_BUSES: "7211"})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN][entry.entry_id]

    # When: 필터를 거치지 않은 다른 노선 데이터가 코디네이터에 들어와도
    coordinator.async_set_updated_data({"status": "active", "items": [{"busRouteId": "100100118", "rtNm": "753"}]})
    await hass.async_block_till_done()

    # Then: 지정한 노선 센서만 있다
    assert _bus_unique_ids(hass, entry) == [f"{DOMAIN}_{STATION_ID}_7211_bus_sensor"]
