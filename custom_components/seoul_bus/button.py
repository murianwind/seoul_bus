from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import UpdateFailed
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
        """버튼을 누르면 스위치 상태와 관계없이 바로 한 번 조회합니다.

        정기 업데이트(스위치가 꺼져 있으면 조회하지 않음)와 따로, 누를 때마다 직접 조회하고
        결과를 코디네이터에 넣는다. 스위치가 꺼져 있으면 이 결과(by_button)는 다음 정기 업데이트
        (1분 뒤)까지 보이고, 그때 다시 '업데이트 대기중'이 된다. 실패하면 이전 값을 유지하고 오류를 알린다.
        """
        try:
            items = await self._coordinator.async_fetch_items()
        except UpdateFailed as err:
            raise HomeAssistantError(f"서울 버스 정보 새로고침 실패: {err}") from None
        self._coordinator.async_set_updated_data(
            {"status": "active", "items": items, "by_button": True}
        )
