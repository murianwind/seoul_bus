"""config entry에서 정류장 정보를 읽는 규칙을 한곳에 모은다."""
from .const import CONF_STATION_ID, CONF_STATION_NAME


def station_id(entry) -> str:
    """정류장 번호는 처음 설정한 값(entry.data)만 쓴다.

    entity_id·unique_id·config entry의 unique_id가 모두 이 값으로 만들어지므로,
    예전 버전이 옵션에 남긴 정류장 번호는 무시한다.
    """
    return entry.data[CONF_STATION_ID]


def station_name(entry) -> str:
    """옵션에서 바꾼 이름이 있으면 그 이름, 비어 있으면 '정류장 {번호}'."""
    name = {**entry.data, **entry.options}.get(CONF_STATION_NAME) or ""
    return name.strip() or f"정류장 {station_id(entry)}"
