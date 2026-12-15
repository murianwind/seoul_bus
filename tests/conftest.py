"""공통 픽스처."""
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.seoul_bus.const import DOMAIN, CONF_STATION_ID, CONF_STATION_NAME

API_URL = "http://ws.bus.go.kr/api/rest/stationinfo/getStationByUid"
STATION_ID = "12121"

# 공공데이터포털이 주는 두 가지 형태의 같은 키
DECODED_KEY = "abc+def/ghi=="
ENCODED_KEY = "abc%2Bdef%2Fghi%3D%3D"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def result_xml(header_cd: str, header_msg: str, items_xml: str = "") -> str:
    return (
        f"<ServiceResult><comMsgHeader/><msgHeader><headerCd>{header_cd}</headerCd>"
        f"<headerMsg>{header_msg}</headerMsg><itemCount>0</itemCount></msgHeader>"
        f"<msgBody>{items_xml}</msgBody></ServiceResult>"
    )


def ok_xml(items_xml: str = "") -> str:
    return result_xml("0", "정상적으로 처리되었습니다.", items_xml)


def item_xml(bus_route_id: str, rt_nm: str, arrmsg1: str = "2분후[2번째 전]") -> str:
    return (
        f"<itemList><busRouteId>{bus_route_id}</busRouteId><rtNm>{rt_nm}</rtNm>"
        f"<arrmsg1>{arrmsg1}</arrmsg1></itemList>"
    )


def make_entry(api_key: str = DECODED_KEY, **extra) -> MockConfigEntry:
    data = {"api_key": api_key, CONF_STATION_ID: STATION_ID, CONF_STATION_NAME: "불광역"}
    data.update(extra)
    return MockConfigEntry(domain=DOMAIN, unique_id=STATION_ID, data=data)
