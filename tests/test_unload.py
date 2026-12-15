"""언로드 때 코디네이터를 정리하고, 스위치 상태를 코디네이터가 들고 있는지 고정한다 (#7)."""
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState

from custom_components.seoul_bus.const import CONF_STATION_ID, DOMAIN
from custom_components.seoul_bus.coordinator import SeoulBusCoordinator

from .conftest import API_URL, STATION_ID, item_xml, make_entry, ok_xml, result_xml

SWITCH = f"switch.{DOMAIN}_{STATION_ID}_api_active"
BUTTON = f"button.{DOMAIN}_{STATION_ID}_refresh"
BUS_SENSOR = f"sensor.{DOMAIN}_{STATION_ID}_100100344"


async def _setup(hass, entry):
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return hass.data[DOMAIN][entry.entry_id]


async def test_언로드하면_코디네이터를_지우고_마지막_항목이면_도메인_자리도_지운다(hass, aioclient_mock):
    # Given: 정류장 하나가 설정되어 있고
    aioclient_mock.get(API_URL, text=ok_xml(item_xml("100100344", "7211")))
    entry = make_entry()
    await _setup(hass, entry)

    # When: 언로드하면
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    # Then: 언로드 상태이고, hass.data에 이 통합의 자리가 남지 않는다
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert DOMAIN not in hass.data


async def test_한_정류장을_언로드해도_다른_정류장의_코디네이터는_남는다(hass, aioclient_mock):
    # Given: 정류장 두 개가 설정되어 있고
    aioclient_mock.get(API_URL, text=ok_xml())
    first = make_entry()
    second = make_entry(**{CONF_STATION_ID: "02105"})
    second._unique_id = "02105"  # noqa: SLF001 - 두 번째 정류장
    await _setup(hass, first)
    other = await _setup(hass, second)

    # When: 첫 번째만 언로드하면
    assert await hass.config_entries.async_unload(first.entry_id)
    await hass.async_block_till_done()

    # Then: 첫 번째 자리는 없고 두 번째 코디네이터는 그대로다
    assert first.entry_id not in hass.data[DOMAIN]
    assert hass.data[DOMAIN][second.entry_id] is other


async def test_코디네이터는_스위치_상태와_마지막_성공_시각을_속성으로_가진다(hass, aioclient_mock):
    # Given / When: 설정하면
    aioclient_mock.get(API_URL, text=ok_xml())
    coordinator = await _setup(hass, make_entry())

    # Then: 전용 코디네이터이고, 스위치는 꺼짐 기본값, 마지막 성공 시각이 있다
    assert isinstance(coordinator, SeoulBusCoordinator)
    assert coordinator.api_enabled is False
    assert coordinator.last_update_success_time is not None


async def test_옵션을_바꿔_다시_불러와도_켜_둔_스위치와_코디네이터_상태가_같다(hass, aioclient_mock):
    # Given: 스위치를 켜 두었고
    aioclient_mock.get(API_URL, text=ok_xml())
    entry = make_entry()
    old = await _setup(hass, entry)
    await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    await hass.async_block_till_done()
    assert old.api_enabled is True

    # When: 옵션을 바꿔 항목이 다시 불러와지면
    hass.config_entries.async_update_entry(entry, options={"include_buses": "7211"})
    await hass.async_block_till_done()

    # Then: 새 코디네이터로 바뀌고, 스위치와 코디네이터 모두 켜짐이다
    new = hass.data[DOMAIN][entry.entry_id]
    assert new is not old
    assert hass.states.get(SWITCH).state == "on"
    assert new.api_enabled is True


async def test_플랫폼_언로드가_실패하면_코디네이터를_지우지_않는다(hass, aioclient_mock):
    # Given: 정류장이 설정되어 있고 플랫폼 언로드가 실패하면
    aioclient_mock.get(API_URL, text=ok_xml())
    entry = make_entry()
    coordinator = await _setup(hass, entry)

    # When: 언로드하면
    with patch.object(hass.config_entries, "async_unload_platforms", return_value=False):
        assert not await hass.config_entries.async_unload(entry.entry_id)

    # Then: 코디네이터는 hass.data에 그대로 남는다
    assert hass.data[DOMAIN][entry.entry_id] is coordinator


async def test_스위치가_꺼진_채_버튼으로_조회한_뒤_다시_불러오면_업데이트_대기중으로_시작한다(hass, aioclient_mock):
    # Given: 스위치가 꺼진 채 버튼으로 조회해 도착 정보가 보이고
    aioclient_mock.get(API_URL, text=ok_xml(item_xml("100100344", "7211", "3분후")))
    entry = make_entry()
    await _setup(hass, entry)
    await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(BUS_SENSOR).state == "3분후"

    # When: 옵션을 바꿔 다시 불러오면
    hass.config_entries.async_update_entry(entry, options={"station_name": "불광역"})
    await hass.async_block_till_done()

    # Then: 새 코디네이터는 버튼 결과 없이 시작하므로 '업데이트 대기중'이다
    assert hass.states.get(BUS_SENSOR).state == "업데이트 대기중"


async def test_스위치가_꺼져_있어도_첫_갱신은_조회해_센서_목록을_만든다(hass, aioclient_mock):
    # Given: 스위치가 꺼진 새 코디네이터가 있고
    aioclient_mock.get(API_URL, text=ok_xml(item_xml("100100344", "7211")))
    entry = make_entry()
    entry.add_to_hass(hass)
    coordinator = SeoulBusCoordinator(hass, entry)
    assert coordinator.api_enabled is False

    # When: 첫 갱신을 하면
    await coordinator.async_refresh()

    # Then: 스위치를 켜지 않아도 한 번 조회해 노선 목록을 가진다
    assert aioclient_mock.call_count == 1
    assert [i["busRouteId"] for i in coordinator.data["items"]] == ["100100344"]

    # And: 그 뒤 정기 업데이트는 스위치가 꺼져 있으면 조회하지 않는다
    await coordinator.async_refresh()
    assert aioclient_mock.call_count == 1
    assert coordinator.data["status"] == "waiting"


async def test_버튼_결과는_코디네이터_메서드가_만든다(hass, aioclient_mock):
    # Given: 설정된 코디네이터가 있고
    aioclient_mock.get(API_URL, text=ok_xml(item_xml("100100344", "7211")))
    coordinator = await _setup(hass, make_entry())

    # When: 버튼용 조회 메서드를 부르면
    await coordinator.async_refresh_by_button()

    # Then: 버튼 결과 형식으로 데이터가 바뀐다
    assert coordinator.data["by_button"] is True
    assert coordinator.data["status"] == "active"


async def test_정기_갱신이_실패한_뒤_스위치를_끄면_조회_없이_이전_노선을_유지한다(hass, aioclient_mock):
    # Given: 스위치를 켠 상태에서 정기 갱신이 실패해 이전 값이 남아 있고
    aioclient_mock.get(API_URL, text=ok_xml(item_xml("100100344", "7211")))
    coordinator = await _setup(hass, make_entry())
    coordinator.api_enabled = True
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL, text=result_xml("1", "시스템 오류가 발생하였습니다"))
    await coordinator.async_refresh()
    assert coordinator.last_update_success is False
    calls = aioclient_mock.call_count

    # When: 스위치를 끄고 갱신하면
    coordinator.api_enabled = False
    await coordinator.async_refresh()

    # Then: 조회하지 않고 대기 상태로 이전 노선 목록을 유지한다
    assert aioclient_mock.call_count == calls
    assert coordinator.data["status"] == "waiting"
    assert [i["busRouteId"] for i in coordinator.data["items"]] == ["100100344"]
