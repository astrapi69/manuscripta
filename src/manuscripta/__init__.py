"""manuscripta - Book production pipeline for authors and self-publishers."""

import logging
from importlib.metadata import PackageNotFoundError, version

from manuscripta.exceptions import (
    ManuscriptaError,
    ManuscriptaImageError,
    ManuscriptaLayoutError,
    ManuscriptaPandocError,
)

# What __version__ says in a source tree that is not installed: no release.
UNKNOWN_VERSION = "0.0.0+unknown"

try:
    # The version of the installed distribution, which the build takes from
    # pyproject.toml: one place names it.
    __version__ = version("manuscripta")
except PackageNotFoundError:
    __version__ = UNKNOWN_VERSION
    logging.getLogger(__name__).warning(
        "manuscripta is not installed, so its version is not known; "
        "__version__ is %s",
        UNKNOWN_VERSION,
    )

__all__ = [
    "ManuscriptaError",
    "ManuscriptaImageError",
    "ManuscriptaLayoutError",
    "ManuscriptaPandocError",
    "__version__",
]
