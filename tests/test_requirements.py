"""설치 의존성 버전이 HA와 맞고 테스트 환경과 같은지 고정한다 (#27)."""
import json
from pathlib import Path

ROOT = Path(__file__).parent.parent
MANIFEST = ROOT / "custom_components" / "seoul_bus" / "manifest.json"


def _xmltodict_requirement(lines):
    return next(line.strip() for line in lines if line.strip().startswith("xmltodict"))


def test_xmltodict는_하한만_두고_테스트_요구사항과_같다():
    # Given: manifest와 테스트 요구사항의 xmltodict 줄을 읽으면
    manifest = _xmltodict_requirement(json.loads(MANIFEST.read_text(encoding="utf-8"))["requirements"])
    tests = _xmltodict_requirement((ROOT / "requirements_test.txt").read_text(encoding="utf-8").splitlines())

    # Then: 두 곳이 같고, HA가 함께 쓰는 환경에서 버전을 내려 설치하지 않도록 정확히 고정하지 않는다
    assert manifest == tests
    assert "==" not in manifest
    assert manifest.startswith("xmltodict>=")
