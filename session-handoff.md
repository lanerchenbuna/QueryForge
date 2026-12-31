# Session Handoff

## Current Objective

2026-12-30 · 完成审核 P0/P1 语义理解修复与 `feat-002`（问数、流式接口、分析规划器及 Studio 共享自主月度变化诊断与多维图表修复）。`feat-001` 与 `feat-002` 均已通过全量离线验收。

## Completed This Session

- 修复连续月份区间、带空格中文年月日、声明维度值（`filter_values`）自然排除/包含筛选、自然语言 `NULL` 必填谓词、`calendar.month_number` 维度授权核验及未解析业务限定词澄清拦截。
- 打通 `/ask`、`/ask/stream`、`/analyze` 与 Studio `DiagnosisView` / `TrustTrace` 的月度变化诊断（共用 `today_provider`、两期独立总量对账、反前提纠正、可比窗口异常扫描及证据引用完整性校验），并修复 Studio `chartSeries` 多维结果柱状图。
- 完成 Studio 双层设计系统（`Core Colors` -> 深浅双模式 `Color System`）与全新几何品牌视觉（`queryforge-logo.svg`、`queryforge-hero.svg`、`queryforge-flow.svg`、`og.png`、`favicon.png` 及全部 6 张 `1440×1000` Retina 实机截图），独立展示语义核验层级并支持多指标图表切换、`⌘Enter` 运行与 CSV 一键复制。
- 整理项目目录与文档结构（归档审核报告至 `docs/reviews/`，新增 `scripts/README.md`，全面重写中英文 `README.md` / `README.zh-CN.md` 并同步 `CHANGELOG.md`）。

## Verification Evidence

- `./init.sh`：运行 1,142 项离线测试，跳过 25 项（均为 PostgreSQL 实机测试），0 失败。
- `make check`：13/13 通过，仓库卫生检查无错误、无警告。
- `make semantic-check`：`no_change`，86/86 通过。
- `make web-check`：ESLint、TypeScript、构建及 37/37 项 Node 测试通过；基于两层色彩与排版规范完成 Studio 界面精细化升级（独立展示语义校验层级、多指标图表切换、消除双表格重复展示、`⌘Enter` 快捷运行与一键复制 CSV）；`AskView` SSR 复验多维图表首项为 `Central / App = 15,507.87`。
- 金标单双候选回放（`docs.demo.replay_project_review --gold 1` / `--gold 2`）：均为 70 条一致（62 `not_run` + 8 `passed`）、0 条错误且已验证、14 条拦截。
- 离线基准（源码摘要前缀 `35db2991e4c1`）：默认 Tier-1 23/23，扩展 32/32，诊断 3/3，`live_tasks_v3` 23/23，Tier-2 集成检查通过。详见 [progress.md](progress.md)。

## Files Changed

- `queryforge/workflow/node/date_parser_node.py`、`queryforge/domain/semantic/`、`queryforge/domain/analysis/binding.py`：日期区间合并、自然筛选/空值/日历月绑定与确定性 AST 证明。
- `queryforge/domain/analysis/change.py`、`queryforge/domain/analysis/diagnostics.py`、`queryforge/application/`、`queryforge/orchestration/`、`queryforge/interfaces/api/app.py`：跨入口月度变化诊断规划、独立对账与证据核验。
- `web/app/lib/change-diagnosis.ts`、`web/app/studio/views/diagnosis-view.tsx`、`web/app/studio/views/ask-view.tsx`、`web/app/studio/query-runtime.ts`、`web/app/lib/trust-trace.ts`：Studio 诊断卡片、证据校验与多维图表。
- `tests/test_review_semantics.py`、`tests/test_change_diagnosis.py`、`web/tests/local-productization.test.mjs`：新增后端与前端回归测试。

## Blockers / Risks

- 离线回放与 Tier-1 衡量确定性治理与编译候选链路，不能替代真实大模型生成准确率评测（Tier-3 需确认账户余额并征得用户同意后再运行）。
- 审核报告第 1 节末尾列出的生产化差距（反思提示词最多携带 20 行结果样本、无 `LIMIT` 策略下问数返回行数超过 1,000 行、金标集重复题目重整）尚未纳入本次修改。

## Next Session Startup

1. 阅读 `AGENTS.md`、`feature_list.json`、`progress.md` 和本文件。
2. 运行 `./init.sh`，确认 1,142 项离线测试基线绿灯后再开展下一项任务。

## Recommended Next Step

按审核报告第 3、4 阶段建议推进生产化与评测集重整：统一 `DatabaseTool` / 问数执行节点的返回行数上限与截断标记，为 `ReflectNode` 增加结果样本脱敏或禁用开关，并在重整去重评测集、获得用户授权后运行 Tier-3 真实模型基准。
