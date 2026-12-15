"""설정 단계에서 정류장 번호 형식과 시험 호출로 입력값을 확인하는지 고정한다 (#6)."""
import json
from pathlib import Path
from unittest.mock import patch

import aiohttp
import pytest
from homeassistant.data_entry_flow import FlowResultType

from custom_components.seoul_bus.const import CONF_STATION_ID, CONF_STATION_NAME, DOMAIN

from .conftest import API_URL, DECODED_KEY, ENCODED_KEY, STATION_ID, item_xml, make_entry, ok_xml, result_xml

TRANSLATIONS = Path(__file__).parent.parent / "custom_components" / DOMAIN / "translations"


@pytest.fixture(autouse=True)
def _skip_entry_setup():
    """항목이 만들어진 뒤의 설정(첫 갱신 호출)은 빼고 설정 화면의 호출만 센다."""
    with patch("custom_components.seoul_bus.async_setup_entry", return_value=True):
        yield


async def _submit(hass, station_id, api_key=DECODED_KEY, name="불광역"):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    return await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={"api_key": api_key, CONF_STATION_ID: station_id, CONF_STATION_NAME: name},
    )


async def test_올바른_정류장_번호면_시험_호출_후_항목을_만들고_번호의_공백을_지운다(hass, aioclient_mock):
    # Given: 시험 호출이 정상 응답하고
    aioclient_mock.get(API_URL, text=ok_xml(item_xml("100100344", "7211")))

    # When: 앞뒤 공백이 있는 5자리 정류장 번호로 설정하면
    result = await _submit(hass, f" {STATION_ID} ")

    # Then: 그 번호로 한 번 시험 조회하고, 공백을 지운 번호로 항목을 만든다
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert aioclient_mock.call_count == 1
    _, url, _, _ = aioclient_mock.mock_calls[-1]
    assert url.query["arsId"] == STATION_ID
    assert result["data"][CONF_STATION_ID] == STATION_ID
    assert result["result"].unique_id == STATION_ID


@pytest.mark.parametrize("bad", ["1234", "123456", "12a45", "", "   "], ids=["4자리", "6자리", "문자섞임", "빈값", "공백만"])
async def test_정류장_번호가_5자리_숫자가_아니면_시험_호출_없이_다시_입력받는다(hass, aioclient_mock, bad):
    # Given / When: 형식이 틀린 정류장 번호로 설정하면
    result = await _submit(hass, bad)

    # Then: 정류장 번호 칸에 형식 오류를 보여 주고 API는 부르지 않는다
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_STATION_ID: "invalid_station_id"}
    assert aioclient_mock.call_count == 0


async def test_정류소를_찾을_수_없다는_결과면_정류장_번호_오류를_보여준다(hass, aioclient_mock):
    # Given: 시험 호출이 결과 코드 3(정류소를 찾을 수 없음)을 돌려주면
    aioclient_mock.get(API_URL, text=result_xml("3", "정류소를 찾을 수 없습니다"))

    # When: 설정하면
    result = await _submit(hass, "99999")

    # Then: 정류장 번호 칸에 '찾을 수 없음' 오류를 보여 준다
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_STATION_ID: "station_not_found"}


@pytest.mark.parametrize(
    "mock_kwargs",
    [
        {"text": result_xml("1", "시스템 오류가 발생하였습니다")},
        {"exc": aiohttp.ClientError(f"boom serviceKey={ENCODED_KEY}")},
    ],
    ids=["시스템오류", "네트워크오류"],
)
async def test_그_밖의_조회_실패면_연결_오류와_키를_가린_원인을_보여준다(hass, aioclient_mock, mock_kwargs):
    # Given: 시험 호출이 다른 이유로 실패하면
    aioclient_mock.get(API_URL, **mock_kwargs)

    # When: 설정하면
    result = await _submit(hass, STATION_ID)

    # Then: 연결 오류를 보여 주고, 원인 메시지에는 API 키가 없다
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    detail = result["description_placeholders"]["error"]
    assert detail
    for form in (DECODED_KEY, ENCODED_KEY):
        assert form not in detail


async def test_운행이_끝나_빈_목록이어도_정류장은_있으므로_항목을_만든다(hass, aioclient_mock):
    # Given: 시험 호출이 결과 코드 8(운행 종료)을 돌려주면
    aioclient_mock.get(API_URL, text=result_xml("8", "운행 종료되었습니다."))

    # When: 설정하면
    result = await _submit(hass, STATION_ID)

    # Then: 항목을 만든다
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_이미_추가한_정류장이면_공백이_있어도_중복으로_막는다(hass, aioclient_mock):
    # Given: 같은 정류장이 이미 추가되어 있으면
    make_entry().add_to_hass(hass)
    aioclient_mock.get(API_URL, text=ok_xml())

    # When: 공백을 붙인 같은 번호로 다시 추가하면
    result = await _submit(hass, f"{STATION_ID} ")

    # Then: 중복으로 중단하고 API는 부르지 않는다
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert aioclient_mock.call_count == 0


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_설정_오류_메시지가_번역_파일에_있다(lang):
    # Given / When: 번역 파일을 읽으면
    data = json.loads((TRANSLATIONS / f"{lang}.json").read_text(encoding="utf-8"))

    # Then: 설정 단계 오류 키와 원인 자리표시자가 모두 있다
    errors = data["config"]["error"]
    assert {"invalid_station_id", "station_not_found", "cannot_connect"} <= set(errors)
    assert "{error}" in errors["cannot_connect"]
    assert "already_configured" in data["config"]["abort"]


async def test_시험_조회에_실패한_창이_열려_있어도_같은_정류장으로_새로_설정할_수_있다(hass, aioclient_mock):
    # Given: 시험 조회가 실패해 폼이 다시 표시된 설정 창이 있고
    aioclient_mock.get(API_URL, text=result_xml("1", "시스템 오류가 발생하였습니다"))
    first = await _submit(hass, STATION_ID)
    assert first["errors"] == {"base": "cannot_connect"}

    # When: 같은 정류장 번호로 새 설정 창을 열어 제출하면
    second = await _submit(hass, STATION_ID)

    # Then: 진행 중인 창 때문에 중단되지 않고 폼을 보여 준다
    assert second["type"] is FlowResultType.FORM
    assert second["errors"] == {"base": "cannot_connect"}


async def test_시험_조회에_실패한_뒤_같은_창에서_다시_제출해_성공하면_항목을_만든다(hass, aioclient_mock):
    # Given: 첫 제출이 연결 오류로 끝났고
    aioclient_mock.get(API_URL, text=result_xml("1", "시스템 오류가 발생하였습니다"))
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    user_input = {"api_key": "wrong", CONF_STATION_ID: STATION_ID, CONF_STATION_NAME: "불광역"}
    failed = await hass.config_entries.flow.async_configure(result["flow_id"], user_input=user_input)
    assert failed["errors"] == {"base": "cannot_connect"}

    # When: 같은 창에서 올바른 키로 다시 제출해 조회가 성공하면
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL, text=ok_xml())
    done = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={**user_input, "api_key": DECODED_KEY}
    )

    # Then: 항목을 만든다
    assert done["type"] is FlowResultType.CREATE_ENTRY
    assert done["data"]["api_key"] == DECODED_KEY


async def test_오류로_다시_보여_준_폼에는_입력값이_채워지고_API_키는_비어_있다(hass, aioclient_mock):
    # Given / When: 첫 제출이 오류로 끝나면
    aioclient_mock.get(API_URL, text=result_xml("1", "시스템 오류가 발생하였습니다"))
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    failed = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={"api_key": DECODED_KEY, CONF_STATION_ID: STATION_ID, CONF_STATION_NAME: "불광역", "include_buses": "7211"},
    )

    # Then: 정류장 번호·이름·버스 목록은 채워지고 API 키 칸에는 기본값이 없다
    defaults = {str(key): key.default() for key in failed["data_schema"].schema if callable(getattr(key, "default", None))}
    assert defaults[CONF_STATION_ID] == STATION_ID
    assert defaults[CONF_STATION_NAME] == "불광역"
    assert defaults["include_buses"] == "7211"
    assert "api_key" not in defaults


async def test_응답_본문으로_실패하면_화면에는_응답_원문_없이_이유만_보여준다(hass, aioclient_mock):
    # Given: 시험 조회가 HTML 오류 페이지를 돌려주면
    aioclient_mock.get(API_URL, status=500, text="<html><body>Internal Server Error detail</body></html>")

    # When: 설정하면
    result = await _submit(hass, STATION_ID)

    # Then: 화면의 원인에는 HTTP 상태만 있고 응답 본문은 없다
    assert result["errors"] == {"base": "cannot_connect"}
    detail = result["description_placeholders"]["error"]
    assert "500" in detail
    assert "Internal Server Error" not in detail
