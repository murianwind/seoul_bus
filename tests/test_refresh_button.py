"""스위치가 꺼져 있어도 새로고침 버튼이 한 번 조회하는지 고정한다 (#4)."""
from unittest.mock import patch

import pytest
from homeassistant.exceptions import HomeAssistantError

import custom_components.seoul_bus.coordinator as coordinator_module
from custom_components.seoul_bus.const import DOMAIN

from .conftest import API_URL, STATION_ID, item_xml, make_entry, ok_xml, result_xml

ROUTE_ID = "100100344"
ARRIVAL = "3분후[1번째 전]"
BUTTON = f"button.{DOMAIN}_{STATION_ID}_refresh"
BUS_SENSOR = f"sensor.{DOMAIN}_{STATION_ID}_{ROUTE_ID}"


async def _setup_switch_off(hass, aioclient_mock, text=None):
    aioclient_mock.get(API_URL, text=text or ok_xml(item_xml(ROUTE_ID, "7211", ARRIVAL)))
    entry = make_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN][entry.entry_id]
    assert coordinator.api_enabled is False  # 기본값은 스위치 꺼짐
    return coordinator


async def _press(hass):
    await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    await hass.async_block_till_done()


async def test_스위치가_꺼져_있어도_버튼을_누르면_한_번_조회하고_도착_정보를_보여준다(hass, aioclient_mock):
    # Given: 스위치가 꺼져 있어 버스 센서가 '업데이트 대기중'이고
    await _setup_switch_off(hass, aioclient_mock)
    calls_before = aioclient_mock.call_count
    assert hass.states.get(BUS_SENSOR).state == "업데이트 대기중"

    # When: 새로고침 버튼을 누르면
    await _press(hass)

    # Then: API를 한 번 부르고, 버스 센서가 도착 정보를 보여준다
    assert aioclient_mock.call_count == calls_before + 1
    assert hass.states.get(BUS_SENSOR).state == ARRIVAL


async def test_버튼을_연달아_눌러도_누를_때마다_조회한다(hass, aioclient_mock):
    # Given: 스위치가 꺼져 있고
    await _setup_switch_off(hass, aioclient_mock)
    calls_before = aioclient_mock.call_count

    # When: 버튼을 두 번 연달아 누르면
    await _press(hass)
    await _press(hass)

    # Then: 디바운스로 무시되지 않고 두 번 조회한다
    assert aioclient_mock.call_count == calls_before + 2


async def test_버튼으로_조회한_뒤_정기_업데이트는_스위치가_꺼져_있으면_조회하지_않는다(hass, aioclient_mock):
    # Given: 스위치가 꺼진 채로 버튼을 눌러 한 번 조회했고
    coordinator = await _setup_switch_off(hass, aioclient_mock)
    await _press(hass)
    calls_after_press = aioclient_mock.call_count

    # When: 다음 정기 업데이트가 돌면
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    # Then: API를 부르지 않고 버스 센서는 다시 '업데이트 대기중'이 된다
    assert aioclient_mock.call_count == calls_after_press
    assert hass.states.get(BUS_SENSOR).state == "업데이트 대기중"


async def test_버튼으로_조회하다_실패하면_오류를_알리고_이전_값을_유지하며_다음_정기_업데이트는_조회하지_않는다(hass, aioclient_mock):
    # Given: 스위치가 꺼져 있고, 설정 뒤 서버가 시스템 오류를 돌려주게 되었으면
    coordinator = await _setup_switch_off(hass, aioclient_mock)
    items_before = coordinator.data["items"]
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL, text=result_xml("1", "시스템 오류"))

    # When: 버튼을 누르면
    with pytest.raises(HomeAssistantError, match="시스템 오류"):
        await _press(hass)

    # Then: 한 번 조회했고 이전 값은 그대로이며, 다음 정기 업데이트는 API를 부르지 않는다
    assert aioclient_mock.call_count == 1
    assert coordinator.data["items"] == items_before
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert aioclient_mock.call_count == 1


async def test_API_키가_비어_있으면_버튼은_오류를_알리고_조회하지_않으며_이전_값을_유지한다(hass, aioclient_mock):
    # Given: 스위치가 꺼진 채 설정된 뒤 API 키가 비게 되었으면 (다시 불러오지 않도록 업데이트 리스너는 뗀다)
    coordinator = await _setup_switch_off(hass, aioclient_mock)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    items_before = coordinator.data["items"]
    calls_before = aioclient_mock.call_count
    entry.update_listeners.clear()
    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_key": ""})

    # When: 버튼을 누르면
    with pytest.raises(HomeAssistantError, match="API 키가 비어 있습니다"):
        await _press(hass)

    # Then: API를 부르지 않고 이전 값을 유지한다
    assert aioclient_mock.call_count == calls_before
    assert coordinator.data["items"] == items_before


async def test_정기_업데이트가_응답을_기다리는_동안_스위치를_끄면_도착_정보를_보여주지_않는다(hass, aioclient_mock):
    # Given: 스위치가 켜져 있고, 정기 업데이트가 응답을 기다리는 사이에 사용자가 스위치를 끄면
    coordinator = await _setup_switch_off(hass, aioclient_mock)
    coordinator.api_enabled = True
    real_fetch = coordinator_module.async_fetch_station_items

    async def fetch_then_switch_off(*args, **kwargs):
        items = await real_fetch(*args, **kwargs)
        coordinator.api_enabled = False
        return items

    # When: 그 정기 업데이트가 끝나면
    with patch.object(coordinator_module, "async_fetch_station_items", fetch_then_switch_off):
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    # Then: 버튼 조회 결과가 아니므로 버스 센서는 '업데이트 대기중'이다
    assert not coordinator.data.get("by_button")
    assert hass.states.get(BUS_SENSOR).state == "업데이트 대기중"


async def test_버튼_조회_중에_정기_업데이트가_돌아도_스위치가_꺼져_있으면_추가로_조회하지_않는다(hass, aioclient_mock):
    # Given: 스위치가 꺼져 있고, 버튼 조회가 응답을 기다리는 사이에 정기 업데이트가 돌면
    coordinator = await _setup_switch_off(hass, aioclient_mock)
    calls_before = aioclient_mock.call_count
    real_fetch = coordinator_module.async_fetch_station_items

    async def fetch_with_periodic_update(*args, **kwargs):
        await coordinator.async_refresh()
        return await real_fetch(*args, **kwargs)

    # When: 버튼을 누르면
    with patch.object(coordinator_module, "async_fetch_station_items", fetch_with_periodic_update):
        await _press(hass)

    # Then: API는 버튼의 한 번만 부르고, 버튼 결과가 보인다
    assert aioclient_mock.call_count == calls_before + 1
    assert hass.states.get(BUS_SENSOR).state == ARRIVAL


async def test_스위치가_켜져_있으면_버튼은_전처럼_조회한다(hass, aioclient_mock):
    # Given: 스위치가 켜져 있고
    coordinator = await _setup_switch_off(hass, aioclient_mock)
    coordinator.api_enabled = True
    calls_before = aioclient_mock.call_count

    # When: 버튼을 누르면
    await _press(hass)

    # Then: 조회하고 도착 정보를 보여준다
    assert aioclient_mock.call_count == calls_before + 1
    assert hass.states.get(BUS_SENSOR).state == ARRIVAL


async def test_버튼_조회가_결과_코드_오류로_실패하면_화면에는_짧은_이유만_보이고_원문은_로그에_남는다(hass, aioclient_mock, caplog):
    # Given: 스위치가 꺼져 있고, 설정 뒤 서버가 시스템 오류를 돌려주게 되었으면
    await _setup_switch_off(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL, text=result_xml("1", "시스템 오류"))

    # When: 버튼을 누르면
    with pytest.raises(HomeAssistantError) as excinfo:
        await _press(hass)

    # Then: 화면 오류에는 코드와 서버 메시지만 있고 응답 원문(XML)은 없으며, 원문은 로그에 남는다
    message = str(excinfo.value)
    assert "시스템 오류" in message
    assert "raw=" not in message
    assert "<" not in message
    assert "raw=" in caplog.text
