"""보안 점검: API 키를 인코딩해서 보내고, 오류 메시지와 로그에 남기지 않는다."""
import aiohttp
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.seoul_bus.api import SeoulBusApiError, async_fetch_station_items

from .conftest import API_URL, DECODED_KEY, ENCODED_KEY, STATION_ID, item_xml, make_entry, ok_xml

MASK = "********"


def _assert_key_hidden(text: str) -> None:
    for form in (DECODED_KEY, ENCODED_KEY, "abc def/ghi=="):
        assert form not in text


@pytest.mark.parametrize("given_key", [DECODED_KEY, ENCODED_KEY], ids=["디코딩키", "인코딩키"])
async def test_어느_형태의_키를_넣어도_서버는_같은_키를_한_번만_인코딩된_채로_받는다(hass, aioclient_mock, given_key):
    # Given: 공공데이터포털의 인코딩 키나 디코딩 키 중 하나를 넣었고
    aioclient_mock.get(API_URL, text=ok_xml(item_xml("100100344", "7211")))
    session = async_get_clientsession(hass)

    # When: 정류장 정보를 조회하면
    items = await async_fetch_station_items(session, given_key, STATION_ID)

    # Then: 서버가 디코딩한 serviceKey는 원래 키와 같고, 정류장 번호도 그대로 전달된다
    _, url, _, _ = aioclient_mock.mock_calls[-1]
    assert url.query["serviceKey"] == DECODED_KEY
    assert url.query["arsId"] == STATION_ID
    assert items[0]["busRouteId"] == "100100344"


async def test_요청_주소는_공식_명세의_http_주소를_쓴다(hass, aioclient_mock):
    # Given: 활용가이드는 SSL 없이 http 주소만 안내하므로
    aioclient_mock.get(API_URL, text=ok_xml())
    session = async_get_clientsession(hass)

    # When: 조회하면
    await async_fetch_station_items(session, DECODED_KEY, STATION_ID)

    # Then: 명세의 주소로 요청한다
    _, url, _, _ = aioclient_mock.mock_calls[-1]
    assert str(url.with_query(None)) == API_URL


async def test_네트워크_오류_메시지에_키가_들어_있어도_밖으로_나가는_메시지에서는_가린다(hass, aioclient_mock):
    # Given: aiohttp 예외 메시지에 키가 든 전체 주소가 들어 있고
    leaked = f"Cannot connect to {API_URL}?serviceKey={ENCODED_KEY}&arsId={STATION_ID} ({DECODED_KEY})"
    aioclient_mock.get(API_URL, exc=aiohttp.ClientError(leaked))
    session = async_get_clientsession(hass)

    # When: 조회가 실패하면
    with pytest.raises(SeoulBusApiError) as err:
        await async_fetch_station_items(session, DECODED_KEY, STATION_ID)

    # Then: 오류 메시지에는 키가 어느 형태로도 없고 가림 표시만 남는다
    _assert_key_hidden(str(err.value))
    assert MASK in str(err.value)


async def test_HTTP_오류_본문이_키를_되풀이해도_오류_메시지에서는_가린다(hass, aioclient_mock):
    # Given: 서버가 키를 되풀이하는 오류 본문을 돌려주고
    aioclient_mock.get(API_URL, status=500, text=f"bad key {ENCODED_KEY} / {DECODED_KEY}")
    session = async_get_clientsession(hass)

    # When: 조회하면
    with pytest.raises(SeoulBusApiError) as err:
        await async_fetch_station_items(session, ENCODED_KEY, STATION_ID)

    # Then: 상태 코드는 알 수 있지만 키는 보이지 않는다
    assert "500" in str(err.value)
    _assert_key_hidden(str(err.value))


async def test_설정_중_조회가_실패해도_로그에_키가_남지_않는다(hass, aioclient_mock, caplog):
    # Given: 키가 든 주소를 담은 네트워크 오류가 나는 상황에서
    leaked = f"{API_URL}?serviceKey={ENCODED_KEY}&arsId={STATION_ID}"
    aioclient_mock.get(API_URL, exc=aiohttp.ClientError(leaked))
    entry = make_entry(api_key=DECODED_KEY)
    entry.add_to_hass(hass)

    # When: 통합을 설정하면
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Then: 설정은 끝나고(첫 조회 실패는 설정을 막지 않음, #30), 로그 어디에도 키가 없다
    assert entry.state is ConfigEntryState.LOADED
    assert "API 요청 실패" in caplog.text
    _assert_key_hidden(caplog.text)


@pytest.mark.parametrize(
    "leaked_form",
    ["abc%2bdef%2fghi%3d%3d", "abc+def%2Fghi%3D%3D", "serviceKey%3Dabc%2Bdef"],
    ids=["소문자hex", "quote_plus", "인코딩된_serviceKey"],
)
async def test_다른_인코딩_형태로_키가_섞여도_가린다(hass, aioclient_mock, leaked_form):
    # Given: 예외 메시지에 소문자 hex, quote_plus, 인코딩된 serviceKey= 형태로 키가 들어 있고
    aioclient_mock.get(API_URL, exc=aiohttp.ClientError(f"boom {leaked_form} end"))
    session = async_get_clientsession(hass)

    # When: 조회가 실패하면
    with pytest.raises(SeoulBusApiError) as err:
        await async_fetch_station_items(session, DECODED_KEY, STATION_ID)

    # Then: 어떤 형태로도 키가 남지 않는다
    message = str(err.value)
    assert leaked_form not in message
    assert "abc" not in message.replace(MASK, "")


async def test_응답이_제한_시간_안에_오지_않으면_타임아웃임을_알_수_있다(hass, aioclient_mock):
    # Given: 서버 응답이 제한 시간 안에 오지 않고
    aioclient_mock.get(API_URL, exc=TimeoutError())
    session = async_get_clientsession(hass)

    # When: 조회하면
    with pytest.raises(SeoulBusApiError) as err:
        await async_fetch_station_items(session, DECODED_KEY, STATION_ID)

    # Then: 타임아웃이라는 것과 제한 시간이 메시지에 드러난다
    assert "15초" in str(err.value)


async def test_응답_일부를_자르는_경계에_키가_걸려도_키_앞부분이_남지_않는다(hass, aioclient_mock):
    # Given: 결과 코드 없는 응답에서 serviceKey= 없이 되풀이된 키가 앞부분 자르기(200자) 경계에 걸리면
    prefix = "<OpenAPI_ServiceResponse><returnAuthMsg>"
    padding = "x" * (200 - len(prefix) - 5)
    body = f"{prefix}{padding}{DECODED_KEY}</returnAuthMsg></OpenAPI_ServiceResponse>"
    aioclient_mock.get(API_URL, text=body)

    # When: 조회하면
    with pytest.raises(SeoulBusApiError) as excinfo:
        await async_fetch_station_items(async_get_clientsession(hass), DECODED_KEY, STATION_ID)

    # Then: 잘린 키 조각(앞 5자)도 메시지에 남지 않는다
    assert DECODED_KEY[:5] not in str(excinfo.value)
