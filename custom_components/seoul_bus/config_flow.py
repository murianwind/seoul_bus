import re

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.const import CONF_API_KEY
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from .api import SeoulBusApiError, SeoulBusStationNotFound, async_fetch_station_items, normalize_service_key
from .const import DOMAIN, CONF_STATION_ID, CONF_STATION_NAME, CONF_INCLUDE_BUSES
from .entry_config import station_id as entry_station_id

# 정류장 번호(ARS-ID)는 5자리 숫자다. 앞자리 0도 있으므로 문자열로 다룬다 (예: 02105).
_STATION_ID_PATTERN = re.compile(r"\d{5}")


def _user_schema(defaults: dict) -> vol.Schema:
    """처음 설정 화면. 다시 보여 줄 때는 입력했던 값을 그대로 채운다(API 키 제외)."""
    return vol.Schema({
        vol.Required(CONF_API_KEY): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
        vol.Required(CONF_STATION_ID, default=defaults.get(CONF_STATION_ID, "")): str,
        vol.Optional(CONF_STATION_NAME, default=defaults.get(CONF_STATION_NAME, "")): str,
        vol.Optional(CONF_INCLUDE_BUSES, default=defaults.get(CONF_INCLUDE_BUSES, "")): str,
    })


class SeoulBusConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}

        if user_input is not None:
            user_input = {**user_input, CONF_STATION_ID: user_input[CONF_STATION_ID].strip()}
            station_id = user_input[CONF_STATION_ID]

            if not _STATION_ID_PATTERN.fullmatch(station_id):
                errors[CONF_STATION_ID] = "invalid_station_id"
            else:
                # 시험 조회가 실패해 폼을 다시 보여 주는 동안에도 이 창이 정류장 번호를 붙잡고 있으므로,
                # 같은 정류장으로 새 창을 열 때 '진행 중'으로 막히지 않게 한다. 이미 추가된 정류장은 아래에서 막는다.
                await self.async_set_unique_id(station_id, raise_on_progress=False)
                self._abort_if_unique_id_configured()
                # 시험 조회: 운행 종료(코드 8)처럼 빈 목록이어도 정류장은 있으므로 통과한다.
                try:
                    await async_fetch_station_items(
                        async_get_clientsession(self.hass), user_input[CONF_API_KEY], station_id
                    )
                except SeoulBusStationNotFound:
                    errors[CONF_STATION_ID] = "station_not_found"
                except SeoulBusApiError as err:
                    # summary는 API 키를 가리고 응답 원문을 뺀 짧은 이유다.
                    errors["base"] = "cannot_connect"
                    placeholders["error"] = err.summary

            if not errors:
                return self.async_create_entry(
                    title=user_input.get(CONF_STATION_NAME) or f"정류장 {station_id}",
                    data=user_input,
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_user_schema(user_input or {}),
            errors=errors,
            description_placeholders=placeholders,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return SeoulBusOptionsFlowHandler(config_entry)

class SeoulBusOptionsFlowHandler(config_entries.OptionsFlow):
    def __init__(self, config_entry):
        self._config_entry = config_entry

    async def async_step_init(self, user_input=None):
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        existing = {**self._config_entry.data, **self._config_entry.options}

        if user_input is not None:
            # 화면에서 칸을 지우면 키가 빠진 채 제출된다. 빠진 칸은 빈값으로 저장해
            # 처음 설정(entry.data)의 값이 되살아나지 않게 한다(비우면 기본 이름, 전체 노선).
            user_input = {
                CONF_STATION_NAME: "",
                CONF_INCLUDE_BUSES: "",
                **user_input,
                CONF_API_KEY: (user_input.get(CONF_API_KEY) or "").strip(),
            }
            old_key = existing.get(CONF_API_KEY, "")
            if not user_input[CONF_API_KEY]:
                # API 키 칸은 저장된 키를 보여 주지 않으므로 비워 두면 기존 키를 유지한다.
                user_input[CONF_API_KEY] = old_key
            elif normalize_service_key(user_input[CONF_API_KEY]) != normalize_service_key(old_key):
                # 새 키는 저장 전에 시험 조회한다. 잘못된 키를 저장하면 다시 불러올 때 조회가 실패한다.
                try:
                    await async_fetch_station_items(
                        async_get_clientsession(self.hass),
                        user_input[CONF_API_KEY],
                        entry_station_id(self._config_entry),
                    )
                except SeoulBusApiError as err:
                    # summary는 API 키를 가리고 응답 원문을 뺀 짧은 이유다.
                    errors["base"] = "cannot_connect"
                    placeholders["error"] = err.summary

            if not errors:
                # 정류장 번호는 옵션에서 바꾸지 않는다. 바꾸면 조회는 새 정류장인데
                # entity_id·unique_id·기기는 처음 정류장이라 서로 어긋난다.
                # 다른 정류장은 통합 구성요소를 새로 추가해서 쓴다.
                # 저장하는 옵션은 user_input으로 통째로 바뀌므로 예전 버전이 남긴 값도 함께 빠진다.
                return self.async_create_entry(title="", data=user_input)

        # 저장된 API 키는 폼에 담지 않는다(기본값·제안값 모두). PASSWORD 입력창이어도
        # 폼 데이터에 넣으면 옵션 화면을 열 때마다 브라우저로 전달된다.
        # 이름과 노선 필터는 기본값 대신 제안값으로 채워, 칸을 지워 저장할 수 있게 한다.
        shown = user_input if user_input is not None else existing
        schema = vol.Schema({
            vol.Optional(CONF_API_KEY): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
            vol.Optional(CONF_STATION_NAME): str,
            vol.Optional(CONF_INCLUDE_BUSES): str,
        })
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                schema,
                {
                    CONF_STATION_NAME: shown.get(CONF_STATION_NAME, ""),
                    CONF_INCLUDE_BUSES: shown.get(CONF_INCLUDE_BUSES, ""),
                },
            ),
            errors=errors,
            description_placeholders=placeholders,
        )
