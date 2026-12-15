import re

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.const import CONF_API_KEY
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from .api import SeoulBusApiError, SeoulBusStationNotFound, async_fetch_station_items
from .const import DOMAIN, CONF_STATION_ID, CONF_STATION_NAME, CONF_INCLUDE_BUSES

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
        if user_input is not None:
            # PASSWORD 타입 입력창은 기존 값이 있어도 화면엔 빈칸으로 보이므로,
            # 사용자가 다시 입력하지 않고 저장하면 빈 문자열로 덮어써질 수 있다.
            # 이 경우 기존에 저장된 API 키를 그대로 유지한다.
            if not user_input.get(CONF_API_KEY):
                existing = {**self._config_entry.data, **self._config_entry.options}
                user_input[CONF_API_KEY] = existing.get(CONF_API_KEY, "")
            # 정류장 번호는 옵션에서 바꾸지 않는다. 바꾸면 조회는 새 정류장인데
            # entity_id·unique_id·기기는 처음 정류장이라 서로 어긋난다.
            # 다른 정류장은 통합 구성요소를 새로 추가해서 쓴다.
            # 저장하는 옵션은 user_input으로 통째로 바뀌므로 예전 버전이 남긴 값도 함께 빠진다.
            return self.async_create_entry(title="", data=user_input)

        conf = {**self._config_entry.data, **self._config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required(CONF_API_KEY, default=conf.get(CONF_API_KEY, "")): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
                vol.Optional(CONF_STATION_NAME, default=conf.get(CONF_STATION_NAME, "")): str,
                vol.Optional(CONF_INCLUDE_BUSES, default=conf.get(CONF_INCLUDE_BUSES, "")): str,
            }),
        )
