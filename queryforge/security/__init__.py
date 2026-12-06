"""Deprecated compatibility namespace; use :mod:`queryforge.domain.security`."""

from queryforge._compat import warn_deprecated_namespace
from queryforge.domain import security as _target

warn_deprecated_namespace(__name__, "queryforge.domain.security")

__path__ = _target.__path__
