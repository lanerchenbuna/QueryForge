"""Deprecated compatibility namespace; use :mod:`queryforge.infrastructure.storage`."""

from queryforge._compat import warn_deprecated_namespace
from queryforge.infrastructure import storage as _target

warn_deprecated_namespace(__name__, "queryforge.infrastructure.storage")

__path__ = _target.__path__
