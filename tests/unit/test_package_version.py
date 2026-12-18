"""manuscripta.__version__ against the version of the project.

The project's version stands in ``pyproject.toml``; the test reads it there
and never from the package.
"""

import pytest

pytestmark = pytest.mark.unit

import importlib
import importlib.metadata
import logging
import tomllib
from pathlib import Path

import manuscripta

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def version_of_the_project() -> str:
    return tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["version"]


def test_the_package_names_the_version_of_the_project():
    assert manuscripta.__version__ == version_of_the_project()
    assert manuscripta.__version__ != "0.10.0", "the constant #71 reported"


def test_the_package_names_the_version_of_the_installed_distribution():
    assert manuscripta.__version__ == importlib.metadata.version("manuscripta")


def test_a_source_tree_that_is_not_installed_names_no_release(monkeypatch, caplog):
    def not_installed(name: str) -> str:
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "version", not_installed)
    try:
        with caplog.at_level(logging.WARNING, logger="manuscripta"):
            reloaded = importlib.reload(manuscripta)

        assert reloaded.__version__ == "0.0.0+unknown"
        assert [record.getMessage() for record in caplog.records] == [
            "manuscripta is not installed, so its version is not known; "
            "__version__ is 0.0.0+unknown"
        ]
    finally:
        monkeypatch.undo()
        importlib.reload(manuscripta)

    assert manuscripta.__version__ == version_of_the_project()


def test_the_package_exports_its_version():
    assert "__version__" in manuscripta.__all__
