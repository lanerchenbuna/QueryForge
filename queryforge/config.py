"""Deprecated compatibility module; use :mod:`queryforge.core.config`."""

from queryforge._compat import warn_deprecated_namespace
from queryforge.core.config import *  # noqa: F401,F403

warn_deprecated_namespace(__name__, "queryforge.core.config")
