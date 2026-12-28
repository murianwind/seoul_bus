"""SensorEntity의 final 속성인 state를 재정의하지 않고 native_value로 값을 낸다 (#39)."""
import ast
from pathlib import Path

SENSOR = Path(__file__).parent.parent / "custom_components" / "seoul_bus" / "sensor.py"


def _sensor_classes() -> dict[str, set[str]]:
    """SensorEntity를 상속한 클래스마다 직접 정의한 멤버 이름."""
    tree = ast.parse(SENSOR.read_text(encoding="utf-8"))
    return {
        node.name: {item.name for item in node.body if isinstance(item, ast.FunctionDef)}
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        and any(isinstance(base, ast.Name) and base.id == "SensorEntity" for base in node.bases)
    }


def test_센서는_final_속성인_state를_재정의하지_않고_native_value를_구현한다():
    # Given: sensor.py의 센서 클래스들
    classes = _sensor_classes()
    assert set(classes) == {"SeoulBusStationSensor", "SeoulBusLastUpdateSensor", "SeoulBusSensor"}

    # When: 각 클래스가 정의한 멤버를 보면
    # Then: state는 재정의하지 않고, 값은 native_value로 낸다
    for name, members in classes.items():
        assert "state" not in members, name
        assert "native_value" in members, name
