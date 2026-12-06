"""Deprecated compatibility namespace; use :mod:`queryforge.core.schemas`."""

from queryforge._compat import warn_deprecated_namespace
from queryforge.core import schemas as _target

warn_deprecated_namespace(__name__, "queryforge.core.schemas")

__path__ = _target.__path__
