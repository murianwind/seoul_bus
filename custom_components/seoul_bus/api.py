"""서울특별시 정류소정보조회 API(getStationByUid) 호출과 응답 해석."""
from __future__ import annotations

import asyncio
import re
from urllib.parse import quote, unquote

import aiohttp
import xmltodict
from yarl import URL

# 활용가이드(2025-09-24)의 전송 레벨 암호화는 "SSL 없음"이라 http 주소만 제공된다.
API_URL = "http://ws.bus.go.kr/api/rest/stationinfo/getStationByUid"
REQUEST_TIMEOUT_SECONDS = 15
MASK = "********"
_SNIPPET_LENGTH = 200
_SERVICE_KEY_IN_TEXT = re.compile(r"(serviceKey=)[^&\s'\"<>)]*", re.IGNORECASE)


class SeoulBusApiError(Exception):
    """API 키를 가린 메시지만 담는 오류."""


def normalize_service_key(api_key: str) -> str:
    """인코딩 키와 디코딩 키 중 무엇을 넣어도 디코딩된 키 하나로 맞춘다."""
    return unquote((api_key or "").strip())


def mask_service_key(text: str, api_key: str) -> str:
    """문자열에 들어 있을 수 있는 키의 모든 형태를 가린다."""
    key = normalize_service_key(api_key)
    masked = _SERVICE_KEY_IN_TEXT.sub(rf"\g<1>{MASK}", text)
    if not key:
        return masked
    forms = {
        (api_key or "").strip(),
        key,
        quote(key, safe=""),
        quote(key, safe="/"),
        URL(API_URL).with_query({"serviceKey": key}).raw_query_string.split("=", 1)[1],
    }
    for form in sorted(filter(None, forms), key=len, reverse=True):
        masked = masked.replace(form, MASK)
    return masked


async def async_fetch_station_items(
    session: aiohttp.ClientSession, api_key: str, station_id: str
) -> list[dict]:
    """정류장의 도착 예정 노선 목록(itemList)을 돌려준다."""
    params = {"serviceKey": normalize_service_key(api_key), "arsId": (station_id or "").strip()}

    def fail(message: str) -> SeoulBusApiError:
        return SeoulBusApiError(mask_service_key(message, api_key))

    try:
        async with asyncio.timeout(REQUEST_TIMEOUT_SECONDS):
            async with session.get(API_URL, params=params) as response:
                status = response.status
                text = await response.text()
    except Exception as err:  # noqa: BLE001 - 어떤 예외든 키를 가린 메시지로 바꾼다
        raise fail(f"API 요청 실패({type(err).__name__}): {err}") from None

    snippet = text[:_SNIPPET_LENGTH]
    if status != 200:
        raise fail(f"API HTTP {status}: {snippet!r}")
    if not text.strip().startswith("<"):
        raise fail(f"XML이 아닌 응답: {snippet!r}")
    try:
        data = xmltodict.parse(text)
    except Exception as err:  # noqa: BLE001
        raise fail(f"XML 해석 실패({type(err).__name__}): {err} | raw={snippet!r}") from None

    items = ((data.get("ServiceResult") or {}).get("msgBody") or {}).get("itemList") or []
    return items if isinstance(items, list) else [items]
