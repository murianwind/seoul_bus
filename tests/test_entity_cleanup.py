"""센서 플랫폼의 '불필요 엔티티 삭제'가 스위치·버튼을 지우지 않는지 고정한다."""
from homeassistant.helpers import entity_registry as er

from custom_components.seoul_bus import sensor
from custom_components.seoul_bus.const import CONF_INCLUDE_BUSES, DOMAIN

from .conftest import API_URL, STATION_ID, item_xml, make_entry, ok_xml

SWITCH_UNIQUE_ID = f"{DOMAIN}_{STATION_ID}_api_active_switch"
BUTTON_UNIQUE_ID = f"{DOMAIN}_{STATION_ID}_refresh_button"


async def test_센서_플랫폼이_정리할_때_스위치와_버튼은_지우지_않는다(hass, aioclient_mock):
    # Given: 스위치·버튼·센서가 모두 설정되어 있을 때
    aioclient_mock.get(API_URL, text=ok_xml(item_xml("100100344", "7211")))
    entry = make_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    ent_reg = er.async_get(hass)

    # When: 센서 플랫폼 설정(불필요 엔티티 정리 포함)이 스위치·버튼보다 늦게 돌면
    await sensor.async_setup_entry(hass, entry, lambda entities: None)
    await hass.async_block_till_done()

    # Then: 스위치·버튼의 등록 정보와 상태가 그대로 남는다
    for domain, unique_id in (("switch", SWITCH_UNIQUE_ID), ("button", BUTTON_UNIQUE_ID)):
        entity_id = ent_reg.async_get_entity_id(domain, DOMAIN, unique_id)
        assert entity_id is not None
        assert hass.states.get(entity_id) is not None


async def test_옵션이_있는_항목을_설정해도_스위치와_버튼이_생긴다(hass, aioclient_mock):
    # Given: 옵션을 저장해 둔 항목이면
    # (지금 HA 버전에서는 이 조건에서 스위치·버튼이 센서보다 먼저 등록되는 것이 관찰됐다.
    #  순서를 강제하지는 않으므로 보조 테스트이고, 순서는 위 테스트가 직접 호출로 고정한다)
    aioclient_mock.get(API_URL, text=ok_xml(item_xml("100100344", "7211")))
    entry = make_entry()
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options={CONF_INCLUDE_BUSES: ""})

    # When: 설정하면
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Then: 스위치와 버튼이 상태에 있다
    assert hass.states.get(f"switch.{DOMAIN}_{STATION_ID}_api_active") is not None
    assert hass.states.get(f"button.{DOMAIN}_{STATION_ID}_refresh") is not None


async def test_목록에서_빠진_예전_버스_센서는_여전히_지운다(hass, aioclient_mock):
    # Given: 예전에 있던 버스 센서가 등록돼 있고, 지금 응답에는 다른 노선만 오면
    aioclient_mock.get(API_URL, text=ok_xml(item_xml("100100344", "7211")))
    entry = make_entry()
    entry.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    stale = ent_reg.async_get_or_create(
        "sensor", DOMAIN, f"{DOMAIN}_{STATION_ID}_100100118_bus_sensor", config_entry=entry
    )

    # When: 설정하면
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Then: 빠진 노선 센서는 지워지고 응답에 온 노선 센서는 남는다
    assert ent_reg.async_get(stale.entity_id) is None
    assert ent_reg.async_get_entity_id("sensor", DOMAIN, f"{DOMAIN}_{STATION_ID}_100100344_bus_sensor")


async def test_센서_정리는_도메인으로만_거른다_목록에_없는_스위치_버튼도_남긴다(hass, aioclient_mock):
    # Given: 설정이 끝난 뒤 같은 config entry에 센서 목록에 없는 스위치·버튼·센서 등록 정보를 더 넣어 두고
    aioclient_mock.get(API_URL, text=ok_xml(item_xml("100100344", "7211")))
    entry = make_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    ent_reg = er.async_get(hass)
    extra = {
        domain: ent_reg.async_get_or_create(
            domain, DOMAIN, f"{DOMAIN}_{STATION_ID}_extra_{domain}", config_entry=entry
        ).entity_id
        for domain in ("switch", "button", "sensor")
    }

    # When: 센서 플랫폼 설정(불필요 엔티티 정리 포함)을 다시 돌리면
    await sensor.async_setup_entry(hass, entry, lambda entities: None)
    await hass.async_block_till_done()

    # Then: 스위치·버튼 등록 정보는 남고, 목록에 없는 센서만 지워진다
    assert ent_reg.async_get(extra["switch"]) is not None
    assert ent_reg.async_get(extra["button"]) is not None
    assert ent_reg.async_get(extra["sensor"]) is None
