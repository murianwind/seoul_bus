"""include_buses 값 해석과 응답 노선 맞추기."""
from __future__ import annotations


def parse_bus_targets(text: str | None) -> list[str]:
    """쉼표로 나눈 값의 앞뒤 공백을 지우고, 빈 항목과 중복을 뺀다(입력 순서 유지)."""
    targets: list[str] = []
    for part in (text or "").split(","):
        value = part.strip()
        if value and value not in targets:
            targets.append(value)
    return targets


def matches_route(item: dict, target: str) -> bool:
    """노선 ID(busRouteId)나 노선 번호(rtNm) 중 하나가 같으면 같은 노선이다."""
    return bool(target) and target in (item.get("busRouteId"), item.get("rtNm"))
