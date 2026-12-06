"""Deprecated compatibility namespace; use :mod:`queryforge.application`."""

from queryforge import application as _target
from queryforge._compat import warn_deprecated_namespace
from queryforge.application import AgentOptions, AgentService, WorkflowEventStream

warn_deprecated_namespace(__name__, "queryforge.application")

__path__ = _target.__path__
__all__ = ["AgentOptions", "AgentService", "WorkflowEventStream"]
