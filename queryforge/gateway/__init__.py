"""Deprecated compatibility namespace; use :mod:`queryforge.interfaces.gateway`."""

from queryforge._compat import warn_deprecated_namespace
from queryforge.interfaces import gateway as _target

warn_deprecated_namespace(__name__, "queryforge.interfaces.gateway")

__path__ = _target.__path__
