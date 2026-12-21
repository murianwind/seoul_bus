"""레지스트리에 남은 버스 센서 이름에서 노선 번호를 꺼내는 규칙을 고정한다.

지금 이름은 노선 번호("2230")이고, 예전 버전은 "2230 (중랑구청)"처럼 정류장을 괄호로 붙였다.
알려진 한계: 노선 번호 자체가 괄호로 끝나면 예전 형식과 구분할 수 없어 마지막 괄호를 뗀다.
서울 버스 노선 번호에는 괄호가 없어 실제로는 생기지 않는다.
"""
import pytest
from homeassistant.helpers import entity_registry as er

from custom_components.seoul_bus.const import DOMAIN
from custom_components.seoul_bus.sensor import _last_known_name

from .conftest import make_entry

UNIQUE_ID = "seoul_bus_12121_bus_test"


@pytest.mark.parametrize(
    ("original_name", "expected"),
    [
        ("2230", "2230"),  # 지금 형식
        ("2230 (중랑구청)", "2230"),  # 예전 형식
        ("N16 (심야) (중랑구청)", "N16 (심야)"),  # 노선 이름에 괄호가 있어도 마지막 정류장 괄호만 뗀다
    ],
)
async def test_레지스트리_이름에서_노선_번호를_꺼낸다(hass, original_name, expected):
    # Given: 버스 센서가 이 이름으로 레지스트리에 남아 있으면
    entry = make_entry()
    entry.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    ent_reg.async_get_or_create(
        "sensor", DOMAIN, UNIQUE_ID, config_entry=entry, original_name=original_name
    )

    # When/Then: 노선 번호를 꺼내면 정류장 괄호만 떼어 낸다
    assert _last_known_name(ent_reg, UNIQUE_ID) == expected
