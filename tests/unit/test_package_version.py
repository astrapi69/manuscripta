"""manuscripta.__version__ against the version of the project.

The project's version stands in ``pyproject.toml``; the test reads it there
and never from the package.
"""

import pytest

pytestmark = pytest.mark.unit

import tomllib
from pathlib import Path

import manuscripta

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def version_of_the_project() -> str:
    return tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["version"]


def test_the_package_names_a_version_that_is_not_the_one_of_the_project():
    """Pins today's behaviour (#71): the constant was last set for 0.10.0."""
    assert manuscripta.__version__ == "0.10.0"
    assert version_of_the_project() != "0.10.0"
