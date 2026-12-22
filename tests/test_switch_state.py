"""스위치 상태, 첫 조회 실패, 버스 센서 표시가 서로 맞는지 고정한다 (#23, #24, #25, #30, #31, #32)."""
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from pytest_homeassistant.common import mock_restore_cache

from custom_components.seoul_bus.const import CONF_INCLUDE_BUSES, DOMAIN

from .conftest import API_URL, STATION_ID, item_xml, make_entry, ok_xml, result_xml

ROUTE_ID = "100100344"
ROUTE_NUMBER = "7211"
OLD_ARRIVAL = "3분후[1번째 전]"
NEW_ARRIVAL = "곧 도착"
WAITING = "업데이트 대기중"
SWITCH = f"switch.{DOMAIN}_{STATION_ID}_api_active"
BUTTON = f"button.{DOMAIN}_{STATION_ID}_refresh"
STATUS_SENSOR = f"sensor.{DOMAIN}_{STATION_ID}"
LAST_UPDATE = f"sensor.{DOMAIN}_{STATION_ID}_last_update"
BUS_SENSOR = f"sensor.{DOMAIN}_{STATION_ID}_{ROUTE_ID}"


async def _setup(hass, aioclient_mock, body, switch_state=None, **extra):
    if switch_state is not None:
        mock_restore_cache(hass, [State(SWITCH, switch_state)])
    aioclient_mock.get(API_URL, text=body)
    entry = make_entry(**extra)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, hass.data[DOMAIN][entry.entry_id]


def _respond(aioclient_mock, body):
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL, text=body)


async def _switch(hass, service):
    await hass.services.async_call("switch", service, {"entity_id": SWITCH}, blocking=True)
    await hass.async_block_till_done()


async def test_첫_조회가_실패해도_스위치_버튼_센서가_로드된다(hass, aioclient_mock):
    # Given / When: API가 오류 코드를 돌려주는 동안 노선 필터를 둔 정류장을 설정하면
    entry, _ = await _setup(hass, aioclient_mock, result_xml("1", "시스템 오류"), **{CONF_INCLUDE_BUSES: ROUTE_ID})

    # Then: 설정은 끝나고 스위치·버튼·상태 센서가 있으며, 버스 센서는 필터 값으로 만들어진다
    assert entry.state is ConfigEntryState.LOADED
    for entity_id in (SWITCH, BUTTON, STATUS_SENSOR, LAST_UPDATE, BUS_SENSOR):
        assert hass.states.get(entity_id) is not None, entity_id


async def test_첫_조회가_실패했고_스위치가_꺼져_있으면_정기_갱신이_API를_부르지_않는다(hass, aioclient_mock):
    # Given: 스위치가 꺼진 채로 복원되고 첫 조회가 실패했으면
    _, coordinator = await _setup(
        hass, aioclient_mock, result_xml("1", "시스템 오류"), switch_state="off", **{CONF_INCLUDE_BUSES: ROUTE_ID}
    )
    calls_after_setup = aioclient_mock.call_count

    # When: 정기 갱신이 돌면
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    # Then: API를 다시 부르지 않고, 버스 센서는 대기 상태를 보인다
    assert aioclient_mock.call_count == calls_after_setup
    assert hass.states.get(BUS_SENSOR).state == WAITING


async def test_첫_조회가_실패해도_스위치가_켜져_있으면_다음_갱신에서_도착_정보를_보인다(hass, aioclient_mock):
    # Given: 스위치가 켜진 채로 복원되고 첫 조회가 실패했으면
    _, coordinator = await _setup(
        hass, aioclient_mock, result_xml("1", "시스템 오류"), switch_state="on", **{CONF_INCLUDE_BUSES: ROUTE_ID}
    )

    # When: 다음 갱신이 성공하면
    _respond(aioclient_mock, ok_xml(item_xml(ROUTE_ID, ROUTE_NUMBER, NEW_ARRIVAL)))
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    # Then: 버스 센서가 도착 정보를 보인다
    assert hass.states.get(BUS_SENSOR).state == NEW_ARRIVAL


async def test_한_번도_성공하지_못했으면_마지막_업데이트는_알_수_없음이다(hass, aioclient_mock):
    # Given / When: 첫 조회가 실패하면
    await _setup(hass, aioclient_mock, result_xml("1", "시스템 오류"))

    # Then: 설정한 시각을 마지막 성공처럼 보이지 않는다
    assert hass.states.get(LAST_UPDATE).state == "unknown"


async def test_켜진_스위치를_복원하면_센서가_바로_운영중과_도착_정보를_보인다(hass, aioclient_mock):
    # Given / When: 스위치가 켜진 상태로 다시 시작하면
    await _setup(hass, aioclient_mock, ok_xml(item_xml(ROUTE_ID, ROUTE_NUMBER, OLD_ARRIVAL)), switch_state="on")

    # Then: 다음 정기 갱신을 기다리지 않고 센서가 켜진 상태를 보인다
    assert hass.states.get(SWITCH).state == "on"
    assert hass.states.get(STATUS_SENSOR).state == "운영중"
    assert hass.states.get(BUS_SENSOR).state == OLD_ARRIVAL


async def test_조회가_실패해도_마지막_업데이트_센서는_마지막_성공_시각을_보인다(hass, aioclient_mock):
    # Given: 조회에 한 번 성공했고
    _, coordinator = await _setup(hass, aioclient_mock, ok_xml(item_xml(ROUTE_ID, ROUTE_NUMBER)), switch_state="on")
    before = hass.states.get(LAST_UPDATE).state

    # When: 다음 정기 갱신이 실패하면
    _respond(aioclient_mock, result_xml("1", "시스템 오류"))
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    # Then: 마지막 업데이트 센서는 사용할 수 없음이 되지 않고 마지막 성공 시각을 그대로 보인다
    assert coordinator.last_update_success is False
    assert hass.states.get(LAST_UPDATE).state == before
    assert before not in ("unavailable", "unknown")


async def test_스위치를_켜는_순간_꺼져_있던_동안의_도착_정보를_보이지_않는다(hass, aioclient_mock):
    # Given: 스위치가 꺼진 채로 예전 도착 정보를 받아 두었고, 정기 갱신이 대기 상태로 돌았으며
    _, coordinator = await _setup(hass, aioclient_mock, ok_xml(item_xml(ROUTE_ID, ROUTE_NUMBER, OLD_ARRIVAL)))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(BUS_SENSOR).state == WAITING

    seen: list[str] = []

    @callback
    def _record(event):
        seen.append(event.data["new_state"].state)

    async_track_state_change_event(hass, [BUS_SENSOR], _record)

    # When: 스위치를 켜서 새 도착 정보를 받으면
    _respond(aioclient_mock, ok_xml(item_xml(ROUTE_ID, ROUTE_NUMBER, NEW_ARRIVAL)))
    await _switch(hass, "turn_on")

    # Then: 새 조회 전에는 대기 상태이고, 예전 도착 정보는 한 번도 보이지 않는다
    assert OLD_ARRIVAL not in seen
    assert hass.states.get(BUS_SENSOR).state == NEW_ARRIVAL


async def test_새로고침_버튼_직후_스위치를_끄면_버스_센서가_바로_대기_상태가_된다(hass, aioclient_mock):
    # Given: 스위치가 켜져 있고 새로고침 버튼으로 막 조회했으면
    await _setup(hass, aioclient_mock, ok_xml(item_xml(ROUTE_ID, ROUTE_NUMBER, OLD_ARRIVAL)), switch_state="on")
    await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(BUS_SENSOR).state == OLD_ARRIVAL

    # When: 다음 정기 갱신 전에 스위치를 끄면
    await _switch(hass, "turn_off")

    # Then: 버스 센서도 정류장 상태 센서처럼 바로 대기 상태가 된다
    assert hass.states.get(STATUS_SENSOR).state == WAITING
    assert hass.states.get(BUS_SENSOR).state == WAITING


async def test_목록이_빈_시간에_노선_번호_필터를_지워도_같은_노선_센서가_둘이_되지_않는다(hass, aioclient_mock):
    # Given: 노선 번호(7211)로 필터해 쓰던 정류장에서
    entry, _ = await _setup(
        hass, aioclient_mock, ok_xml(item_xml(ROUTE_ID, ROUTE_NUMBER, OLD_ARRIVAL)), **{CONF_INCLUDE_BUSES: ROUTE_NUMBER}
    )
    number_sensor = f"sensor.{DOMAIN}_{STATION_ID}_{ROUTE_NUMBER}"

    # When: 운행이 끝나 목록이 빈 시간에 필터를 지우고, 그 뒤 같은 노선이 노선 ID와 함께 오면
    _respond(aioclient_mock, result_xml("8", "운행 종료"))
    hass.config_entries.async_update_entry(entry, options={CONF_INCLUDE_BUSES: ""})
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN][entry.entry_id]
    _respond(aioclient_mock, ok_xml(item_xml(ROUTE_ID, ROUTE_NUMBER, NEW_ARRIVAL)))
    coordinator.api_enabled = True
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    # Then: 노선 ID 센서를 새로 만들지 않고, 기존 센서가 도착 정보를 보인다
    bus_ids = [
        e.unique_id
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if e.unique_id.endswith("_bus_sensor")
    ]
    assert bus_ids == [f"{DOMAIN}_{STATION_ID}_{ROUTE_NUMBER}_bus_sensor"]
    assert hass.states.get(BUS_SENSOR) is None
    assert hass.states.get(number_sensor).state == NEW_ARRIVAL


async def test_시작_직후_바로_스위치를_켜도_첫_조회의_도착_정보를_새_값처럼_보이지_않는다(hass, aioclient_mock):
    # Given: 스위치가 꺼진 채로 복원되고 첫 조회가 성공했으며, 아직 정기 갱신은 돌지 않았고
    await _setup(hass, aioclient_mock, ok_xml(item_xml(ROUTE_ID, ROUTE_NUMBER, OLD_ARRIVAL)), switch_state="off")
    seen: list[str] = []

    @callback
    def _record(event):
        seen.append(event.data["new_state"].state)

    async_track_state_change_event(hass, [BUS_SENSOR], _record)

    # When: 곧바로 스위치를 켜서 새 도착 정보를 받으면
    _respond(aioclient_mock, ok_xml(item_xml(ROUTE_ID, ROUTE_NUMBER, NEW_ARRIVAL)))
    await _switch(hass, "turn_on")

    # Then: 첫 조회의 도착 정보는 한 번도 보이지 않고 새 값을 보인다
    assert OLD_ARRIVAL not in seen
    assert hass.states.get(BUS_SENSOR).state == NEW_ARRIVAL


async def test_꺼진_상태에서_버튼으로_받은_정보는_스위치를_켜도_대기_상태를_거치지_않는다(hass, aioclient_mock):
    # Given: 스위치가 꺼진 채 새로고침 버튼으로 도착 정보를 막 받았고
    await _setup(hass, aioclient_mock, ok_xml(item_xml(ROUTE_ID, ROUTE_NUMBER, OLD_ARRIVAL)), switch_state="off")
    await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(BUS_SENSOR).state == OLD_ARRIVAL
    seen: list[str] = []

    @callback
    def _record(event):
        seen.append(event.data["new_state"].state)

    async_track_state_change_event(hass, [BUS_SENSOR], _record)

    # When: 다음 정기 갱신 전에 스위치를 켜서 새 값을 받으면
    _respond(aioclient_mock, ok_xml(item_xml(ROUTE_ID, ROUTE_NUMBER, NEW_ARRIVAL)))
    await _switch(hass, "turn_on")

    # Then: 버튼으로 받은 값에서 대기 상태를 거치지 않고 새 값으로 바뀐다
    assert WAITING not in seen
    assert hass.states.get(BUS_SENSOR).state == NEW_ARRIVAL
