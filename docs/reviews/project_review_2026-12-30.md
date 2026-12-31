# QueryForge 项目审核

2026-12-30 · `0.1.0` · `feat/cross-dialect-and-studio-modules` · `f95da20` 与审核开始时的本地工作区

**建议在分析师复核下做小范围试点，暂缓把当前工作区用于自动出报表或无人复核的业务决策。** 项目最有价值的能力是把指标定义、连接路径、执行规则和证据写成可检查的代码。最影响可信度的问题在理解问题这一步。系统一旦漏掉月份或渠道，后续校验可能严格证明一个范围更大的查询，并把它显示为已验证。

| 评估维度 | 判断 | 主要依据 |
| --- | --- | --- |
| 工程与可维护性 | 基础扎实，两条路径的行为需要持续对照 | 执行策略集中，计划、证据、状态有独立模块。问数与分析在解析日期、触发诊断、处理空值方面仍会分歧 |
| 数据分析 | 指标明确时有实用价值 | 显式时间、筛选、Top N 和两期独立对账有可复现的正例。自由表述仍会改变统计范围 |
| 产品体验 | 本地单用户可试用 | 有数据接入、语义审核、历史回放和流式状态。默认图表会误读多维结果，问数页没有接入独立诊断 |
| 评测 | 能验证许多流程，当前证据不足以估计真实模型准确率 | 默认任务和扩展任务出现不同结果。样例有重复，部分题意不明确 |
| 部署 | 建议使用脱敏数据和受控模型端点 | 反思提示包含结果样本，问数返回行数可超过文档所列上限。PostgreSQL 实机测试未运行 |

## 1. 最重要的发现

### P0　正确的 SQL 可能被替换成错误且已验证的 SQL

用仓库[金标集](../../evaluation/gold/nl2sql_multidomain.jsonl)固定模型输出。120 条记录中，去掉 24 条策略探针和 12 条追问，对剩余 84 条单轮查询逐条执行参考 SQL，再让 `AgentService.ask` 收到相同 SQL。下面的“一致”要求返回列名、顺序和行值完全相同。统计单位是题目记录，括号内是按问题与参考 SQL 去重后的数量。

| 版本与生成候选数 | 交付且一致 | 交付错误且标为已验证 | 拦截 |
| --- | ---: | ---: | ---: |
| `f95da20`，1 个 | 84（70） | 0 | 0 |
| `f95da20`，2 个 | 70（60） | 14（10） | 0 |
| 当前工作区，1 个 | 62（57） | 0 | 22（13） |
| 当前工作区，2 个 | 62（57） | 6（6） | 16（7） |

**改动有收益，也有代价。** 固定双候选逐题对比，过去 8 条按动画类型查观看时长的题错误返回了全部类型的时长，现在会被拦住。同时，8 条此前答对的按订阅套餐查收入题也被拦住。原来会算错的 6 条广告收入题仍被放行。这个对照支持保留严格核验，同时优先修正问题解析。

- 62 条一直能交付的记录都显示 `semantic_validation.status=not_run`。它们通过了 SQL 策略检查，业务指标校验未运行。普通字段查询可以有此状态。
- 16 条拒答来自观看时长和订阅收入题，去重后为 7 道。当前规则要求把 `for Series anime`、`for the Fan plan` 等筛选写成显式比较。拒绝无法可靠绑定的条件是合理的，但会降低自然语言可用性。
- 其余 6 条是同一模板的月份变体 `platform_monetization_19` 至 `24`。每道题都给了两份相同的参考 SQL。系统拒绝第一份，去重第二份，再选中自己编译的全期总额，返回 `success` 和 `verified=true`。这说明确定性校验会误放行，不能据此估算线上发生率或双候选的平均收益。

| 广告收入题指定的日历月 | 1 月 | 2 月 | 3 月 | 4 月 | 5 月 | 6 月 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 参考 SQL 与独立分月汇总 | 297.3498 | 270.2178 | 296.1550 | 282.8416 | 296.4470 | 288.0341 |
| 工作区双候选交付 | 3480.1066 | 3480.1066 | 3480.1066 | 3480.1066 | 3480.1066 | 3480.1066 |

参考题按所有年份的日历月统计。独立复核直接从事实表日期键取月份，六个值分别吻合。全期合计恰好是 3480.1066。[指标定义](../../sample_data/anime_streaming/semantic_model.yml#L1513)允许 `calendar.month`，没有明确列出参考 SQL 使用的 `calendar.month_number`。即使不能证明该查询符合指标契约，也应保留月份要求并澄清，不能返回全期结果。

同一问题在零售样例上也能复现。下面四例的单候选都拦截了指定范围的 SQL。双候选和不调用模型的 `AnalysisPlannerService.analyze` 都返回了表中的错误值。

| 零售提问 | 独立查询 | 实际交付 | 解析后的范围 |
| --- | ---: | ---: | --- |
| `net revenue from January 2024 to March 2024` | 32,453.73 | 20,381.77 | 仅一月和三月，漏掉二月 12,071.96 |
| `net revenue in 2024 年 3 月` | 10,791.91 | 165,460.15 | 全年 |
| `2024年3月1日的 net revenue` | 1,865.75 | 10,791.91 | 三月整月 |
| `net revenue excluding Web` | 110,196.88 | 165,460.15 | 所有渠道 |

**关键对照**　同一数据库上，`net revenue in Q1 2024` 和 `net revenue where sales_channel <> 'Web'` 在单候选、双候选、规划器三种路径分别稳定得到 32,453.73 和 110,196.88。原有[零售回放](../demo/replay_data_agent_review.py)中，Web 分地区、前两名及无观测值案例也按预期处理。

**定位**　[日期合并](../../queryforge/workflow/node/date_parser_node.py#L347)只将连接词两侧的显式单日合成连续区间。[中文月份匹配](../../queryforge/workflow/node/date_parser_node.py#L296)无法完整处理带空格的年月和中文日。[筛选提取](../../queryforge/domain/semantic/query_constraints.py#L87)漏掉 `excluding`，得到空筛选。[候选编译](../../queryforge/domain/semantic/query_spec_compiler.py#L98)和[谓词核验](../../queryforge/domain/semantic/sql_validator.py#L1108)共用这份缺条件的请求，正确条件被判为多余。[并行候选节点](../../queryforge/workflow/node/parallel_candidates_node.py#L89)随后追加了能通过校验的错误候选。

**建议验收**　先记录原问题中每个时间、排除和限定短语的绑定结果。任何影响统计范围而未解析的短语都应触发澄清。把同义改写、遗漏条件和正确 SQL 配成正反例，同时断言请求、预览候选、最终值和终态。保留现有显式条件正例，防止用一律拒答换取零误放行。

### P1　问卷空值题出现可复现回归

[支持工单题](../../evaluation/live_tasks_v3/holdout.jsonl#L4)问有多少份满意度调查的评分为空。通过 `DatabaseTool` 执行参考 SQL 得到 126。相同数据、配置、题目和规则下，`f95da20` 通过 23/23，当前工作区连续两次通过 22/23，唯一失败都是这道题。把问题改成 `csat response count where csat_score IS NULL`，问数能返回 126。

[空值识别](../../queryforge/domain/semantic/request_contract.py#L75)能提取 `NULL score`，[专用检查](../../queryforge/domain/semantic/sql_validator.py#L669)要求 SQL 包含该谓词。但这项要求没有进入请求的 `filters`，[通用检查](../../queryforge/domain/semantic/sql_validator.py#L1140)又将它认作额外限制。关闭重试可直接看到拒绝。基准最后报错缺少 `fixed_sql`，发生在脚本模型进入修复节点之后。建议将空值要求绑定为同一份必需谓词，在持续集成中同时验证自然语言、显式写法和漏掉空值条件的反例。

### P1　问数、诊断及图表给用户的证据不同

提问 `Why did net revenue increase in March 2024?` 时，[分析规划器](../../queryforge/application/analysis_planner.py#L558)核对两期总量和渠道贡献，指出三月比二月**下降 1,280.05**，没有顺着错误前提编造增长原因，并明确历史不足以判断异常。这里的拆解能解释金额差额分布，无法证明业务因果。

给[问数入口](../../queryforge/workflow/node/metric_search_node.py#L44)只提供三月总额 SQL，系统返回 10,791.91 和已验证状态，没有比较、前提纠正或归因。`feat-002` 仍在开发中。[Studio](../../web/app/studio/use-studio-workspace.ts#L332)默认调用问数或其流式接口。建议显式接入诊断，在仅获取单期数字时标明缺少比较证据。

对 `net revenue by region and channel` 的 12 行结果运行实际 [AskView](../../web/app/studio/views/ask-view.tsx#L544) 服务端渲染。首行是 `Central / App / 15507.87`，默认图表却显示 `sales_channel by region`，前八个值均为 0。[绘图代码](../../web/app/studio/views/ask-view.tsx#L569)将第二列渠道名强转为数字，转换失败后填零。建议依据列角色选择度量，多维时优先展示表格，独立展示业务校验状态。

### P1　实际数据流与部署说明有差距

- **模型输入。** [反思节点](../../queryforge/workflow/node/reflect_node.py#L62)把 SQL、执行结果前 20 行等写入模型输入。用本地脚本模型核对，订单明细编号查询的前 20 行与模型收到的样本完全一致。[中文说明](../../README.zh-CN.md#L457)提到表结构和用户问题，容易让使用者漏评结果样本。建议明确列出可能发送的数据，提供禁用样本或按敏感级别脱敏的选项。本次未向外部模型发送这些数据。
- **结果行数。** [运行上限](../runtime_limits.md#L40)列出 1,000 行。零售策略允许省略 `LIMIT`，问数查询全部订单行编号实际返回 1,214 行，`truncated=false`。[SQL 策略](../../queryforge/domain/security/sql_policy.py#L442)仅在有上限时检查数值，[问数执行节点](../../queryforge/workflow/node/execute_sql_node.py#L44)直接使用 `DatabaseTool`，[工具注册表的截断](../../queryforge/orchestration/tools/registry.py#L492)没有覆盖这条调用链。建议在统一执行边界限制读取量，显式报告截断并验证汇总完整性。此次只测了行数，未测字节上限和压力负载。

## 2. 工程价值和评测边界

**值得保留的设计。** 抽查两条主路径，问数与计划执行均通过 [DatabaseTool](../../queryforge/infrastructure/tools/database_tool.py#L114) 的 AST 策略，SQLite 使用[只读连接](../../queryforge/infrastructure/db/sqlite_connector.py#L39)。[计划验证](../../queryforge/orchestration/planner/plan.py#L190)、[证据校验](../../queryforge/domain/analysis/evidence.py#L818)和[两期独立对账](../../queryforge/domain/analysis/diagnostics.py#L75)分别处理不同失败条件。出现错误时可以定位到请求、候选、执行或展示。上述正例说明这些机制确实能阻止一部分错误。这个判断限于已检查的代码和样例。

**默认检查覆盖到哪里。** 默认 Tier-1 通过的 23 题里，17 题使用脚本工作流，其中 16 题业务校验为 `not_run`，1 题为 `passed`。另有 4 题走规划器、2 题是策略探针。默认验收没有覆盖上述 `live_tasks_v3` 回归。[脚本模型](../../scripts/benchmark_runners.py#L16)直接给出参考 SQL 并建议反思通过。离线结果可以衡量系统如何接收、拦截和替换 SQL，无法推算真实用户提问的正确率、响应时间或费用。

**题目本身也要审核。** 120 条金标按问题加参考 SQL 或策略探针去重后为 100 组，24 条多表题只有 10 组。12 条指标题中有 8 条只说“计算第几个指标”，例如 [engagement metric 1](../../scripts/generate_nl2sql_gold.py#L216) 和 [monetization metric 1](../../scripts/generate_nl2sql_gold.py#L299)。题干未说明业务含义，参考 SQL 已经指定答案。[手动模型工作流](../../.github/workflows/model-eval.yml#L18)默认取前 40 条，[读取函数](../../scripts/evaluate_sql.py#L159)按文件顺序截取，全是 `anime_content`。本次发现的广告收入和订阅套餐问题都在这个范围之外。

**发布前建议按以下顺序验收**

1. 同一请求从解析到交付都要保留关键限定词。先把上面的错误成功案例加入回归。可答的正例必须给出正确值，暂不支持的范围必须明确追问。
2. 让问数、诊断、流式响应和 Studio 共享已核验的业务范围与未满足要求。修复双候选错误放行、空值回归、图表误读和查询上限差异，再扩大试用。
3. 新增按域与题型分层、去重且定义清楚的评测集，保留旧版本作可比对照。单列错误放行、正确候选被拒、澄清和未执行语义校验的数量。在获得预算许可后，再用真实模型和未参与开发的数据重复测量。

## 3. 复现记录

审核开始时 Git 显示 41 个变更路径。[任务表](../../feature_list.json)将 `feat-001` 标为完成、`feat-002` 标为进行中。`binding.py`、`change.py`、`request_proof.py` 等仍未跟踪，当前行为不能直接归给已提交版本。对照版本通过 `git archive` 单独展开，未切换用户分支。两版的任务、样例数据库、语义模型、策略和运行参数相同。

| 检查 | 结果 |
| --- | --- |
| `./init.sh` | 开始及复验均运行 1,130 项，跳过 25 项，无失败。单独运行适配器套件，71 项中的 25 个跳过均为 PostgreSQL 实机测试 |
| `make check` | 13/13，仓库检查无错误、无警告 |
| `make semantic-check` | `no_change`，86/86 |
| `make web-check` | ESLint、TypeScript、构建及 33/33 项 Node 测试通过 |
| 离线 Tier-1 | 默认 23/23，加入 holdout 共 32/32，独立诊断 3/3。三个分母不可相加 |
| 离线 Tier-1，`live_tasks_v3` | 提交版 23/23，工作区两次 22/23，门槛未通过 |
| 离线 Tier-2 | 集成依赖与跳过检查通过，`failures=[]` |

Python 3.12.11，SQLite 3.50.4，SQLGlot 28.10.1，Pydantic 2.13.4，PyYAML 6.0.3，DuckDB 1.5.5，Node 23.11.0，npm 10.9.2。Tier-1 源码摘要前缀为 `b438786ddea8`（提交版）和 `98a86ca47362`（工作区）。默认、扩展、诊断、v3 的任务摘要前缀依次为 `f180f4230a59`、`fcd3cecde6bd`、`1e20b448f9e7`、`50573fa619a4`。金标文件 SHA-256 前缀为 `97a2e59aa190`。仅使用仓库合成数据。未做真实模型评测、浏览器交互走查、生产压测或 PostgreSQL 联机验证。

### 本地执行

在仓库根目录逐项运行。最后一项 v3 在本次工作区退出码为 1。原始报告留在临时目录，结论与限制保存在本文。

```bash
out=$(mktemp -d)
export LOG_LEVEL=CRITICAL
./init.sh
make check
make semantic-check
make web-check
.venv/bin/python -B -m unittest -v tests.test_postgres_adapter_contract tests.test_db_adapter_contract
.venv/bin/python -B -m docs.demo.replay_data_agent_review
.venv/bin/python -B -m docs.demo.replay_project_review > "$out/examples.jsonl"
.venv/bin/python -B -m docs.demo.replay_project_review --gold 1 > "$out/single.jsonl"
.venv/bin/python -B -m docs.demo.replay_project_review --gold 2 > "$out/dual.jsonl"
.venv/bin/python -B scripts/benchmark_agent.py --tier 1 --gate --report "$out/tier1.json"
.venv/bin/python -B scripts/benchmark_agent.py --tier 1 --split dev --split regression --split holdout --gate --report "$out/expanded.json"
.venv/bin/python -B scripts/benchmark_agent.py --tier 1 --tasks-dir evaluation/diagnostics --split dev --split regression --split holdout --gate --report "$out/diagnostics.json"
.venv/bin/python -B scripts/benchmark_agent.py --tier 2 --gate --report "$out/tier2.json"
.venv/bin/python -B scripts/benchmark_agent.py --tier 1 --tasks-dir evaluation/live_tasks_v3 --split dev --split regression --split holdout --parallel-candidates 1 --skill-mode auto --gate --report "$out/v3.json"
```

[审核回放脚本](../demo/replay_project_review.py)使用隔离的临时目录，固定日期 2024-12-31、简单模式、自动技能、零重试，不读历史或向量库。`--gold 2` 让模型两次提供同一参考 SQL，专门检查系统追加的编译候选。结果文件最后一行是统计，前面保留逐题输入和实际 SQL。退出码 0 仅表示回放完成。

<details>
<summary>对照提交版，独立核算月份并检查题目分布</summary>

```bash
root=$PWD
mkdir -p "$out/head"
git archive f95da20 queryforge scripts evaluation sample_data models.yml pyproject.toml | tar -xf - -C "$out/head"
(
  cd "$out/head" || exit 1
  "$root"/.venv/bin/python -B - --gold 1 < "$root"/docs/demo/replay_project_review.py > "$out/head-single.jsonl"
  "$root"/.venv/bin/python -B - --gold 2 < "$root"/docs/demo/replay_project_review.py > "$out/head-dual.jsonl"
  "$root"/.venv/bin/python -B scripts/benchmark_agent.py --tier 1 --tasks-dir evaluation/live_tasks_v3 --split dev --split regression --split holdout --parallel-candidates 1 --skill-mode auto --gate --report "$out/head-v3.json"
)
.venv/bin/python -B - <<'PY'
from collections import Counter
from pathlib import Path
from docs.demo.replay_project_review import reference, load_datasets
from scripts.evaluate_sql import load_cases

d = load_datasets()["anime_streaming"]
print(reference(d, "SELECT (impression_date_key / 100) % 100 AS m, SUM(revenue_usd) AS ad_revenue "
                   "FROM fact_ad_impression GROUP BY m ORDER BY m").rows)
print(reference(d, "SELECT SUM(revenue_usd) FROM fact_ad_impression").rows)
cases = load_cases(Path("evaluation/gold/nl2sql_multidomain.jsonl"))
print(Counter(c["domain"] for c in cases[:40]))
print(len({(c["question"], c["expected_sql"]) for c in cases if c["category"] == "multi_table"}))
print(sum("metric " in c["question"] for c in cases if c["category"] == "metric"))
PY
```

</details>

<details>
<summary>以真实组件静态渲染复查图表</summary>

```bash
.venv/bin/python -B -m docs.demo.replay_project_review --chart > "$out/chart.json"
(
  cd web || exit 1
  INPUT="$out/chart.json" node --conditions=import --input-type=commonjs - <<'JS'
const fs = require('node:fs'), ts = require('typescript');
for (const ext of ['.ts', '.tsx']) {
  require.extensions[ext] = (m, fileName) => m._compile(ts.transpileModule(fs.readFileSync(fileName, 'utf8'), {
    fileName, compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX}
  }).outputText, fileName);
}
const {createElement} = require('react');
const {renderToStaticMarkup} = require('react-dom/server');
const {normalizeQueryResult} = require('./app/studio/query-runtime.ts');
const {AskView} = require('./app/studio/views/ask-view.tsx');
const payload = JSON.parse(fs.readFileSync(process.env.INPUT, 'utf8'));
const result = normalizeQueryResult(payload);
const html = renderToStaticMarkup(createElement(AskView, {
  result, domain: {id:'review', name:'Retail', isSample:false, status:'ready'},
  query:payload.question, hasSources:true, connection:'live', runs:[], isRunning:false,
  streaming:false, useStreaming:false, streamState:null
}));
const labels = [...html.matchAll(/class="horizontal-bar-row".*?<strong>(.*?)<\/strong>/g)].map(i => i[1]);
console.log(payload.columns, payload.rows.slice(0, 2), labels);
JS
)
```

</details>

评审方法参考 `prompt-lookup` 检索的 [Act as a Take-Home Coding Assignment Reviewer](https://prompts.chat/prompts/cmwood5z7000djp08fym6t3q1_act-as-a-take-home-coding-assignment-reviewer)，作者 Fatih Kadir Akın，分类 HR & Recruiting，标签 Developer、Evaluation、Anti Bias、Interview、Code Review、Recruiting。采用其按目标分项核对证据、检查偏差的思路。所有项目判断均来自本地代码与实测。

## 4. 同日修复复验（源码摘要 `35db2991e4c1`）

针对第 1 节中的 P0 错误放行、空值回归、问数诊断割裂与多维图表误读完成修复后，使用同一套命令和样例复验：

| 检查项 | 审核时工作区（`98a86ca47362`） | 修复后工作区（`35db2991e4c1`） |
| --- | --- | --- |
| 84 条单轮金标回放（`--gold 1`） | 62 一致 / 0 错误已验证 / 22 拦截 | **70（60）一致** / **0 错误已验证** / 14（10）拦截 |
| 84 条单轮金标回放（`--gold 2`） | 62 一致 / 6 错误已验证 / 16 拦截 | **70（60）一致** / **0 错误已验证** / 14（10）拦截 |
| 零售四道错答复现（单候选 / 双候选 / 规划器） | 20,381.77 / 165,460.15 / 10,791.91 / 165,460.15 | **32,453.73 / 10,791.91 / 1,865.75 / 110,196.88**（三路径一致） |
| `live_tasks_v3`（23 题，`--skill-mode auto`） | 22/23（`live_support_tickets_holdout_4` 失败） | **23/23 通过**（`csat_score IS NULL` 返回 126） |
| 问数 / 流式 / 规划器月度变化诊断 | 问数仅返回单期总额 10,791.91 | `/ask`、`/ask/stream`、`/analyze` 与 Studio 共享独立对账、反前提纠正（`-1,280.05`）和证据引用 |
| Studio 多维图表（`net revenue by region and channel`） | `sales_channel by region`，前 8 项为 0 | `net_revenue by region / sales_channel`，首项 `Central / App = 15,507.87` |
| 全量离线测试与前端检查 | Python 1,130 项（跳过 25），Web 33/33 | **Python 1,142 项（跳过 25）**，**Web 36/36**，`make check` 13/13，`make semantic-check` 86/86 |

**仍保留的边界（后续工作）：** 反思提示词最多携带 20 行结果样本、无 `LIMIT` 策略下的问数返回行数上限统一（`fact_order_item` 仍返回 1,214 行）、金标集去重与扩充，以及付费模型 Tier-3 真实准确率基准尚未在本次范围内修改或执行。
