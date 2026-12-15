"""남은 데드코드가 다시 생기지 않게 고정한다 (#8)."""
import ast
from pathlib import Path

COMPONENT = Path(__file__).parent.parent / "custom_components" / "seoul_bus"


def _names_used_outside(module: str) -> set[str]:
    used: set[str] = set()
    for path in COMPONENT.glob("*.py"):
        if path.name == module:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Name):
                used.add(node.id)
            elif isinstance(node, ast.alias):
                used.add(node.asname or node.name)
    return used


def test_const의_설정_키는_모두_다른_모듈에서_쓴다():
    # Given: const.py에 정의된 설정 키(CONF_*)들과
    tree = ast.parse((COMPONENT / "const.py").read_text(encoding="utf-8"))
    defined = {
        target.id
        for node in tree.body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name) and target.id.startswith("CONF_")
    }

    # When: 다른 모듈에서 쓰는 이름을 모으면
    used = _names_used_outside("const.py")

    # Then: 쓰이지 않는 설정 키가 없다
    assert defined - used == set()


def test_센서_생성자는_쓰지_않는_entry_인자를_받지_않는다():
    # Given / When: sensor.py의 센서 클래스 생성자 인자를 보면
    tree = ast.parse((COMPONENT / "sensor.py").read_text(encoding="utf-8"))
    params = {
        node.name: [arg.arg for arg in item.args.args]
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        for item in node.body
        if isinstance(item, ast.FunctionDef) and item.name == "__init__"
    }

    # Then: 어느 생성자도 entry를 받지 않는다
    assert params
    assert {name for name, args in params.items() if "entry" in args} == set()
