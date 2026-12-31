"""Convert BIRD Mini-Dev SQLite JSON into QueryForge evaluate_sql.py JSONL format.

Also generates a minimal, physically validated semantic_model.yml per BIRD SQLite
database so QueryForge's governed semantic layer can inspect each database cleanly.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from pathlib import Path

import yaml


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert BIRD Mini-Dev SQLite cases to QueryForge JSONL."
    )
    parser.add_argument(
        "--input",
        default=".queryforge/benchmarks/bird_mini_dev/minidev/MINIDEV/mini_dev_sqlite.json",
        help="Path to mini_dev_sqlite.json",
    )
    parser.add_argument(
        "--databases-dir",
        default=".queryforge/benchmarks/bird_mini_dev/minidev/MINIDEV/dev_databases",
        help="Path to dev_databases directory containing <db_id>/<db_id>.sqlite",
    )
    parser.add_argument(
        "--semantic-models-dir",
        default=".queryforge/benchmarks/bird_mini_dev/semantic_models",
        help="Output directory for generated per-database semantic_model.yml files",
    )
    parser.add_argument(
        "--output",
        default=".queryforge/benchmarks/bird_mini_dev/bird_mini_dev_sqlite.jsonl",
        help="Output JSONL path",
    )
    parser.add_argument(
        "--include-evidence",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Append BIRD evidence hints to the question text (default: True)",
    )
    return parser.parse_args()


def _safe_entity_name(table_name: str, used: set[str]) -> str:
    base = re.sub(r"[^a-zA-Z0-9_]+", "_", table_name).strip("_").lower() or "table"
    if base[0].isdigit():
        base = f"t_{base}"
    name = base
    idx = 2
    while name in used:
        name = f"{base}_{idx}"
        idx += 1
    used.add(name)
    return name


def build_minimal_semantic_model(db_id: str, db_path: Path, out_path: Path) -> None:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        cur = conn.cursor()
        tables = [
            row[0]
            for row in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        entities = []
        used_names: set[str] = set()
        for table in tables:
            escaped = table.replace('"', '""')
            cols_info = cur.execute(f'PRAGMA table_info("{escaped}")').fetchall()
            col_names = [str(row[1]) for row in cols_info]
            if not col_names:
                continue
            pk_cols = [str(row[1]) for row in sorted(cols_info, key=lambda r: r[5]) if row[5] > 0]
            grain = pk_cols if pk_cols else [col_names[0]]
            entities.append(
                {
                    "name": _safe_entity_name(table, used_names),
                    "table": table,
                    "entity_type": "dimension",
                    "primary_key": pk_cols,
                    "grain": grain,
                    "expected_columns": col_names,
                    "allow_additive_columns": True,
                }
            )
    finally:
        conn.close()

    model = {
        "version": 1,
        "name": db_id,
        "description": f"Auto-generated physical semantic model for BIRD Mini-Dev database '{db_id}'.",
        "entities": entities,
        "relationships": [],
        "metrics": [],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(yaml.safe_dump(model, sort_keys=False, allow_unicode=True), encoding="utf-8")


def main() -> int:
    args = parse_args()
    input_path = Path(args.input)
    databases_dir = Path(args.databases_dir)
    semantic_dir = Path(args.semantic_models_dir)
    output_path = Path(args.output)

    raw_cases = json.loads(input_path.read_text(encoding="utf-8"))
    output_path.parent.mkdir(parents=True, exist_ok=True)

    missing_dbs: set[str] = set()
    generated_models: dict[str, Path] = {}
    written = 0

    with output_path.open("w", encoding="utf-8") as fh:
        for item in raw_cases:
            db_id = str(item["db_id"])
            db_path = databases_dir / db_id / f"{db_id}.sqlite"
            if not db_path.exists():
                missing_dbs.add(str(db_path))
                continue

            if db_id not in generated_models:
                sem_path = semantic_dir / f"{db_id}.yml"
                build_minimal_semantic_model(db_id, db_path, sem_path)
                generated_models[db_id] = sem_path

            question = str(item["question"]).strip()
            evidence = str(item.get("evidence") or "").strip()
            if args.include_evidence and evidence:
                question = f"{question}\n\nExternal knowledge (evidence): {evidence}"

            case = {
                "id": f"bird_{item['question_id']}",
                "domain": db_id,
                "category": str(item.get("difficulty") or "unknown"),
                "dialect": "sqlite",
                "database": str(db_path),
                "semantic_model": str(generated_models[db_id]),
                "expected_outcome": "query",
                "question": question,
                "expected_sql": str(item["SQL"]).strip(),
                "follow_up_context": [],
                "candidate_selection": False,
            }
            fh.write(json.dumps(case, ensure_ascii=False) + "\n")
            written += 1

    print(f"Generated {len(generated_models)} semantic models in {semantic_dir}")
    print(f"Wrote {written} cases to {output_path}")
    if missing_dbs:
        print(f"WARNING: missing {len(missing_dbs)} databases: {sorted(missing_dbs)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
