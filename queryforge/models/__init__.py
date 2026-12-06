"""Deprecated compatibility namespace; use :mod:`queryforge.infrastructure.models`."""

from queryforge._compat import warn_deprecated_namespace
from queryforge.infrastructure import models as _target

warn_deprecated_namespace(__name__, "queryforge.infrastructure.models")

__path__ = _target.__path__
