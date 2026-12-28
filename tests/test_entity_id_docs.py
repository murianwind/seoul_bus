"""README가 안내하는 버스 센서 entity_id 형식이 생성 규칙과 맞는지 고정한다 (#40)."""
from pathlib import Path

README = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")

BY_ROUTE_ID = "sensor.seoul_bus_[정류장ID]_[노선ID]"
BY_ROUTE_NUMBER = "sensor.seoul_bus_[정류장ID]_[노선번호]"


def _line_with(text: str) -> str:
    return next((line for line in README.splitlines() if text in line), "")


def test_README는_필터가_없거나_노선_ID면_노선_ID로_만든다고_안내한다():
    # Given / When: README에서 노선 ID 형식을 안내하는 줄을 찾으면
    line = _line_with(BY_ROUTE_ID)

    # Then: 필터를 비운 경우와 노선 ID로 지정한 경우를 함께 말한다
    assert "비워" in line and "노선 ID로 지정" in line


def test_README는_노선_번호로_지정하면_번호로_만든다고_안내한다():
    # Given / When: README에서 노선 번호 형식을 안내하는 줄을 찾으면
    line = _line_with(BY_ROUTE_NUMBER)

    # Then: 노선 번호로 지정한 경우라고 말한다
    assert "노선 번호로 지정" in line
