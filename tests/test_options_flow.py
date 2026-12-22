"""옵션 화면이 저장된 값을 어떻게 보여 주고 저장하는지 고정한다 (보안 점검, #21, #22)."""
from custom_components.seoul_bus.const import CONF_INCLUDE_BUSES, CONF_STATION_NAME, DOMAIN

from .conftest import API_URL, DECODED_KEY, STATION_ID, item_xml, make_entry, ok_xml, result_xml

ROUTE_ID = "100100344"
NEW_KEY = "new+key/123=="


async def _setup(hass, aioclient_mock, **extra):
    aioclient_mock.get(API_URL, text=ok_xml(item_xml(ROUTE_ID, "7211")))
    entry = make_entry(**extra)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _field(result, name):
    return next(key for key in result["data_schema"].schema if str(key) == name)


def _suggested(result, name):
    return (_field(result, name).description or {}).get("suggested_value")


async def _open_options(hass, entry):
    return await hass.config_entries.options.async_init(entry.entry_id)


async def test_옵션_화면을_열어도_저장된_API_키는_폼에_담기지_않는다(hass, aioclient_mock):
    # Given: API 키가 저장된 정류장이 있고
    entry = await _setup(hass, aioclient_mock)

    # When: 옵션 화면을 열면
    result = await _open_options(hass, entry)

    # Then: API 키 칸에는 기본값도 제안값도 없어 키가 브라우저로 가지 않는다
    api_key = _field(result, "api_key")
    assert not callable(getattr(api_key, "default", None))
    assert _suggested(result, "api_key") is None
    for key in result["data_schema"].schema:
        assert DECODED_KEY not in repr(key.description)
        if callable(getattr(key, "default", None)):
            assert key.default() != DECODED_KEY


async def test_옵션_화면은_이름과_노선_필터를_제안값으로만_채운다(hass, aioclient_mock):
    # Given: 이름과 노선 필터를 넣어 설정한 정류장이 있고
    entry = await _setup(hass, aioclient_mock, **{CONF_INCLUDE_BUSES: ROUTE_ID})

    # When: 옵션 화면을 열면
    result = await _open_options(hass, entry)

    # Then: 두 칸은 지금 값을 제안값으로 보여 주고, 기본값은 없다
    assert _suggested(result, CONF_STATION_NAME) == "불광역"
    assert _suggested(result, CONF_INCLUDE_BUSES) == ROUTE_ID
    for name in (CONF_STATION_NAME, CONF_INCLUDE_BUSES):
        assert not callable(getattr(_field(result, name), "default", None))


async def test_이름과_노선_필터_칸을_지워_키_없이_제출하면_빈값으로_저장된다(hass, aioclient_mock):
    # Given: 처음 설정에서 이름과 노선 필터를 넣은 정류장이 있고
    entry = await _setup(hass, aioclient_mock, **{CONF_INCLUDE_BUSES: ROUTE_ID})

    # When: 옵션 화면에서 두 칸을 지워 화면이 키를 빼고 제출하면
    result = await _open_options(hass, entry)
    await hass.config_entries.options.async_configure(result["flow_id"], user_input={})
    await hass.async_block_till_done()

    # Then: 처음 값이 되살아나지 않고 빈값으로 저장되어, 기본 이름과 전체 노선을 쓴다
    assert entry.options[CONF_STATION_NAME] == ""
    assert entry.options[CONF_INCLUDE_BUSES] == ""
    assert entry.options["api_key"] == DECODED_KEY
    assert hass.states.get(f"switch.{DOMAIN}_{STATION_ID}_api_active").name == f"정류장 {STATION_ID} 업데이트 활성화"


async def test_API_키에_공백만_넣으면_기존_키를_유지한다(hass, aioclient_mock):
    # Given: 정류장이 설정돼 있고
    entry = await _setup(hass, aioclient_mock)
    calls_before = aioclient_mock.call_count

    # When: API 키 칸에 공백만 넣어 저장하면
    result = await _open_options(hass, entry)
    await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"api_key": "   ", CONF_STATION_NAME: "불광역"}
    )
    await hass.async_block_till_done()

    # Then: 기존 키를 그대로 쓰고, 시험 조회 없이 다시 불러온다
    assert entry.options["api_key"] == DECODED_KEY
    reload_calls = [url for _, url, _, _ in aioclient_mock.mock_calls[calls_before:]]
    assert all(url.query["serviceKey"] == DECODED_KEY for url in reload_calls)


async def test_새_API_키는_시험_조회가_성공해야_저장되고_앞뒤_공백은_지운다(hass, aioclient_mock):
    # Given: 정류장이 설정돼 있고
    entry = await _setup(hass, aioclient_mock)
    calls_before = aioclient_mock.call_count

    # When: 앞뒤 공백이 있는 새 키를 넣어 저장하면
    result = await _open_options(hass, entry)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"api_key": f" {NEW_KEY} ", CONF_STATION_NAME: "불광역"}
    )
    await hass.async_block_till_done()

    # Then: 새 키로 먼저 시험 조회하고, 공백을 지운 키를 저장한다
    first_call = aioclient_mock.mock_calls[calls_before][1]
    assert first_call.query["serviceKey"] == NEW_KEY
    assert first_call.query["arsId"] == STATION_ID
    assert result["type"] == "create_entry"
    assert entry.options["api_key"] == NEW_KEY


async def test_새_API_키의_시험_조회가_실패하면_저장하지_않고_오류를_보여준다(hass, aioclient_mock):
    # Given: 정류장이 설정돼 있고, 새 키로는 인증 오류(결과 코드 30)가 나면
    entry = await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL, text=result_xml("30", "등록되지 않은 키"))

    # When: 새 키를 넣어 저장하면
    result = await _open_options(hass, entry)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"api_key": NEW_KEY, CONF_STATION_NAME: "연신내역", CONF_INCLUDE_BUSES: ""}
    )

    # Then: 폼에 연결 오류와 이유를 보여 주고, 기존 키와 옵션은 바뀌지 않으며, 입력한 이름은 칸에 남는다
    assert result["type"] == "form"
    assert result["errors"] == {"base": "cannot_connect"}
    assert "30" in result["description_placeholders"]["error"]
    assert NEW_KEY not in result["description_placeholders"]["error"]
    assert entry.options == {}
    assert _suggested(result, CONF_STATION_NAME) == "연신내역"
    assert _suggested(result, "api_key") is None


async def test_기존과_같은_키를_다시_넣으면_시험_조회하지_않는다(hass, aioclient_mock):
    # Given: 정류장이 설정돼 있고 조회가 지금은 실패하더라도
    entry = await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL, text=result_xml("30", "일시 오류"))

    # When: 같은 키(인코딩 형태)를 다시 넣어 저장하면
    result = await _open_options(hass, entry)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"api_key": "abc%2Bdef%2Fghi%3D%3D", CONF_STATION_NAME: "불광역"}
    )

    # Then: 시험 조회 없이 저장한다
    assert result["type"] == "create_entry"


async def test_새_키가_실패한_뒤_키_칸을_비우고_다시_내면_기존_키로_이름만_저장된다(hass, aioclient_mock):
    # Given: 새 키의 시험 조회가 실패해 오류 폼이 떠 있고
    entry = await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL, text=result_xml("30", "등록되지 않은 키"))
    result = await _open_options(hass, entry)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"api_key": NEW_KEY, CONF_STATION_NAME: "연신내역"}
    )
    assert result["type"] == "form"

    # When: API 키 칸을 비우고 이름은 그대로 두어 다시 제출하면
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL, text=ok_xml(item_xml(ROUTE_ID, "7211")))
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={CONF_STATION_NAME: "연신내역"}
    )
    await hass.async_block_till_done()

    # Then: 기존 키가 유지되고, 함께 바꾼 이름이 저장된다
    assert result["type"] == "create_entry"
    assert entry.options["api_key"] == DECODED_KEY
    assert entry.options[CONF_STATION_NAME] == "연신내역"


async def test_새_키로_운행_종료_빈_목록이_와도_저장된다(hass, aioclient_mock):
    # Given: 정류장이 설정돼 있고, 새 키로 조회하면 운행 종료(결과 코드 8)로 빈 목록이 오면
    entry = await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL, text=result_xml("8", "운행 종료"))

    # When: 새 키를 넣어 저장하면
    result = await _open_options(hass, entry)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input={"api_key": NEW_KEY, CONF_STATION_NAME: "불광역"}
    )
    await hass.async_block_till_done()

    # Then: 정류장은 있으므로 새 키를 저장한다
    assert result["type"] == "create_entry"
    assert entry.options["api_key"] == NEW_KEY
