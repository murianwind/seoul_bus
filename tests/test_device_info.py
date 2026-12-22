"""기기 정보를 한곳에서 만들어 세 플랫폼이 함께 쓰는지 고정한다 (#28)."""
from pathlib import Path

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.seoul_bus.const import DOMAIN
from custom_components.seoul_bus.entry_config import station_device_info

from .conftest import API_URL, STATION_ID, item_xml, make_entry, ok_xml

COMPONENT = Path(__file__).parent.parent / "custom_components" / DOMAIN


def test_기기_정보는_entry_config에서만_만든다():
    # Given / When: 플랫폼 모듈의 소스를 보면
    builders = [
        path.name
        for path in COMPONENT.glob("*.py")
        if "DeviceInfo(" in path.read_text(encoding="utf-8")
    ]

    # Then: DeviceInfo를 직접 만드는 곳은 entry_config.py 하나뿐이다
    assert builders == ["entry_config.py"]


def test_기기_정보는_정류장_번호와_이름으로_만든다():
    # Given / When: 정류장 번호와 이름으로 기기 정보를 만들면
    info = station_device_info(STATION_ID, "불광역")

    # Then: 정류장 번호로 구분하고 이름과 제조사를 담는다
    assert info == {"identifiers": {(DOMAIN, STATION_ID)}, "name": "불광역", "manufacturer": "Seoul Bus"}


async def test_센서_버튼_스위치가_같은_기기_하나에_묶인다(hass, aioclient_mock):
    # Given / When: 정류장을 설정하면
    aioclient_mock.get(API_URL, text=ok_xml(item_xml("100100344", "7211")))
    entry = make_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Then: 기기는 하나이고, 모든 엔티티가 그 기기에 묶인다
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert len(devices) == 1
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert {e.domain for e in entities} == {"sensor", "button", "switch"}
    assert {e.device_id for e in entities} == {devices[0].id}
