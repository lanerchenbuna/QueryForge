# Session Progress Log

## Current State

2026-12-30 · feat-002 · 自主变化诊断与审核 P0/语义理解修复 · 已通过离线验收

## Evidence of Completion

- 修复连续月份与带空格中文日期合并（`DateParserNode`）、声明维度值与自然排除筛选绑定（`natural_filters.py`、`filter_values`）、自然语言 `NULL` 必填谓词、`calendar month N` 维度授权核验及未解析业务限定词的澄清拦截，消除单/双候选下“答错却标为已验证”的放行路径。
- 打通 `AgentService.ask`、`AgentService.stream`（`/ask`、`/ask/stream`）、`AnalysisPlannerService.analyze`（`/analyze`）与 Studio（`DiagnosisView` + `TrustTrace`）的月度变化诊断：共用同一 `today_provider`、`AnalysisRequest(intent="diagnose")`、两期独立总量对账、反前提纠正、可比月内/整月历史窗口、异常扫描与证据引用校验；任何缺失、重复或悬空证据均在后端和前端按 `blocked` 拦截。
- 修复 Studio `chartSeries` 多维结果可视化：仅在存在唯一非负数值度量列时绘图并拼接全部维度标签（`Central / App = 15,507.87`），多数值列或纯文本列自动回退表格。

## Files and verification

- 语义与诊断绑定：[natural_filters.py](queryforge/domain/semantic/natural_filters.py)、[binding.py](queryforge/domain/analysis/binding.py)、[change.py](queryforge/domain/analysis/change.py)、[date_parser_node.py](queryforge/workflow/node/date_parser_node.py)、[direct_tasks.py](queryforge/application/direct_tasks.py)、[diagnostics.py](queryforge/domain/analysis/diagnostics.py)。
- Studio 诊断与图表：[change-diagnosis.ts](web/app/lib/change-diagnosis.ts)、[diagnosis-view.tsx](web/app/studio/views/diagnosis-view.tsx)、[ask-view.tsx](web/app/studio/views/ask-view.tsx)、[query-runtime.ts](web/app/studio/query-runtime.ts)、[trust-trace.ts](web/app/lib/trust-trace.ts)。
- 回归与契约说明：[test_review_semantics.py](tests/test_review_semantics.py)、[test_change_diagnosis.py](tests/test_change_diagnosis.py)、[local-productization.test.mjs](web/tests/local-productization.test.mjs)、[semantic_contracts.md](docs/semantic_contracts.md#bound-analysis-requests)、[api_reference.md](docs/api_reference.md)、[studio.md](docs/studio.md)、[project_review_2026-12-30.md](docs/reviews/project_review_2026-12-30.md)。

本次验证基于 `f95da20` 加工作区改动，Python 3.12.11、SQLite 3.50.4、SQLGlot 28.10.1、Pydantic 2.13.4、Node 23.11.0。Tier-1 报告源码摘要前缀为 `35db2991e4c1`；默认、扩展、诊断、`live_tasks_v3` 任务集摘要前缀分别为 `f180f4230a59`、`fcd3cecde6bd`、`1e20b448f9e7`、`50573fa619a4`。

```bash
LOG_LEVEL=CRITICAL .venv/bin/python -B -m unittest -q tests.test_bound_analysis_request tests.test_review_semantics tests.test_change_diagnosis
LOG_LEVEL=CRITICAL .venv/bin/python -B -m docs.demo.replay_project_review
LOG_LEVEL=CRITICAL .venv/bin/python -B -m docs.demo.replay_project_review --gold 1
LOG_LEVEL=CRITICAL .venv/bin/python -B -m docs.demo.replay_project_review --gold 2
LOG_LEVEL=CRITICAL .venv/bin/python -B scripts/benchmark_agent.py --tier 1 --skill-mode auto --gate --report /tmp/qf_tier1.json
LOG_LEVEL=CRITICAL .venv/bin/python -B scripts/benchmark_agent.py --tier 1 --split dev --split regression --split holdout --skill-mode auto --gate --report /tmp/qf_expanded.json
LOG_LEVEL=CRITICAL .venv/bin/python -B scripts/benchmark_agent.py --tier 1 --tasks-dir evaluation/diagnostics --split dev --split regression --split holdout --skill-mode auto --gate --report /tmp/qf_diagnostics.json
LOG_LEVEL=CRITICAL .venv/bin/python -B scripts/benchmark_agent.py --tier 1 --tasks-dir evaluation/live_tasks_v3 --split dev --split regression --split holdout --parallel-candidates 1 --skill-mode auto --gate --report /tmp/qf_v3.json
LOG_LEVEL=CRITICAL .venv/bin/python -B scripts/benchmark_agent.py --tier 2 --gate --report /tmp/qf_tier2.json
make semantic-check
make web-check
make check
./init.sh
```

| 检查 | 结果 |
|---|---|
| 零售错答回归 | `January 2024 to March 2024`（32,453.73）、`2024 年 3 月`（10,791.91）、`2024年3月1日`（1,865.75）、`excluding Web` / `不含 Web`（110,196.88）在单候选、双候选、规划器下均与独立 SQL 一致 |
| 84 条单轮金标回放 | `--gold 1` 与 `--gold 2` 均为 **70 条一致**（62 条 `not_run` + 8 条订阅套餐 `passed`）、**0 条错误且已验证**、14 条拦截（6 条未授权 `calendar.month_number` 广告月度题转入拦截澄清） |
| `live_tasks_v3` | **23/23 通过**（`live_support_tickets_holdout_4` 自然空值筛选恢复返回 126） |
| 自主变化诊断 | `/ask`、`/ask/stream`、`/analyze` 对 `Why did net revenue increase in March 2024?` 均指出实际下降 1,280.05（-10.60%）、拆解 Web（-1,369.25）与 App（+184.14）贡献并通过独立总量对账；缺基期返回 `partial`，歧义或非可加指标返回 `needs_clarification` 且不执行 SQL |
| Studio 前端与 SSR | `make web-check` 构建及 **37/37** 测试通过；对齐双层色彩与排版设计规范（0 未定义 CSS 变量、0 斜体），独立展示业务语义核验标签（`Semantic verified` vs `Policy checked · Unbound SQL`），消除双表格重复渲染并支持多指标图表切换与 CSV 复制；SSR 复验 `net revenue by region and channel` 首条 `Central / App = 15,507.87` |
| Tier-1 / Tier-2 | 默认 23/23、扩展 32/32、诊断 3/3、v3 23/23；Tier-2 集成检查通过（`dependency_failures=[]`） |
| 语义漂移与仓库验收 | `make semantic-check` `no_change`（86/86），`make check` 13/13，仓库检查无错误无警告 |
| 全量离线测试 | `./init.sh` 运行 **1,142 项**，跳过 25 项（均为 PostgreSQL 实机测试），无失败 |

## Remaining Limitations

- 月度变化诊断目前仅支持单一可加治理指标的自然月（或月初至今可比窗口）月环比/月同比算术拆解，不证明业务因果，也不覆盖跨季度/周环比或多指标联合归因。
- 审核报告中指出的反思节点 20 行样本脱敏开关、无 `LIMIT` 策略下的统一问数行数上限、金标集去重扩充及付费模型 Tier-3 实测尚未在本次任务范围内修改。

---

## Previous Milestone (2026-12-21 · feat-001 · 第一阶段提高答案可信度)

- 开发前运行 `./init.sh`（1,116 项通过，跳过 25 项），补齐 `Bound analysis requests` 后全量 1,130 项通过、`make check` 13/13、`make semantic-check` 86/86、默认 Tier-1 23/23、诊断 3/3（源码摘要前缀 `862861c8464c`）。
- 回归与回放见 [test_bound_analysis_request.py](tests/test_bound_analysis_request.py) 与 [replay_data_agent_review.py](docs/demo/replay_data_agent_review.py)。
- Harness 工程结构检查通过 `validate-harness.mjs` 达到 100/100。
