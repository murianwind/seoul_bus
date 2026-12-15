"""스위치가 꺼져 있어도 새로고침 버튼이 한 번 조회하는지 고정한다 (#4)."""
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


async def test_버튼으로_조회하다_실패해도_다음_정기_업데이트는_조회하지_않는다(hass, aioclient_mock):
    # Given: 스위치가 꺼져 있고, 설정 뒤 서버가 시스템 오류를 돌려주게 되었으면
    coordinator = await _setup_switch_off(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL, text=result_xml("1", "시스템 오류"))

    # When: 버튼을 눌러 조회가 실패한 뒤 정기 업데이트가 돌면
    await _press(hass)
    assert aioclient_mock.call_count == 1
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    # Then: 정기 업데이트는 API를 부르지 않는다(버튼의 한 번 조회 표시가 남지 않는다)
    assert aioclient_mock.call_count == 1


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
