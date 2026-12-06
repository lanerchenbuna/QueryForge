"""Centralized deprecation metadata and warnings for legacy compatibility namespaces."""

from __future__ import annotations

import warnings

REMOVAL_TARGET_VERSION = "0.3.0"

#: Authoritative mapping for the 13 top-level compatibility shim packages.
LEGACY_PACKAGE_MAP: dict[str, str] = {
    "queryforge.agent": "queryforge.workflow",
    "queryforge.agent_team": "queryforge.orchestration",
    "queryforge.api": "queryforge.interfaces.api",
    "queryforge.db": "queryforge.infrastructure.db",
    "queryforge.gateway": "queryforge.interfaces.gateway",
    "queryforge.mcp": "queryforge.interfaces.mcp",
    "queryforge.models": "queryforge.infrastructure.models",
    "queryforge.schemas": "queryforge.core.schemas",
    "queryforge.security": "queryforge.domain.security",
    "queryforge.semantic": "queryforge.domain.semantic",
    "queryforge.service": "queryforge.application",
    "queryforge.skills": "queryforge.domain.skills",
    "queryforge.storage": "queryforge.infrastructure.storage",
}

#: Root-level compatibility modules scheduled alongside the shim packages.
LEGACY_MODULE_MAP: dict[str, str] = {
    "queryforge.config": "queryforge.core.config",
    "queryforge.observability": "queryforge.core.observability",
}

LEGACY_NAMESPACE_MAP: dict[str, str] = {
    **LEGACY_PACKAGE_MAP,
    **LEGACY_MODULE_MAP,
}


def warn_deprecated_namespace(
    legacy_name: str, replacement: str | None = None
) -> None:
    """Emit a standard DeprecationWarning for a legacy compatibility import."""

    target = replacement or LEGACY_NAMESPACE_MAP[legacy_name]
    warnings.warn(
        f"{legacy_name!r} is deprecated and scheduled for removal in QueryForge "
        f"{REMOVAL_TARGET_VERSION}; import from {target!r} instead.",
        DeprecationWarning,
        stacklevel=2,
    )


__all__ = [
    "LEGACY_MODULE_MAP",
    "LEGACY_NAMESPACE_MAP",
    "LEGACY_PACKAGE_MAP",
    "REMOVAL_TARGET_VERSION",
    "warn_deprecated_namespace",
]
