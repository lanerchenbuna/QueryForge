"""Deprecated compatibility namespace; use :mod:`queryforge.interfaces.api`."""

from queryforge._compat import warn_deprecated_namespace
from queryforge.interfaces import api as _target

warn_deprecated_namespace(__name__, "queryforge.interfaces.api")

__path__ = _target.__path__
