import logging
from homeassistant.components.sensor import SensorEntity, SensorDeviceClass
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.util import slugify
from .const import DOMAIN, CONF_STATION_ID, CONF_STATION_NAME, CONF_INCLUDE_BUSES

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    station_id = entry.data[CONF_STATION_ID]
    station_name = entry.data.get(CONF_STATION_NAME) or f"정류장 {station_id}"
    
    include_str = entry.options.get(CONF_INCLUDE_BUSES, entry.data.get(CONF_INCLUDE_BUSES, ""))
    include_targets = [x.strip() for x in include_str.split(",")] if include_str else []
    
    current_unique_ids = []
    ent_reg = er.async_get(hass) # 엔티티 레지스트리 객체
    
    status_id = f"{DOMAIN}_{station_id}_status_sensor"
    update_id = f"{DOMAIN}_{station_id}_last_update_sensor"
    current_unique_ids.extend([status_id, update_id])
    
    entities = [
        SeoulBusStationSensor(coordinator, entry, station_id, station_name, status_id),
        SeoulBusLastUpdateSensor(coordinator, entry, station_id, station_name, update_id)
    ]
    
    added_bus_ids = set()

    def add_bus_sensor(bus_id, item=None):
        bus_unique_id = _bus_unique_id(station_id, bus_id)
        if bus_unique_id in added_bus_ids:
            return
        entities.append(SeoulBusSensor(
            coordinator, entry, item, station_id, station_name, bus_unique_id, bus_id,
            _last_known_name(ent_reg, bus_unique_id),
        ))
        current_unique_ids.append(bus_unique_id)
        added_bus_ids.add(bus_unique_id)

    items = (coordinator.data or {}).get("items") or []
    if include_targets:
        for bus_id in include_targets:
            add_bus_sensor(bus_id)
    elif items:
        for item in items:
            add_bus_sensor(item.get("busRouteId"), item)
    else:
        # 운행 종료 등으로 목록이 비면 기존 버스 센서를 지우지 않고 그대로 다시 만든다.
        # 일부 노선만 온 경우(막차가 끝난 노선이 빠진 경우 등)에는 빠진 노선의 센서가
        # 아래에서 지워진다. 다음에 다시 불러올 때 그 노선이 오면 같은 entity_id로 다시 만들어진다.
        for bus_id in _registered_bus_ids(ent_reg, entry.entry_id, station_id):
            add_bus_sensor(bus_id)

    # 불필요 엔티티 삭제
    registered_entities = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    for entity_entry in registered_entities:
        if entity_entry.unique_id not in current_unique_ids:
            ent_reg.async_remove(entity_entry.entity_id)

    async_add_entities(entities)

_BUS_UNIQUE_ID_SUFFIX = "_bus_sensor"


def _bus_unique_id(station_id, bus_id):
    return f"{DOMAIN}_{station_id}_{bus_id}{_BUS_UNIQUE_ID_SUFFIX}"


def _last_known_name(ent_reg, bus_unique_id):
    """레지스트리에 남은 이름 "2230 (중랑구청)"에서 노선 번호 "2230"을 꺼낸다."""
    entity_id = ent_reg.async_get_entity_id("sensor", DOMAIN, bus_unique_id)
    existing = ent_reg.async_get(entity_id) if entity_id else None
    if existing and existing.original_name:
        return existing.original_name.split(" (")[0]
    return None


def _registered_bus_ids(ent_reg, entry_id, station_id):
    """이 항목으로 등록된 버스 센서들의 노선 ID."""
    prefix = f"{DOMAIN}_{station_id}_"
    return [
        entity.unique_id[len(prefix):-len(_BUS_UNIQUE_ID_SUFFIX)]
        for entity in er.async_entries_for_config_entry(ent_reg, entry_id)
        if entity.domain == "sensor"
        and entity.unique_id.startswith(prefix)
        and entity.unique_id.endswith(_BUS_UNIQUE_ID_SUFFIX)
    ]


class SeoulBusBase(CoordinatorEntity):
    def __init__(self, coordinator, entry, station_id, station_name):
        super().__init__(coordinator)
        self._station_id = station_id
        self._station_name = station_name

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._station_id)},
            name=self._station_name,
            manufacturer="Seoul Bus",
        )

class SeoulBusStationSensor(SeoulBusBase, SensorEntity):
    def __init__(self, coordinator, entry, station_id, station_name, unique_id):
        super().__init__(coordinator, entry, station_id, station_name)
        self.entity_id = f"sensor.{DOMAIN}_{slugify(station_id)}"
        self._attr_unique_id = unique_id
        self._attr_name = f"{station_name} 상태"
        self._attr_icon = "mdi:bus-stop-uncovered"

    @property
    def state(self):
        if getattr(self.coordinator, "api_enabled", False):
            return "운영중"
        return "업데이트 대기중"

class SeoulBusLastUpdateSensor(SeoulBusBase, SensorEntity):
    def __init__(self, coordinator, entry, station_id, station_name, unique_id):
        super().__init__(coordinator, entry, station_id, station_name)
        self.entity_id = f"sensor.{DOMAIN}_{slugify(station_id)}_last_update"
        self._attr_unique_id = unique_id
        self._attr_name = f"{station_name} 마지막 업데이트"
        self._attr_icon = "mdi:clock-check-outline"
        self._attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self):
        return getattr(self.coordinator, "last_update_success_time", None)

class SeoulBusSensor(SeoulBusBase, SensorEntity):
    def __init__(self, coordinator, entry, item, station_id, station_name, unique_id, bus_route_id, last_known_nm=None):
        super().__init__(coordinator, entry, station_id, station_name)
        self._bus_route_id = bus_route_id
        # 메모리에 노선번호 저장 (API 데이터 우선 > 레지스트리 기록 우선 > 없으면 ID)
        self._rt_nm = (item.get("rtNm") if item else None) or last_known_nm
        
        self.entity_id = f"sensor.{DOMAIN}_{slugify(station_id)}_{slugify(self._bus_route_id)}"
        self._attr_unique_id = unique_id
        self._attr_icon = "mdi:bus-side"

    @property
    def name(self):
        # 실시간 데이터에서 노선명 업데이트 및 캐싱
        items = self.coordinator.data.get("items", [])
        for item in items:
            if item.get("busRouteId") == self._bus_route_id:
                new_rt_nm = item.get("rtNm")
                if new_rt_nm:
                    self._rt_nm = new_rt_nm
                    break
        
        display_nm = self._rt_nm if self._rt_nm else self._bus_route_id
        return f"{display_nm} ({self._station_name})"

    @property
    def state(self):
        if not getattr(self.coordinator, "api_enabled", False):
            return "업데이트 대기중"
            
        data = self.coordinator.data or {}
        items = data.get("items", [])
        
        for item in items:
            if item.get("busRouteId") == self._bus_route_id:
                return item.get("arrmsg1")
        return "정보 없음"
