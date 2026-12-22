"""서울특별시 정류소정보조회 API(getStationByUid) 호출과 응답 해석."""
from __future__ import annotations

import asyncio
import re
from urllib.parse import quote, quote_plus, unquote

import aiohttp
import xmltodict
from yarl import URL

# 활용가이드(2025-09-24)의 전송 레벨 암호화는 "SSL 없음"이라 http 주소만 제공된다.
API_URL = "http://ws.bus.go.kr/api/rest/stationinfo/getStationByUid"
REQUEST_TIMEOUT_SECONDS = 15
MASK = "********"
_SNIPPET_LENGTH = 200
# serviceKey= 와 그 인코딩 형태(serviceKey%3D) 뒤의 값
_SERVICE_KEY_IN_TEXT = re.compile(r"(serviceKey(?:=|%3D))[^&\s'\"<>)]*", re.IGNORECASE)
# 퍼센트 인코딩에서 그대로 둘 수 있는 문자 조합 (aiohttp/yarl, quote 등 구현마다 다름)
_SAFE_CHAR_SETS = ("", "/", "+", "+/")
# 결과 코드(msgHeader.headerCd): 0 정상, 3 정류소 없음, 4 노선 없음, 8 운행 종료. 나머지는 오류다.
RESULT_OK = "0"
RESULT_STATION_NOT_FOUND = "3"
RESULT_EMPTY_CODES = frozenset({"4", "8"})


class SeoulBusApiError(Exception):
    """API 키를 가린 메시지만 담는 오류.

    str(err)은 로그용으로 응답 원문 일부까지 담고, summary는 화면에 보여 줄 짧은 이유만 담는다.
    """

    def __init__(self, message: str, summary: str | None = None) -> None:
        super().__init__(message)
        self.summary = summary or message


class SeoulBusStationNotFound(SeoulBusApiError):
    """결과 코드 3: 그 정류장 번호(ARS-ID)를 찾을 수 없다."""


def normalize_service_key(api_key: str) -> str:
    """인코딩 키와 디코딩 키 중 무엇을 넣어도 디코딩된 키 하나로 맞춘다."""
    return unquote((api_key or "").strip())


def _key_forms(api_key: str) -> set[str]:
    """키가 문자열에 나타날 수 있는 형태들."""
    raw = (api_key or "").strip()
    forms: set[str] = set()
    for key in {raw, normalize_service_key(api_key)}:
        forms.add(key)
        forms.add(key.replace("+", " "))
        forms.add(quote_plus(key))
        forms.update(quote(key, safe=safe) for safe in _SAFE_CHAR_SETS)
        forms.add(URL(API_URL).with_query({"serviceKey": key}).raw_query_string.split("=", 1)[1])
    return {form for form in forms if form}


def mask_service_key(text: str, api_key: str) -> str:
    """문자열에 들어 있을 수 있는 키의 모든 형태를 가린다.

    퍼센트 인코딩의 대소문자(%2B/%2b) 차이도 가리도록 대소문자를 구분하지 않는다.
    """
    masked = _SERVICE_KEY_IN_TEXT.sub(rf"\g<1>{MASK}", text)
    forms = sorted(_key_forms(api_key), key=len, reverse=True)
    if not forms:
        return masked
    pattern = re.compile("|".join(re.escape(form) for form in forms), re.IGNORECASE)
    return pattern.sub(MASK, masked)


async def async_fetch_station_items(
    session: aiohttp.ClientSession, api_key: str, station_id: str
) -> list[dict]:
    """정류장의 도착 예정 노선 목록(itemList)을 돌려준다."""
    params = {"serviceKey": normalize_service_key(api_key), "arsId": (station_id or "").strip()}

    def fail(
        summary: str, detail: str = "", error_type: type[SeoulBusApiError] = SeoulBusApiError
    ) -> SeoulBusApiError:
        """summary는 짧은 이유, detail은 로그에만 덧붙일 원문(예외 내용·응답 일부)."""
        return error_type(mask_service_key(summary + detail, api_key), mask_service_key(summary, api_key))

    try:
        async with asyncio.timeout(REQUEST_TIMEOUT_SECONDS):
            async with session.get(API_URL, params=params) as response:
                status = response.status
                text = await response.text()
    except TimeoutError:
        raise fail(f"API 응답 시간 초과({REQUEST_TIMEOUT_SECONDS}초)") from None
    except Exception as err:  # noqa: BLE001 - 어떤 예외든 키를 가린 메시지로 바꾼다
        # 원래 예외에는 키가 든 주소가 있을 수 있어 체인에 남기지 않고, 타입 이름만 남긴다.
        raise fail(f"API 요청 실패({type(err).__name__})", f": {err}") from None

    # 키를 먼저 가린 뒤 자른다. 자른 뒤 가리면 경계에 걸린 키 조각이 남는다.
    snippet = mask_service_key(text, api_key)[:_SNIPPET_LENGTH]
    if status != 200:
        raise fail(f"API HTTP {status}", f": {snippet!r}")
    if not text.strip().startswith("<"):
        raise fail("XML이 아닌 응답", f": {snippet!r}")
    try:
        data = xmltodict.parse(text)
    except Exception as err:  # noqa: BLE001
        raise fail(f"XML 해석 실패({type(err).__name__})", f": {err} | raw={snippet!r}") from None

    result = data.get("ServiceResult") or {}
    header = result.get("msgHeader") or {}
    code = str(header.get("headerCd") or "").strip()
    if code in RESULT_EMPTY_CODES:
        return []
    if code != RESULT_OK:
        message = (header.get("headerMsg") or "").strip()
        error_type = SeoulBusStationNotFound if code == RESULT_STATION_NOT_FOUND else SeoulBusApiError
        # 결과 코드가 없는 다른 구조의 XML(인증 오류 응답 등)도 원인을 알 수 있게 응답 일부를 로그에만 남긴다.
        raise fail(
            f"API 결과 코드 {code or '없음'}" + (f": {message}" if message else ""),
            f" | raw={snippet!r}",
            error_type=error_type,
        )

    items = (result.get("msgBody") or {}).get("itemList") or []
    return items if isinstance(items, list) else [items]
