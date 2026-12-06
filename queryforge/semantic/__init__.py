"""Deprecated compatibility namespace; use :mod:`queryforge.domain.semantic`."""

from queryforge._compat import warn_deprecated_namespace
from queryforge.domain import semantic as _target

warn_deprecated_namespace(__name__, "queryforge.domain.semantic")

__path__ = _target.__path__
