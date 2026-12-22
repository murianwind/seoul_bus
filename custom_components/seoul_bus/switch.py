from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.util import slugify
from .const import DOMAIN
from .entry_config import station_id as entry_station_id, station_name as entry_station_name

async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    station_id = entry_station_id(entry)
    station_name = entry_station_name(entry)
    
    async_add_entities([SeoulBusActiveSwitch(coordinator, station_id, station_name)])

class SeoulBusActiveSwitch(SwitchEntity, RestoreEntity):
    """API 업데이트 활성화/비활성화를 제어하는 스위치"""
    def __init__(self, coordinator, station_id, station_name):
        self._coordinator = coordinator
        self._station_id = station_id
        self._station_name = station_name

        # 엔티티 ID를 정류장 ID 기반 영문으로 강제 설정 (한글 자동 생성 방지)
        self.entity_id = f"switch.{DOMAIN}_{slugify(station_id)}_api_active"
        self._attr_name = f"{station_name} 업데이트 활성화"
        self._attr_unique_id = f"{DOMAIN}_{station_id}_api_active_switch"
        self._attr_icon = "mdi:api"
        self._attr_is_on = False

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._station_id)},
            name=self._station_name,
            manufacturer="Seoul Bus",
        )

    async def async_added_to_hass(self) -> None:
        """이전 상태 복구"""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state:
            self._attr_is_on = last_state.state == "on"
            self._coordinator.api_enabled = self._attr_is_on
        self._coordinator.switch_restored = True
        # 플랫폼 설정 순서는 정해져 있지 않아 센서가 먼저 상태를 썼을 수 있으므로 복원한 상태를 알린다.
        if self._attr_is_on:
            self._coordinator.async_update_listeners()
        else:
            # 첫 조회는 스위치와 관계없이 'active'로 저장되므로, 꺼져 있으면 예전 값으로 표시한다.
            # 그래야 첫 정기 갱신 전에 스위치를 켜도 새 조회가 끝날 때까지 대기 상태로 보인다.
            self._coordinator.async_mark_waiting()

    async def async_turn_on(self, **kwargs):
        """스위치 ON: API 업데이트 활성화"""
        self._attr_is_on = True
        self._coordinator.api_enabled = True
        self._coordinator.async_update_listeners()
        await self._coordinator.async_request_refresh()
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        """스위치 OFF: API 업데이트 중단"""
        self._attr_is_on = False
        self._coordinator.api_enabled = False
        # 버튼으로 받은 결과도 예전 값으로 돌려, 버스 센서가 정류장 상태 센서처럼 바로 대기 상태가 되게 한다.
        self._coordinator.async_mark_waiting()
        self.async_write_ha_state()
