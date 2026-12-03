import pytest

pytestmark = pytest.mark.unit

import tomllib
from pathlib import Path

from packaging.specifiers import SpecifierSet

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def poetry_dependency(name: str) -> str:
    with PYPROJECT.open("rb") as handle:
        dependencies = tomllib.load(handle)["tool"]["poetry"]["dependencies"]
    value = dependencies[name]
    return value["version"] if isinstance(value, dict) else value


def test_pillow_constraint_admits_the_release_with_the_security_fixes():
    """Pillow 13.0.0 is the only release with the fixes for the advisories
    reported against Pillow 12 (issue #48); a downstream project has to be
    able to resolve it together with manuscripta."""
    allowed = SpecifierSet(poetry_dependency("pillow"))
    assert "13.0.0" in allowed
    assert "12.2.0" in allowed
