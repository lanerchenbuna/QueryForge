"""Deprecated compatibility namespace; use :mod:`queryforge.orchestration`."""

from queryforge import orchestration as _target
from queryforge._compat import warn_deprecated_namespace

warn_deprecated_namespace(__name__, "queryforge.orchestration")

__path__ = _target.__path__
