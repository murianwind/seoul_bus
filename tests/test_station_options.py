"""옵션의 정류장 정보와 조회·엔티티가 같은 정류장을 가리키는지 고정한다 (#2)."""
from homeassistant.helpers import device_registry as dr

from custom_components.seoul_bus.const import (
    CONF_INCLUDE_BUSES,
    CONF_STATION_ID,
    CONF_STATION_NAME,
    DOMAIN,
)

from .conftest import API_URL, DECODED_KEY, STATION_ID, item_xml, make_entry, ok_xml

ROUTE_ID = "100100344"
ROUTE_NUMBER = "7211"


async def _setup(hass, aioclient_mock, options=None, **extra):
    aioclient_mock.get(API_URL, text=ok_xml(item_xml(ROUTE_ID, ROUTE_NUMBER)))
    entry = make_entry(**extra)
    entry.add_to_hass(hass)
    if options is not None:
        hass.config_entries.async_update_entry(entry, options=options)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _entity_names(hass):
    return {
        "status": hass.states.get(f"sensor.{DOMAIN}_{STATION_ID}").name,
        "last_update": hass.states.get(f"sensor.{DOMAIN}_{STATION_ID}_last_update").name,
        "bus": hass.states.get(f"sensor.{DOMAIN}_{STATION_ID}_{ROUTE_ID}").name,
        "switch": hass.states.get(f"switch.{DOMAIN}_{STATION_ID}_api_active").name,
        "button": hass.states.get(f"button.{DOMAIN}_{STATION_ID}_refresh").name,
    }


async def test_옵션_화면에는_정류장_번호_입력칸이_없다(hass, aioclient_mock):
    # Given: 정류장을 설정해 두었고
    entry = await _setup(hass, aioclient_mock)

    # When: 옵션 화면을 열면
    result = await hass.config_entries.options.async_init(entry.entry_id)

    # Then: 정류장 번호는 바꿀 수 없고, 이름·API 키·노선 필터는 바꿀 수 있다
    fields = {str(key) for key in result["data_schema"].schema}
    assert CONF_STATION_ID not in fields
    assert {"api_key", CONF_STATION_NAME, CONF_INCLUDE_BUSES} <= fields


async def test_예전_버전이_옵션에_남긴_정류장_번호는_조회에_쓰지_않는다(hass, aioclient_mock):
    # Given: 예전 버전에서 옵션으로 다른 정류장 번호를 저장해 둔 항목이면
    await _setup(hass, aioclient_mock, options={CONF_STATION_ID: "99999"})

    # When: 설정하면서 정류장 정보를 조회할 때
    _, url, _, _ = aioclient_mock.mock_calls[-1]

    # Then: 엔티티와 같은 처음 설정한 정류장 번호로 조회한다
    assert url.query["arsId"] == STATION_ID


async def test_옵션에서_바꾼_정류장_이름이_모든_엔티티와_기기_이름에_쓰인다(hass, aioclient_mock):
    # Given: 처음 이름은 불광역인데 옵션에서 연신내역으로 바꿨으면
    entry = await _setup(hass, aioclient_mock, options={CONF_STATION_NAME: "연신내역"})

    # Then: 상태·마지막 업데이트·버스 센서·스위치·버튼과 기기가 모두 새 이름을 쓴다
    assert _entity_names(hass) == {
        "status": "연신내역 상태",
        "last_update": "연신내역 마지막 업데이트",
        "bus": f"연신내역 {ROUTE_NUMBER}",
        "switch": "연신내역 업데이트 활성화",
        "button": "연신내역 새로고침",
    }
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, STATION_ID), entry.entry_id)
    assert device.name == "연신내역"
    assert entry.unique_id == STATION_ID


async def test_옵션에서_이름을_비우면_정류장_번호로_된_기본_이름을_쓴다(hass, aioclient_mock):
    # Given: 옵션에서 이름을 빈칸(공백)으로 저장했으면
    await _setup(hass, aioclient_mock, options={CONF_STATION_NAME: "  "})

    # Then: 처음 이름 대신 "정류장 12121"을 쓴다
    assert _entity_names(hass)["status"] == f"정류장 {STATION_ID} 상태"


async def test_옵션을_저장하면_이름이_바로_반영되고_정류장_번호는_옵션에_남지_않는다(hass, aioclient_mock):
    # Given: 예전 정류장 번호가 옵션에 남아 있는 항목에서
    entry = await _setup(hass, aioclient_mock, options={CONF_STATION_ID: "99999"})

    # When: 옵션 화면에서 이름만 바꿔 저장하면
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={"api_key": "", CONF_STATION_NAME: "연신내역", CONF_INCLUDE_BUSES: ""},
    )
    await hass.async_block_till_done()

    # Then: 옵션에서 정류장 번호가 빠지고, API 키는 그대로이며, 다시 불러온 엔티티가 새 이름을 쓴다
    assert CONF_STATION_ID not in entry.options
    assert entry.options["api_key"] == DECODED_KEY
    assert _entity_names(hass)["switch"] == "연신내역 업데이트 활성화"



async def test_예전_옵션에_다른_정류장_번호가_남아_있으면_경고_로그를_남긴다(hass, aioclient_mock, caplog):
    # Given: 예전 버전에서 옵션으로 다른 정류장 번호를 저장해 둔 항목이면
    # When: 설정하면
    await _setup(hass, aioclient_mock, options={CONF_STATION_ID: "99999"})

    # Then: 옵션의 번호를 쓰지 않고 처음 번호로 조회한다는 경고를 한 번 남긴다
    warnings = [r for r in caplog.records if r.levelname == "WARNING" and "99999" in r.getMessage()]
    assert len(warnings) == 1
    assert STATION_ID in warnings[0].getMessage()


async def test_옵션의_정류장_번호가_처음과_같으면_경고하지_않는다(hass, aioclient_mock, caplog):
    # Given: 옵션에 남은 정류장 번호가 처음 번호와 같으면
    # When: 설정하면
    await _setup(hass, aioclient_mock, options={CONF_STATION_ID: STATION_ID})

    # Then: 정류장 번호 경고는 없다
    assert not [r for r in caplog.records if r.levelname == "WARNING" and "정류장 번호" in r.getMessage()]


async def test_이름_칸을_그대로_두고_다른_옵션만_바꾸면_처음_이름이_유지된다(hass, aioclient_mock):
    # Given: 처음 설정 때 이름을 불광역으로 넣었고
    entry = await _setup(hass, aioclient_mock)

    # When: 옵션 화면에서 이름 칸은 채워진 기존 값 그대로 두고 노선 필터만 바꿔 저장하면
    result = await hass.config_entries.options.async_init(entry.entry_id)
    defaults = {
        str(key): key.default() for key in result["data_schema"].schema if callable(getattr(key, "default", None))
    }
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={"api_key": "", CONF_STATION_NAME: defaults[CONF_STATION_NAME], CONF_INCLUDE_BUSES: ROUTE_ID},
    )
    await hass.async_block_till_done()

    # Then: 다시 불러온 엔티티는 처음 이름을 그대로 쓴다
    assert defaults[CONF_STATION_NAME] == "불광역"
    assert hass.states.get(f"switch.{DOMAIN}_{STATION_ID}_api_active").name == "불광역 업데이트 활성화"


async def test_옵션에서_이름을_바꾸면_새_기기를_만들지_않고_같은_기기의_이름만_바뀐다(hass, aioclient_mock):
    # Given: 불광역으로 설정되어 기기가 하나 있고
    entry = await _setup(hass, aioclient_mock)
    dev_reg = dr.async_get(hass)
    before = dev_reg.async_get_device_by_identifier((DOMAIN, STATION_ID), entry.entry_id)

    # When: 옵션에서 이름을 연신내역으로 바꿔 저장하면
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={"api_key": "", CONF_STATION_NAME: "연신내역", CONF_INCLUDE_BUSES: ""},
    )
    await hass.async_block_till_done()

    # Then: 기기는 여전히 하나이고 같은 기기의 이름만 바뀐다
    devices = dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
    assert [d.id for d in devices] == [before.id]
    assert devices[0].name == "연신내역"


async def test_옵션에서_새_API_키로_바꾸면_다시_불러온_뒤_새_키로_조회한다(hass, aioclient_mock):
    # Given: 기존 키로 설정된 정류장이 있고
    entry = await _setup(hass, aioclient_mock)
    new_key = "new+key/123=="
    calls_before_save = aioclient_mock.call_count

    # When: 키가 노출돼 재발급받은 새 키를 옵션에서 입력해 저장하면
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={"api_key": new_key, CONF_STATION_NAME: "불광역", CONF_INCLUDE_BUSES: ""},
    )
    await hass.async_block_till_done()

    # Then: 항목이 다시 불러와지고, 그 뒤의 조회 요청은 새 키를 serviceKey로 쓴다
    calls_after_save = [url for _, url, _, _ in aioclient_mock.mock_calls[calls_before_save:]]
    assert calls_after_save, "옵션 저장 뒤 다시 불러오면서 조회해야 한다"
    assert calls_after_save[-1].query["serviceKey"] == new_key
    assert entry.options["api_key"] == new_key
