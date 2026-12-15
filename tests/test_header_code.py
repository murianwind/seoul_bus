"""응답 헤더의 결과 코드(headerCd) 처리를 고정한다.

활용가이드(2025-09-24): 0 정상, 1 시스템 오류, 2 잘못된 쿼리, 3 정류소 없음, 4 노선 없음,
5 잘못된 위치, 6 실시간 정보 못 읽음, 7 경로 없음, 8 운행 종료.
"""
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.seoul_bus.api import SeoulBusApiError, async_fetch_station_items
from custom_components.seoul_bus.const import DOMAIN

from .conftest import API_URL, DECODED_KEY, STATION_ID, item_xml, make_entry, ok_xml, result_xml

BUS_ROUTE_ID = "100100344"
BUS_UNIQUE_ID = f"{DOMAIN}_{STATION_ID}_{BUS_ROUTE_ID}_bus_sensor"
BUS_ENTITY_ID = f"sensor.{DOMAIN}_{STATION_ID}_{BUS_ROUTE_ID}"


@pytest.mark.parametrize(
    ("header_cd", "header_msg"),
    [("1", "시스템 오류"), ("3", "정류소 정보가 없습니다"), ("7", "경로가 없습니다")],
)
async def test_정상이_아닌_결과_코드는_코드와_메시지를_담은_오류가_된다(hass, aioclient_mock, header_cd, header_msg):
    # Given: 결과 코드가 정상(0)도, 빈 결과(4·8)도 아닌 응답이 오면
    aioclient_mock.get(API_URL, text=result_xml(header_cd, header_msg))

    # When: 조회하면
    with pytest.raises(SeoulBusApiError) as excinfo:
        await async_fetch_station_items(async_get_clientsession(hass), DECODED_KEY, STATION_ID)

    # Then: 빈 목록으로 넘어가지 않고, 코드와 서버 메시지를 담은 오류가 난다
    assert header_cd in str(excinfo.value)
    assert header_msg in str(excinfo.value)


async def test_결과_메시지가_키를_되풀이해도_오류_메시지에서는_가린다(hass, aioclient_mock):
    # Given: 오류 응답의 메시지에 키가 들어 있으면
    aioclient_mock.get(API_URL, text=result_xml("1", f"bad key {DECODED_KEY}"))

    # When: 조회하면
    with pytest.raises(SeoulBusApiError) as excinfo:
        await async_fetch_station_items(async_get_clientsession(hass), DECODED_KEY, STATION_ID)

    # Then: 오류 메시지에는 키가 없다
    assert DECODED_KEY not in str(excinfo.value)


@pytest.mark.parametrize("header_cd", ["4", "8"], ids=["노선_없음", "운행_종료"])
async def test_노선_없음과_운행_종료는_빈_목록으로_정상_처리한다(hass, aioclient_mock, header_cd):
    # Given: 결과 코드가 4(노선 없음)나 8(운행 종료)인 응답이 오면
    aioclient_mock.get(API_URL, text=result_xml(header_cd, "결과 없음"))

    # When: 조회하면
    items = await async_fetch_station_items(async_get_clientsession(hass), DECODED_KEY, STATION_ID)

    # Then: 오류 없이 빈 목록을 받는다
    assert items == []


async def test_결과_헤더가_없는_응답은_오류가_된다(hass, aioclient_mock):
    # Given: msgHeader 없이 온 응답이면
    aioclient_mock.get(API_URL, text="<ServiceResult><msgBody/></ServiceResult>")

    # When / Then: 성공으로 넘기지 않고 오류가 난다
    with pytest.raises(SeoulBusApiError):
        await async_fetch_station_items(async_get_clientsession(hass), DECODED_KEY, STATION_ID)


async def test_실행_중_오류_응답이_오면_실패로_기록하고_직전_값과_시각을_지킨다(hass, aioclient_mock):
    # Given: 처음엔 정상 응답으로 설정이 끝났고
    aioclient_mock.get(API_URL, text=ok_xml(item_xml(BUS_ROUTE_ID, "7211")))
    entry = make_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN][entry.entry_id]
    last_time = coordinator.last_update_success_time

    # When: 다음 조회에서 오류 코드가 오면
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL, text=result_xml("1", "시스템 오류"))
    coordinator.api_enabled = True
    await coordinator.async_refresh()

    # Then: 실패로 기록되고, 마지막 업데이트 시각과 직전 노선 목록은 그대로다
    assert coordinator.last_update_success is False
    assert coordinator.last_update_success_time == last_time
    assert [i["busRouteId"] for i in coordinator.data["items"]] == [BUS_ROUTE_ID]


def _register_bus_sensor(hass, entry):
    return er.async_get(hass).async_get_or_create(
        "sensor",
        DOMAIN,
        BUS_UNIQUE_ID,
        config_entry=entry,
        suggested_object_id=f"{DOMAIN}_{STATION_ID}_{BUS_ROUTE_ID}",
        original_name="7211 (불광역)",
    )


async def test_첫_조회가_오류_코드면_기존_버스_센서를_지우지_않는다(hass, aioclient_mock):
    # Given: 필터 없이 쓰던 정류장에 버스 센서가 등록돼 있고, 오류 코드가 오면
    aioclient_mock.get(API_URL, text=result_xml("1", "시스템 오류"))
    entry = make_entry()
    entry.add_to_hass(hass)
    _register_bus_sensor(hass, entry)

    # When: 설정을 시도하면
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Then: 설정은 다시 시도로 미뤄지고, 버스 센서는 레지스트리에 남는다
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert er.async_get(hass).async_get(BUS_ENTITY_ID) is not None


async def test_필터_없이_빈_목록이면_기존_버스_센서를_지우지_않고_이름도_지킨다(hass, aioclient_mock):
    # Given: 필터 없이 쓰던 정류장에 버스 센서가 등록돼 있고, 운행 종료(8)로 빈 목록이 오면
    aioclient_mock.get(API_URL, text=result_xml("8", "운행 종료"))
    entry = make_entry()
    entry.add_to_hass(hass)
    _register_bus_sensor(hass, entry)

    # When: 설정하면
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Then: 버스 센서가 남아 있고, 마지막으로 알던 노선 번호로 이름이 붙는다
    assert entry.state is ConfigEntryState.LOADED
    assert er.async_get(hass).async_get(BUS_ENTITY_ID) is not None
    state = hass.states.get(BUS_ENTITY_ID)
    assert state is not None
    assert state.name == "7211 (불광역)"
