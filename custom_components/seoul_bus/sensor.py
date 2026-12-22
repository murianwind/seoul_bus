import logging
from homeassistant.core import callback
from homeassistant.components.sensor import DOMAIN as SENSOR_DOMAIN, SensorEntity, SensorDeviceClass
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.util import slugify
from .const import DOMAIN, CONF_INCLUDE_BUSES
from .entry_config import station_id as entry_station_id, station_name as entry_station_name
from .routes import matches_route, parse_bus_targets

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    station_id = entry_station_id(entry)
    station_name = entry_station_name(entry)
    
    include_str = entry.options.get(CONF_INCLUDE_BUSES, entry.data.get(CONF_INCLUDE_BUSES, ""))
    include_targets = parse_bus_targets(include_str)
    
    current_unique_ids = []
    ent_reg = er.async_get(hass) # 엔티티 레지스트리 객체
    
    status_id = f"{DOMAIN}_{station_id}_status_sensor"
    update_id = f"{DOMAIN}_{station_id}_last_update_sensor"
    current_unique_ids.extend([status_id, update_id])
    
    entities = [
        SeoulBusStationSensor(coordinator, station_id, station_name, status_id),
        SeoulBusLastUpdateSensor(coordinator, station_id, station_name, update_id)
    ]
    
    added_bus_ids = set()
    # 만든 버스 센서의 식별자(노선 ID나 노선 번호)
    added_route_targets: list[str] = []

    def build_bus_sensor(bus_id, item=None):
        """처음 보는 노선이면 센서를 만들어 돌려주고, 빈 값이나 이미 만든 노선이면 None."""
        if not bus_id:
            return None
        bus_unique_id = _bus_unique_id(station_id, bus_id)
        if bus_unique_id in added_bus_ids:
            return None
        # 노선 번호로 만든 센서(예: 필터를 지운 뒤 레지스트리에서 되살린 7211)가 이 항목을 이미 보여 주면
        # 노선 ID로 같은 노선 센서를 하나 더 만들지 않는다.
        if item is not None and any(matches_route(item, target) for target in added_route_targets):
            return None
        current_unique_ids.append(bus_unique_id)
        added_bus_ids.add(bus_unique_id)
        added_route_targets.append(bus_id)
        return SeoulBusSensor(
            coordinator, item, station_id, station_name, bus_unique_id, bus_id,
            _last_known_name(ent_reg, bus_unique_id),
        )

    def build_sensors_for_items():
        items = (coordinator.data or {}).get("items") or []
        sensors = (build_bus_sensor(item.get("busRouteId"), item) for item in items)
        return [sensor for sensor in sensors if sensor]

    if include_targets:
        bus_sensors = [build_bus_sensor(bus_id) for bus_id in include_targets]
    elif (coordinator.data or {}).get("items"):
        bus_sensors = build_sensors_for_items()
    else:
        # 운행 종료 등으로 목록이 비면 기존 버스 센서를 지우지 않고 그대로 다시 만든다.
        # 일부 노선만 온 경우(막차가 끝난 노선이 빠진 경우 등)에는 빠진 노선의 센서가
        # 아래에서 지워지고, 그 노선이 다시 오면 같은 entity_id로 다시 추가된다.
        bus_sensors = [
            build_bus_sensor(bus_id)
            for bus_id in _registered_bus_ids(ent_reg, entry.entry_id, station_id)
        ]
    entities.extend(sensor for sensor in bus_sensors if sensor)

    # 불필요 센서 삭제. 같은 config entry의 스위치·버튼은 다른 플랫폼 몫이므로 건드리지 않는다.
    # (플랫폼 설정 순서에 따라 이미 추가된 스위치·버튼이 지워질 수 있었다)
    registered_entities = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    for entity_entry in registered_entities:
        if entity_entry.domain != SENSOR_DOMAIN:
            continue
        if entity_entry.unique_id not in current_unique_ids:
            ent_reg.async_remove(entity_entry.entity_id)

    async_add_entities(entities)

    if not include_targets:
        # 필터 없이 쓰면 갱신 때마다 새로 보이는 노선의 센서를 추가한다.
        @callback
        def add_new_route_sensors():
            new_sensors = build_sensors_for_items()
            if new_sensors:
                async_add_entities(new_sensors)

        entry.async_on_unload(coordinator.async_add_listener(add_new_route_sensors))

_BUS_UNIQUE_ID_SUFFIX = "_bus_sensor"


def _bus_unique_id(station_id, bus_id):
    return f"{DOMAIN}_{station_id}_{bus_id}{_BUS_UNIQUE_ID_SUFFIX}"


def _last_known_name(ent_reg, bus_unique_id):
    """레지스트리에 남은 이름에서 노선 번호를 꺼낸다.

    지금 이름은 "2230"이고, 예전 버전이 남긴 이름은 "2230 (중랑구청)"이다. 둘 다 "2230"이 된다.
    """
    entity_id = ent_reg.async_get_entity_id("sensor", DOMAIN, bus_unique_id)
    existing = ent_reg.async_get(entity_id) if entity_id else None
    if not (existing and existing.original_name):
        return None
    name = existing.original_name
    if name.endswith(")") and " (" in name:
        return name.rsplit(" (", 1)[0]  # 예전 형식: 마지막 정류장 괄호만 뗀다
    return name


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
    def __init__(self, coordinator, station_id, station_name):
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
    def __init__(self, coordinator, station_id, station_name, unique_id):
        super().__init__(coordinator, station_id, station_name)
        self.entity_id = f"sensor.{DOMAIN}_{slugify(station_id)}"
        self._attr_unique_id = unique_id
        self._attr_name = f"{station_name} 상태"
        self._attr_icon = "mdi:bus-stop-uncovered"

    @property
    def state(self):
        if self.coordinator.api_enabled:
            return "운영중"
        return "업데이트 대기중"

class SeoulBusLastUpdateSensor(SeoulBusBase, SensorEntity):
    def __init__(self, coordinator, station_id, station_name, unique_id):
        super().__init__(coordinator, station_id, station_name)
        self.entity_id = f"sensor.{DOMAIN}_{slugify(station_id)}_last_update"
        self._attr_unique_id = unique_id
        self._attr_name = f"{station_name} 마지막 업데이트"
        self._attr_icon = "mdi:clock-check-outline"
        self._attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def available(self) -> bool:
        # 조회가 실패해도 마지막 성공 시각은 계속 보여 준다.
        return True

    @property
    def native_value(self):
        return self.coordinator.last_update_success_time

class SeoulBusSensor(SeoulBusBase, SensorEntity):
    def __init__(self, coordinator, item, station_id, station_name, unique_id, bus_route_id, last_known_nm=None):
        super().__init__(coordinator, station_id, station_name)
        self._bus_route_id = bus_route_id
        # 메모리에 노선번호 저장 (API 데이터 우선 > 레지스트리 기록 우선 > 없으면 ID)
        self._rt_nm = (item.get("rtNm") if item else None) or last_known_nm
        
        self.entity_id = f"sensor.{DOMAIN}_{slugify(station_id)}_{slugify(self._bus_route_id)}"
        self._attr_unique_id = unique_id
        self._attr_icon = "mdi:bus-side"

    def _find_item(self):
        """지정한 값(노선 ID 또는 노선 번호)과 맞는 실시간 항목."""
        for item in (self.coordinator.data or {}).get("items", []):
            if matches_route(item, self._bus_route_id):
                return item
        return None

    @property
    def name(self):
        # 실시간 데이터에서 노선명 업데이트 및 캐싱
        item = self._find_item()
        if item and item.get("rtNm"):
            self._rt_nm = item["rtNm"]

        # 정류장 이름은 붙이지 않는다: HA(2026.12~)가 화면 이름 앞에 기기(정류장) 이름을 붙인다
        return self._rt_nm if self._rt_nm else self._bus_route_id

    @property
    def state(self):
        data = self.coordinator.data or {}
        # 꺼져 있던 동안의 예전 값은 스위치를 켠 뒤 새 조회가 끝날 때까지 보이지 않는다
        if data.get("status") != "active":
            return "업데이트 대기중"
        # 스위치가 꺼져 있어도 새로고침 버튼으로 막 조회한 결과는 보여준다
        if not self.coordinator.api_enabled and not data.get("by_button"):
            return "업데이트 대기중"

        item = self._find_item()
        return item.get("arrmsg1") if item else "정보 없음"
