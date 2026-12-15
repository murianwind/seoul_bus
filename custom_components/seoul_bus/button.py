from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.util import slugify
from .const import DOMAIN
from .entry_config import station_id as entry_station_id, station_name as entry_station_name

async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    station_id = entry_station_id(entry)
    station_name = entry_station_name(entry)
    
    async_add_entities([SeoulBusRefreshButton(coordinator, station_id, station_name)])

class SeoulBusRefreshButton(ButtonEntity):
    """즉시 업데이트를 트리거하는 버튼"""
    def __init__(self, coordinator, station_id, station_name):
        self._coordinator = coordinator
        self._station_id = station_id
        self._station_name = station_name
        
        # 엔티티 ID를 정류장 ID 기반 영문으로 생성 (예: button.seoul_bus_07267_refresh)
        self.entity_id = f"button.{DOMAIN}_{slugify(station_id)}_refresh"
        self._attr_name = f"{station_name} 새로고침"
        self._attr_unique_id = f"{DOMAIN}_{station_id}_refresh_button"
        self._attr_icon = "mdi:refresh"

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._station_id)},
            name=self._station_name,
            manufacturer="Seoul Bus",
        )

    async def async_press(self) -> None:
        """버튼을 누르면 코디네이터 데이터를 즉시 갱신합니다."""
        await self._coordinator.async_request_refresh()
