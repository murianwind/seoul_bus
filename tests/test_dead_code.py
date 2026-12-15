"""남은 데드코드가 다시 생기지 않게 고정한다 (#8)."""
import ast
from pathlib import Path

COMPONENT = Path(__file__).parent.parent / "custom_components" / "seoul_bus"


def _names_in(source: str) -> set[str]:
    """이름, import 이름, 속성 접근(const.CONF_X의 CONF_X)을 모두 모은다."""
    used: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Name):
            used.add(node.id)
        elif isinstance(node, ast.alias):
            used.add(node.name)  # from .const import CONF_A as A 도 CONF_A를 쓴 것이다
        elif isinstance(node, ast.Attribute):
            used.add(node.attr)
    return used


def _names_used_outside(module: str) -> set[str]:
    used: set[str] = set()
    for path in COMPONENT.glob("*.py"):
        if path.name != module:
            used |= _names_in(path.read_text(encoding="utf-8"))
    return used


def test_이름_수집은_속성_접근으로_쓴_설정_키도_사용으로_본다():
    # Given: 다른 모듈이 const.CONF_X 형태와 import 형태로 설정 키를 쓰면
    source = "from . import const\nfrom .const import CONF_A as A\nvalue = const.CONF_B\n"

    # When: 쓰는 이름을 모으면
    used = _names_in(source)

    # Then: 두 형태 모두 사용으로 잡힌다
    assert {"CONF_A", "CONF_B"} <= used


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


def test_센서_생성자의_인자는_모두_생성자_안에서_쓴다():
    # Given / When: sensor.py의 센서 클래스 생성자마다 받는 인자와 본문에서 쓰는 이름을 보면
    tree = ast.parse((COMPONENT / "sensor.py").read_text(encoding="utf-8"))
    unused = {}
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        for item in node.body:
            if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                params = {arg.arg for arg in item.args.args} - {"self"}
                body_names = {n.id for n in ast.walk(item) if isinstance(n, ast.Name)}
                if params - body_names:
                    unused[node.name] = params - body_names

    # Then: 쓰지 않는 인자(entry든 다른 이름이든)를 받는 생성자가 없다
    assert unused == {}
