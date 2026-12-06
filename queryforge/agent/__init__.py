"""Deprecated compatibility namespace; use :mod:`queryforge.workflow`."""

from queryforge import workflow as _target
from queryforge._compat import warn_deprecated_namespace

warn_deprecated_namespace(__name__, "queryforge.workflow")

__path__ = _target.__path__
