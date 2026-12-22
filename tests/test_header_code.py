"""응답 헤더의 결과 코드(headerCd) 처리를 고정한다.

활용가이드(2025-09-24): 0 정상, 1 시스템 오류, 2 잘못된 쿼리, 3 정류소 없음, 4 노선 없음,
5 잘못된 위치, 6 실시간 정보 못 읽음, 7 경로 없음, 8 운행 종료.
"""
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.seoul_bus.api import SeoulBusApiError, async_fetch_station_items
from custom_components.seoul_bus.const import CONF_INCLUDE_BUSES, DOMAIN
from custom_components.seoul_bus.sensor import _bus_unique_id, _registered_bus_ids

from .conftest import API_URL, DECODED_KEY, STATION_ID, item_xml, make_entry, ok_xml, result_xml

BUS_ROUTE_ID = "100100344"
# 기존 설치의 엔티티와 맞아야 하므로 형식을 문자열로 고정한다.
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


async def test_결과_헤더가_없는_응답은_로그용_오류에_응답_일부를_남기고_화면용_요약에는_넣지_않는다(hass, aioclient_mock):
    # Given: msgHeader 없이 원인을 알려 주는 다른 구조의 XML이 오고, 그 안에 키가 되풀이되면
    body = f"<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>SERVICE ERROR</errMsg><returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR serviceKey={DECODED_KEY}</returnAuthMsg></cmmMsgHeader></OpenAPI_ServiceResponse>"
    aioclient_mock.get(API_URL, text=body)

    # When: 조회하면
    with pytest.raises(SeoulBusApiError) as excinfo:
        await async_fetch_station_items(async_get_clientsession(hass), DECODED_KEY, STATION_ID)

    # Then: 로그용 메시지에는 원인을 알 수 있는 응답 일부가 남고, 키는 가리며, 화면용 요약은 짧게 남는다
    message = str(excinfo.value)
    assert "SERVICE_KEY_IS_NOT_REGISTERED_ERROR" in message
    assert DECODED_KEY not in message
    assert excinfo.value.summary == "API 결과 코드 없음"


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

    # Then: 설정은 끝나고(첫 조회 실패는 설정을 막지 않음, #30), 버스 센서는 레지스트리에 남는다
    assert entry.state is ConfigEntryState.LOADED
    assert er.async_get(hass).async_get(BUS_ENTITY_ID) is not None


@pytest.mark.parametrize("header_cd", ["4", "8"], ids=["노선_없음", "운행_종료"])
async def test_필터_없이_빈_목록이면_기존_버스_센서를_지우지_않고_이름도_지킨다(hass, aioclient_mock, header_cd):
    # Given: 필터 없이 쓰던 정류장에 버스 센서가 등록돼 있고, 노선 없음(4)이나 운행 종료(8)로 빈 목록이 오면
    aioclient_mock.get(API_URL, text=result_xml(header_cd, "결과 없음"))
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
    assert state.name == "불광역 7211"
    # And: 예전 형식 "7211 (불광역)"으로 남아 있던 레지스트리 이름도 노선 번호만으로 바뀐다
    assert er.async_get(hass).async_get(BUS_ENTITY_ID).original_name == "7211"


async def test_결과_코드_앞뒤_공백은_무시한다(hass, aioclient_mock):
    # Given: 결과 코드가 " 0 "처럼 공백을 품고 오면
    aioclient_mock.get(API_URL, text=result_xml(" 0 ", "정상", item_xml(BUS_ROUTE_ID, "7211")))

    # When: 조회하면
    items = await async_fetch_station_items(async_get_clientsession(hass), DECODED_KEY, STATION_ID)

    # Then: 정상 응답으로 받는다
    assert [i["busRouteId"] for i in items] == [BUS_ROUTE_ID]


async def test_결과_코드만_빠진_응답은_오류이고_메시지가_빈_콜론으로_끝나지_않는다(hass, aioclient_mock):
    # Given: msgHeader는 있지만 headerCd와 headerMsg가 없는 응답이면
    aioclient_mock.get(
        API_URL, text="<ServiceResult><msgHeader><itemCount>0</itemCount></msgHeader><msgBody/></ServiceResult>"
    )

    # When: 조회하면
    with pytest.raises(SeoulBusApiError) as excinfo:
        await async_fetch_station_items(async_get_clientsession(hass), DECODED_KEY, STATION_ID)

    # Then: 코드가 없다는 오류이고, 빈 메시지를 붙이지 않는다(로그용 메시지에는 응답 일부만 덧붙는다, #26)
    assert excinfo.value.summary == "API 결과 코드 없음"
    assert str(excinfo.value).startswith("API 결과 코드 없음 | raw=")


async def test_필터를_지정했으면_빈_목록이어도_지정한_노선_센서가_모두_남는다(hass, aioclient_mock):
    # Given: 두 노선을 필터로 지정했고, 운행 종료(8)로 빈 목록이 오면
    aioclient_mock.get(API_URL, text=result_xml("8", "운행 종료"))
    entry = make_entry(**{CONF_INCLUDE_BUSES: f"{BUS_ROUTE_ID}, 100100118"})
    entry.add_to_hass(hass)

    # When: 설정하면
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Then: 지정한 두 노선의 센서가 모두 있다
    registry = er.async_get(hass)
    assert registry.async_get(BUS_ENTITY_ID) is not None
    assert registry.async_get(f"sensor.{DOMAIN}_{STATION_ID}_100100118") is not None


async def test_필터_없이_일부_노선만_오면_빠진_노선_센서는_지금은_지워진다(hass, aioclient_mock):
    # 알려진 한계: 빈 목록일 때만 지킨다. 일부 노선만 오면(막차가 끝난 노선이 빠진 경우 등)
    # 빠진 노선의 센서는 설정 때 지워진다. 다음에 다시 불러올 때 그 노선이 오면 같은 entity_id로 다시 만들어진다.
    # Given: 필터 없이 쓰던 정류장에 두 노선 센서가 등록돼 있고, 한 노선만 오면
    aioclient_mock.get(API_URL, text=ok_xml(item_xml("100100118", "753")))
    entry = make_entry()
    entry.add_to_hass(hass)
    _register_bus_sensor(hass, entry)

    # When: 설정하면
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Then: 온 노선의 센서만 남는다
    registry = er.async_get(hass)
    assert registry.async_get(f"sensor.{DOMAIN}_{STATION_ID}_100100118") is not None
    assert registry.async_get(BUS_ENTITY_ID) is None


async def test_등록된_버스_센서의_노선_ID는_만들_때의_규칙으로_되돌려_읽는다(hass):
    # Given: 버스 센서 두 개와 상태·마지막 업데이트 센서가 등록돼 있으면
    entry = make_entry()
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    for unique_id in (
        _bus_unique_id(STATION_ID, BUS_ROUTE_ID),
        _bus_unique_id(STATION_ID, "7211"),
        f"{DOMAIN}_{STATION_ID}_status_sensor",
        f"{DOMAIN}_{STATION_ID}_last_update_sensor",
    ):
        registry.async_get_or_create("sensor", DOMAIN, unique_id, config_entry=entry)

    # When: 등록된 버스 센서의 노선 ID를 읽으면
    bus_ids = _registered_bus_ids(registry, entry.entry_id, STATION_ID)

    # Then: 만들 때 쓴 노선 ID 두 개만 그대로 나온다
    assert sorted(bus_ids) == sorted([BUS_ROUTE_ID, "7211"])
