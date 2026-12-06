"""Deprecated compatibility namespace; use :mod:`queryforge.infrastructure.db`."""

from queryforge._compat import warn_deprecated_namespace
from queryforge.infrastructure import db as _target

warn_deprecated_namespace(__name__, "queryforge.infrastructure.db")

__path__ = _target.__path__
