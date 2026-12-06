"""Deprecated compatibility namespace; use :mod:`queryforge.interfaces.mcp`."""

from queryforge._compat import warn_deprecated_namespace
from queryforge.interfaces import mcp as _target

warn_deprecated_namespace(__name__, "queryforge.interfaces.mcp")

__path__ = _target.__path__
