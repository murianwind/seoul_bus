"""include_buses에 넣은 값과 응답 노선을 맞춰 보는 동작을 고정한다 (#1)."""
from homeassistant.helpers import entity_registry as er

from custom_components.seoul_bus.const import CONF_INCLUDE_BUSES, DOMAIN
from custom_components.seoul_bus.routes import parse_bus_targets

from .conftest import API_URL, STATION_ID, item_xml, make_entry, ok_xml

ROUTE_ID = "100100344"
ROUTE_NUMBER = "7211"
ARRIVAL = "3분후[1번째 전]"


async def _setup_with_filter(hass, aioclient_mock, include_buses):
    aioclient_mock.get(
        API_URL,
        text=ok_xml(item_xml(ROUTE_ID, ROUTE_NUMBER, ARRIVAL) + item_xml("100100118", "753")),
    )
    entry = make_entry(**{CONF_INCLUDE_BUSES: include_buses})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    # 업데이트 스위치를 켠 상태로 만든다
    coordinator = hass.data[DOMAIN][entry.entry_id]
    coordinator.api_enabled = True
    coordinator.async_update_listeners()
    await hass.async_block_till_done()
    return entry


async def test_노선_번호로_지정하면_그_노선의_도착_정보를_보여준다(hass, aioclient_mock):
    # Given: include_buses에 노선 번호 "7211"을 넣고
    # When: 설정 후 업데이트가 켜지면
    await _setup_with_filter(hass, aioclient_mock, ROUTE_NUMBER)

    # Then: 그 노선 센서가 '정보 없음'이 아니라 도착 정보를 보여준다
    state = hass.states.get(f"sensor.{DOMAIN}_{STATION_ID}_{ROUTE_NUMBER}")
    assert state is not None
    assert state.state == ARRIVAL
    assert state.name == f"{ROUTE_NUMBER} (불광역)"


async def test_노선_ID로_지정해도_그대로_도착_정보를_보여준다(hass, aioclient_mock):
    # Given: include_buses에 노선 ID를 넣고
    # When: 설정 후 업데이트가 켜지면
    await _setup_with_filter(hass, aioclient_mock, ROUTE_ID)

    # Then: 그 노선 센서가 도착 정보와 노선 번호 이름을 보여준다
    state = hass.states.get(f"sensor.{DOMAIN}_{STATION_ID}_{ROUTE_ID}")
    assert state is not None
    assert state.state == ARRIVAL
    assert state.name == f"{ROUTE_NUMBER} (불광역)"


async def test_빈_항목과_공백은_센서를_만들지_않는다(hass, aioclient_mock):
    # Given: include_buses에 빈 항목과 공백, 중복이 섞여 있으면
    # When: 설정하면
    entry = await _setup_with_filter(hass, aioclient_mock, f"{ROUTE_NUMBER},, , 753,{ROUTE_NUMBER}")

    # Then: 버스 센서는 실제 값 두 개만 만들어진다
    bus_unique_ids = sorted(
        e.unique_id
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if e.unique_id.endswith("_bus_sensor")
    )
    assert bus_unique_ids == sorted([
        f"{DOMAIN}_{STATION_ID}_753_bus_sensor",
        f"{DOMAIN}_{STATION_ID}_{ROUTE_NUMBER}_bus_sensor",
    ])


def test_include_buses_값은_앞뒤_공백을_지우고_빈_항목과_중복을_뺀다():
    # Given / When / Then: 입력 순서는 지키며 정규화한다
    assert parse_bus_targets(" 7211 ,, ,753, 7211") == ["7211", "753"]
    assert parse_bus_targets("") == []
    assert parse_bus_targets(None) == []
