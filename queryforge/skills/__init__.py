"""Deprecated compatibility namespace; use :mod:`queryforge.domain.skills`."""

from queryforge._compat import warn_deprecated_namespace
from queryforge.domain import skills as _target

warn_deprecated_namespace(__name__, "queryforge.domain.skills")

__path__ = _target.__path__
