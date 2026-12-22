"""정류장 하나의 도착 정보를 갱신하는 코디네이터."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import SeoulBusApiError, async_fetch_station_items
from .const import CONF_INCLUDE_BUSES, DOMAIN
from .entry_config import station_id as entry_station_id
from .routes import matches_route, parse_bus_targets

_LOGGER = logging.getLogger(__name__)
UPDATE_INTERVAL = timedelta(seconds=60)


class SeoulBusUpdateFailed(UpdateFailed):
    """조회 실패. str(err)은 로그용 전체 메시지, summary는 화면에 보여 줄 짧은 이유다."""

    def __init__(self, message: str, summary: str | None = None) -> None:
        super().__init__(message)
        self.summary = summary or message


class SeoulBusCoordinator(DataUpdateCoordinator[dict]):
    """정기 업데이트는 스위치(api_enabled)가 켜져 있을 때만 API를 부른다.

    첫 갱신(아직 data가 없을 때)은 스위치와 관계없이 조회해 센서 목록을 만든다.
    스위치 상태를 복원한 뒤에는 첫 조회가 실패해 data가 없어도 꺼져 있으면 조회하지 않는다.

    data는 {"status": "active"|"waiting", "items": [...]} 형태이고,
    새로고침 버튼이 넣은 결과에는 "by_button": True가 붙는다.
    "active"는 items가 스위치가 켜진 동안이나 버튼으로 받은 지금 값이라는 뜻이고,
    "waiting"은 스위치가 꺼져 있어 items가 예전 값이라는 뜻이다.
    """

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{entry_station_id(entry)}",
            update_interval=UPDATE_INTERVAL,
        )
        # 스위치 상태. 스위치의 상태 복원이 실제 값을 넣는다.
        self.api_enabled: bool = False
        # 스위치가 상태 복원을 마쳤는지. 마친 뒤에는 꺼져 있으면 data가 없어도 조회하지 않는다.
        self.switch_restored: bool = False
        # 한 번도 성공하지 못했으면 None(알 수 없음)이다.
        self.last_update_success_time: datetime | None = None

    async def async_fetch_items(self) -> list[dict]:
        """API를 한 번 불러 (필터를 적용한) 노선 목록을 돌려준다. 실패하면 SeoulBusUpdateFailed.

        새로고침 버튼도 스위치 상태와 관계없이 이 메서드로 한 번 조회한다.
        """
        entry = self.config_entry
        conf = {**entry.data, **entry.options}
        api_key = (conf.get(CONF_API_KEY) or "").strip()
        station_id = (entry_station_id(entry) or "").strip()

        if not api_key:
            raise SeoulBusUpdateFailed(
                "API 키가 비어 있습니다. 통합 구성 요소의 '옵션'에서 API 키를 다시 확인/저장해 주세요."
            )
        try:
            items = await async_fetch_station_items(async_get_clientsession(self.hass), api_key, station_id)
        except SeoulBusApiError as err:
            raise SeoulBusUpdateFailed(str(err), err.summary) from None

        targets = parse_bus_targets(conf.get(CONF_INCLUDE_BUSES))
        if targets:
            items = [i for i in items if any(matches_route(i, t) for t in targets)]

        self.last_update_success_time = dt_util.now()
        return items

    async def async_refresh_by_button(self) -> None:
        """새로고침 버튼: 스위치 상태와 관계없이 한 번 조회해 결과를 바로 넣는다. 실패하면 SeoulBusUpdateFailed."""
        items = await self.async_fetch_items()
        self.async_set_updated_data({"status": "active", "items": items, "by_button": True})

    @callback
    def async_mark_waiting(self) -> None:
        """스위치를 끌 때: 지금 items를 예전 값으로 표시하고(버튼 결과 표시도 지움) 센서에 알린다."""
        if self.data is not None:
            self.data = {"status": "waiting", "items": self.data.get("items", [])}
        self.async_update_listeners()

    async def _async_update_data(self) -> dict:
        if not self.api_enabled and (self.data is not None or self.switch_restored):
            _LOGGER.debug("Seoul Bus update skipped: Switch is OFF")
            return {"status": "waiting", "items": (self.data or {}).get("items", [])}
        return {"status": "active", "items": await self.async_fetch_items()}
