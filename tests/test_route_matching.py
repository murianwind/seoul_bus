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
    # 업데이트 스위치를 켠 상태로 만들고 켰을 때처럼 한 번 조회한다
    # (꺼진 동안 받은 값은 켠 뒤 새 조회 전까지 보이지 않는다, #31)
    coordinator = hass.data[DOMAIN][entry.entry_id]
    coordinator.api_enabled = True
    await coordinator.async_refresh()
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
    assert state.name == f"불광역 {ROUTE_NUMBER}"


async def test_버스_센서_이름은_노선_번호이고_정류장_이름은_HA가_앞에_붙인다(hass, aioclient_mock):
    # Given: include_buses에 노선 번호 "7211"을 넣고
    # When: 설정 후 업데이트가 켜지면
    await _setup_with_filter(hass, aioclient_mock, ROUTE_NUMBER)

    # Then: 센서 자체 이름은 노선 번호뿐이고(정류장을 두 번 붙이지 않는다)
    entity_id = f"sensor.{DOMAIN}_{STATION_ID}_{ROUTE_NUMBER}"
    assert er.async_get(hass).async_get(entity_id).original_name == ROUTE_NUMBER
    # And: 화면 이름은 HA가 기기(정류장) 이름을 앞에 붙인 "불광역 7211"이다
    assert hass.states.get(entity_id).name == f"불광역 {ROUTE_NUMBER}"


async def test_노선_ID로_지정해도_그대로_도착_정보를_보여준다(hass, aioclient_mock):
    # Given: include_buses에 노선 ID를 넣고
    # When: 설정 후 업데이트가 켜지면
    await _setup_with_filter(hass, aioclient_mock, ROUTE_ID)

    # Then: 그 노선 센서가 도착 정보와 노선 번호 이름을 보여준다
    state = hass.states.get(f"sensor.{DOMAIN}_{STATION_ID}_{ROUTE_ID}")
    assert state is not None
    assert state.state == ARRIVAL
    assert state.name == f"불광역 {ROUTE_NUMBER}"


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


async def test_응답에_노선_번호가_없으면_번호로_지정한_센서는_입력값_이름에_정보_없음이다(hass, aioclient_mock):
    # Given: 응답 항목에 rtNm이 없고, include_buses에는 노선 번호를 넣었으면
    aioclient_mock.get(
        API_URL,
        text=ok_xml(f"<itemList><busRouteId>{ROUTE_ID}</busRouteId><arrmsg1>{ARRIVAL}</arrmsg1></itemList>"),
    )
    entry = make_entry(**{CONF_INCLUDE_BUSES: ROUTE_NUMBER})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN][entry.entry_id]
    coordinator.api_enabled = True
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    # Then: 맞는 항목이 없어 상태는 '정보 없음', 이름은 입력한 값으로 붙는다
    state = hass.states.get(f"sensor.{DOMAIN}_{STATION_ID}_{ROUTE_NUMBER}")
    assert state.state == "정보 없음"
    assert state.name == f"불광역 {ROUTE_NUMBER}"


async def test_같은_노선을_번호와_ID로_둘_다_적으면_센서가_두_개_생긴다(hass, aioclient_mock):
    # 알려진 한계: 중복은 입력 문자열로만 거른다. README에서 한 가지로만 적도록 안내한다.
    # Given / When: 같은 노선을 번호와 ID로 둘 다 적어 설정하면
    await _setup_with_filter(hass, aioclient_mock, f"{ROUTE_NUMBER},{ROUTE_ID}")

    # Then: 두 센서가 같은 도착 정보를 보여준다
    for bus_id in (ROUTE_NUMBER, ROUTE_ID):
        assert hass.states.get(f"sensor.{DOMAIN}_{STATION_ID}_{bus_id}").state == ARRIVAL


async def test_노선_번호가_같은_노선이_둘이면_번호로_지정했을_때_먼저_온_항목을_쓴다(hass, aioclient_mock):
    # 알려진 한계: 방면별로 번호가 같은 노선은 노선 ID로 지정해야 구분된다(README 안내).
    # Given: 번호가 같은 두 노선이 오고, 번호로 지정했으면
    aioclient_mock.get(
        API_URL,
        text=ok_xml(item_xml(ROUTE_ID, ROUTE_NUMBER, ARRIVAL) + item_xml("999999999", ROUTE_NUMBER, "곧 도착")),
    )
    entry = make_entry(**{CONF_INCLUDE_BUSES: ROUTE_NUMBER})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN][entry.entry_id]
    coordinator.api_enabled = True
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    # Then: 먼저 온 항목의 도착 정보를 보여준다
    assert hass.states.get(f"sensor.{DOMAIN}_{STATION_ID}_{ROUTE_NUMBER}").state == ARRIVAL


async def test_옵션에서_번호를_ID로_바꾸면_이전_센서는_지워지고_새_센서가_생긴다(hass, aioclient_mock):
    # Given: 노선 번호로 지정해 쓰던 정류장을
    entry = await _setup_with_filter(hass, aioclient_mock, ROUTE_NUMBER)
    registry = er.async_get(hass)
    assert registry.async_get(f"sensor.{DOMAIN}_{STATION_ID}_{ROUTE_NUMBER}") is not None

    # When: 옵션에서 노선 ID로 바꿔 다시 불러오면
    hass.config_entries.async_update_entry(entry, options={CONF_INCLUDE_BUSES: ROUTE_ID})
    await hass.async_block_till_done()

    # Then: 번호 센서는 지워지고 ID 센서가 생긴다
    assert registry.async_get(f"sensor.{DOMAIN}_{STATION_ID}_{ROUTE_NUMBER}") is None
    assert registry.async_get(f"sensor.{DOMAIN}_{STATION_ID}_{ROUTE_ID}") is not None


async def test_노선_번호가_없어_ID로_이름이_붙었던_센서는_번호가_오면_번호_이름으로_바뀐다(hass, aioclient_mock):
    # Given: 노선 ID로 지정했고 처음 응답에는 rtNm이 없어 이름이 ID로 붙었으면
    aioclient_mock.get(
        API_URL,
        text=ok_xml(f"<itemList><busRouteId>{ROUTE_ID}</busRouteId><arrmsg1>{ARRIVAL}</arrmsg1></itemList>"),
    )
    entry = make_entry(**{CONF_INCLUDE_BUSES: ROUTE_ID})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entity_id = f"sensor.{DOMAIN}_{STATION_ID}_{ROUTE_ID}"
    assert hass.states.get(entity_id).name == f"불광역 {ROUTE_ID}"

    # When: 다음 갱신에서 rtNm이 들어 있는 응답이 오면
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL, text=ok_xml(item_xml(ROUTE_ID, ROUTE_NUMBER, ARRIVAL)))
    coordinator = hass.data[DOMAIN][entry.entry_id]
    coordinator.api_enabled = True
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    # Then: 센서 이름이 노선 번호로 바뀐다
    assert hass.states.get(entity_id).name == f"불광역 {ROUTE_NUMBER}"


async def test_한글이나_대문자가_든_노선_번호는_entity_id에서_영문_소문자로_바뀐다(hass, aioclient_mock):
    # Given: include_buses에 한글이 든 번호와 대문자가 든 번호를 넣고
    aioclient_mock.get(API_URL, text=ok_xml(item_xml("111", "종로05") + item_xml("222", "N62")))
    entry = make_entry(**{CONF_INCLUDE_BUSES: "종로05,N62"})
    entry.add_to_hass(hass)

    # When: 설정하면
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Then: entity_id는 README가 안내한 대로 영문 소문자가 된다
    for suffix in ("jongro05", "n62"):
        assert hass.states.get(f"sensor.{DOMAIN}_{STATION_ID}_{suffix}") is not None, suffix
