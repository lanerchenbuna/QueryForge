"""Deprecated compatibility module; use :mod:`queryforge.core.observability`."""

from queryforge._compat import warn_deprecated_namespace
from queryforge.core.observability import *  # noqa: F401,F403

warn_deprecated_namespace(__name__, "queryforge.core.observability")
