import logging

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from .const import DOMAIN, CONF_STATION_ID
from .coordinator import SeoulBusCoordinator
from .entry_config import station_id as entry_station_id

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR, Platform.BUTTON, Platform.SWITCH]

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    _warn_stale_station_option(entry)

    coordinator = SeoulBusCoordinator(hass, entry)
    # 첫 갱신은 스위치와 관계없이 조회해 센서 목록을 만든다. 스위치 상태는 스위치의 상태 복원이 넣는다.
    # 첫 조회가 실패해도(API 장애·키 오류) 설정은 계속한다. 스위치·버튼이 없으면 자동화가 멈추고,
    # 스위치를 꺼 둔 사용자에게도 설정 재시도마다 API를 부르게 된다.
    # data가 없으면 버스 센서는 노선 필터나 레지스트리에서 만들고 사용할 수 없음으로 시작한다.
    # 스위치가 켜져 있으면 다음 조회가 성공할 때까지, 꺼져 있으면 API를 부르지 않는 다음 정기 갱신에서 대기 상태가 된다.
    await coordinator.async_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        domain_data = hass.data.get(DOMAIN, {})
        domain_data.pop(entry.entry_id, None)
        if not domain_data:
            hass.data.pop(DOMAIN, None)
    return unloaded


def _warn_stale_station_option(entry: ConfigEntry) -> None:
    """예전 버전이 옵션에 다른 정류장 번호를 남겼으면, 이제 쓰지 않는다고 알린다."""
    stale = str(entry.options.get(CONF_STATION_ID) or "").strip()
    current = str(entry_station_id(entry)).strip()
    if stale and stale != current:
        _LOGGER.warning(
            "옵션에 저장된 정류장 번호 %s는 더 이상 쓰지 않고, 처음 설정한 정류장 번호 %s로 조회합니다. "
            "%s 정류장을 보려면 통합구성요소를 새로 추가하세요. 옵션을 한 번 저장하면 이 경고는 나오지 않습니다.",
            stale, current, stale,
        )
