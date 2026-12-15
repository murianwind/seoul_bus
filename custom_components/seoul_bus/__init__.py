import logging
from datetime import datetime, timedelta

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.const import CONF_API_KEY, Platform
from homeassistant.util import dt as dt_util
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from .api import SeoulBusApiError, async_fetch_station_items
from .const import DOMAIN, CONF_INCLUDE_BUSES, CONF_STATION_ID
from .entry_config import station_id as entry_station_id
from .routes import matches_route, parse_bus_targets

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR, Platform.BUTTON, Platform.SWITCH]

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    _warn_stale_station_option(entry)

    async def async_fetch_items():
        """API를 한 번 불러 (필터를 적용한) 노선 목록을 돌려준다. 실패하면 UpdateFailed."""
        conf = {**entry.data, **entry.options}
        api_key = (conf[CONF_API_KEY] or "").strip()
        station_id = (entry_station_id(entry) or "").strip()

        if not api_key:
            raise UpdateFailed(
                "API 키가 비어 있습니다. 통합 구성 요소의 '옵션'에서 API 키를 다시 확인/저장해 주세요."
            )
        try:
            items = await async_fetch_station_items(
                async_get_clientsession(hass), api_key, station_id
            )
        except SeoulBusApiError as err:
            raise UpdateFailed(str(err)) from None

        # 2.3: 버스 필터링
        targets = parse_bus_targets(conf.get(CONF_INCLUDE_BUSES))
        if targets:
            items = [i for i in items if any(matches_route(i, t) for t in targets)]

        # 마지막 업데이트 시간 기록
        coordinator.last_update_success_time = dt_util.now()
        return items

    async def async_update_data():
        # 스위치가 꺼져있으면 API 호출을 건너뜀
        if not getattr(coordinator, "api_enabled", False):
            _LOGGER.debug("Seoul Bus update skipped: Switch is OFF")
            return {"status": "waiting", "items": coordinator.data.get("items", []) if coordinator.data else []}

        return {"status": "active", "items": await async_fetch_items()}

    coordinator = DataUpdateCoordinator(
        hass, _LOGGER, name=f"{DOMAIN}_{entry_station_id(entry)}",
        update_method=async_update_data,
        update_interval=timedelta(seconds=60),
    )
    
    # 최초 1회는 데이터를 강제로 불러와서 센서 목록을 생성하고 유지합니다.
    coordinator.api_enabled = True
    # 새로고침 버튼이 스위치 상태와 관계없이 한 번 조회할 때 쓴다 (정기 업데이트와 표시를 공유하지 않는다)
    coordinator.async_fetch_items = async_fetch_items
    coordinator.last_update_success_time = dt_util.now()
    
    await coordinator.async_config_entry_first_refresh()

    # 초기 데이터 확보 후 기본값은 OFF로 설정 (스위치의 RestoreEntity가 실제 저장된 값을 복구함)
    coordinator.api_enabled = False

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    
    entry.async_on_unload(entry.add_update_listener(lambda h, e: h.config_entries.async_reload(e.entry_id)))
    return True

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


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
