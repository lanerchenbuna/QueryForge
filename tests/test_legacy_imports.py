"""Verify legacy compatibility shims emit DeprecationWarning and internal code avoids them."""

from __future__ import annotations

import ast
import importlib
import unittest
import warnings
from pathlib import Path

from queryforge._compat import (
    LEGACY_MODULE_MAP,
    LEGACY_NAMESPACE_MAP,
    LEGACY_PACKAGE_MAP,
    REMOVAL_TARGET_VERSION,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class LegacyImportTest(unittest.TestCase):
    def test_shim_inventory_covers_all_thirteen_packages_and_two_root_modules(self) -> None:
        self.assertEqual(len(LEGACY_PACKAGE_MAP), 13)
        self.assertEqual(len(LEGACY_MODULE_MAP), 2)
        self.assertEqual(len(LEGACY_NAMESPACE_MAP), 15)

    def test_every_legacy_namespace_emits_deprecation_warning_with_replacement(self) -> None:
        for legacy_name, canonical_target in sorted(LEGACY_NAMESPACE_MAP.items()):
            with self.subTest(legacy_name=legacy_name):
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always", DeprecationWarning)
                    module = importlib.import_module(legacy_name)
                    importlib.reload(module)
                deprecations = [
                    str(item.message)
                    for item in caught
                    if issubclass(item.category, DeprecationWarning)
                ]
                self.assertTrue(
                    any(
                        legacy_name in msg
                        and canonical_target in msg
                        and REMOVAL_TARGET_VERSION in msg
                        for msg in deprecations
                    ),
                    f"Expected DeprecationWarning for {legacy_name} -> {canonical_target}; got {deprecations}",
                )

    def test_legacy_namespaces_resolve_to_current_implementations(self) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            from queryforge.agent.workflow_runner import WorkflowRunner
            from queryforge.agent_team.agents.entry_router import EntryRouterAgent
            from queryforge.api.app import create_app
            from queryforge.config import Config
            from queryforge.db.sqlite_connector import SQLiteConnector
            from queryforge.mcp.server import create_mcp_server
            from queryforge.observability import new_run_id
            from queryforge.service import AgentService

        self.assertEqual(WorkflowRunner.__name__, "WorkflowRunner")
        self.assertEqual(EntryRouterAgent.__name__, "EntryRouterAgent")
        self.assertEqual(create_app.__name__, "create_app")
        self.assertEqual(Config.__name__, "Config")
        self.assertEqual(SQLiteConnector.__name__, "SQLiteConnector")
        self.assertEqual(create_mcp_server.__name__, "create_mcp_server")
        self.assertTrue(callable(new_run_id))
        self.assertEqual(AgentService.__name__, "AgentService")

    def test_internal_code_and_scripts_do_not_import_deprecated_shims(self) -> None:
        shim_roots = set(LEGACY_NAMESPACE_MAP)
        shim_files = {
            *(PROJECT_ROOT / "queryforge" / pkg.split(".", 1)[1] / "__init__.py" for pkg in LEGACY_PACKAGE_MAP),
            PROJECT_ROOT / "queryforge" / "config.py",
            PROJECT_ROOT / "queryforge" / "observability.py",
        }
        offenders: list[str] = []
        for folder in ("queryforge", "scripts"):
            for py_file in sorted((PROJECT_ROOT / folder).rglob("*.py")):
                if py_file in shim_files:
                    continue
                tree = ast.parse(py_file.read_text(encoding="utf-8"))
                rel = py_file.relative_to(PROJECT_ROOT)
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom) and node.module:
                        if node.module in shim_roots or any(
                            node.module.startswith(f"{root}.") for root in shim_roots
                        ):
                            offenders.append(f"{rel}:{node.lineno} -> from {node.module}")
                    elif isinstance(node, ast.Import):
                        for alias in node.names:
                            if alias.name in shim_roots or any(
                                alias.name.startswith(f"{root}.") for root in shim_roots
                            ):
                                offenders.append(f"{rel}:{node.lineno} -> import {alias.name}")
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
