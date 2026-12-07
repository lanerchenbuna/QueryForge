# QueryForge Adopters & Early Case Studies

QueryForge is currently an open-source, local-first project (`v0.1.x`). All bundled datasets in `sample_data/` (`anime_streaming`, `retail_orders`, `support_tickets`) are **synthetic reference datasets** — we do not list unverified customer logos or fabricated user counts.

If your team or organization is evaluating or running QueryForge (locally, via MCP, or behind an internal REST service), we welcome anonymized or named case studies via Pull Request or [GitHub Issues](https://github.com/lanerchenbuna/QueryForge/issues).

## Verified Reference Workloads (Bundled)

| Workload | Backend | Schema & Scale | Governance Scope |
| --- | --- | --- | --- |
| Anime Streaming Platform (Synthetic) | SQLite / DuckDB mirror | 15 tables, 370,762 rows, star + bridge joins | 86 semantic contract checks, SQL AST policy, PII column allowlist |
| Retail Orders (Synthetic) | SQLite | 6 tables, 2,264 rows | Governed revenue/margin metrics, multi-step period comparison & diagnostics |
| Support Tickets (Synthetic) | SQLite | 6 tables, 1,082 rows (incl. 0-row SLA breach fact) | Data-absence detection, fail-closed clarification & partial-evidence handling |

## Community Adopters

_Be the first team to list your deployment here._

| Organization / Team (Optional) | Industry / Domain | Backend & Model | Schema Size (Tables / Metrics) | Observed Impact (Before vs. After) |
| --- | --- | --- | --- | --- |
| _Open for submissions_ | — | — | — | — |

## Case Study Submission Template

To share an anonymized or public case study, add a row above or open an issue with:

- **Deployment mode**: Local Studio / CLI / Internal REST API / MCP Server
- **Database & scale**: Engine (SQLite / DuckDB / PostgreSQL), table count, approximate row volume
- **Semantic coverage**: Number of governed entities, metrics, and SQL policy rules
- **Model provider**: Provider and model version used (BYOK)
- **Measured impact**: First-pass SQL execution / semantic accuracy, policy rejection catch rate, or analyst review time reduction
