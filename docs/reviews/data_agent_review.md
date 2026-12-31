# QueryForge Data Agent 审核与优化方案

> 以下为修复前的审核记录。第一阶段已落实的行为、验证结果与限制见 [语义契约](../semantic_contracts.md#bound-analysis-requests) 和 [验收记录](../../progress.md)。

2026-12-21 · 审核对象为 `f95da20` 加当前工作区改动 · [离线回放](../demo/replay_data_agent_review.py)

**先修正“答错问题却通过验证”，再把诊断能力接入 Studio。** 同一个 Web 渠道分地区问题，分析规划器算对了，问数路径却能在收到正确 SQL 后选出全渠道结果，并将其标为已验证。增加候选数或强化反思提示词，都无法保证消除这种错误。

建议保留现有两条执行路径、只读 `DatabaseTool`、SQL 策略、指标编译器、证据库及终态规则。最优先的改动是让解析、编译、候选选择和交付逐项核对同一份用户要求。本次只做审核和离线复现，以下修复与产品设计均为建议。

## 1. 先处理三类会误导决策的问题

### P0-1　渠道筛选在候选选择中丢失

在 [零售样例](../../sample_data/retail_orders/README.md) 上提问 `net revenue by region where sales_channel = 'Web'`。独立查询和 `AnalysisPlannerService.analyze` 都得到下表。

| 地区 | Central | East | South | West | 合计 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Web 净收入 | 10,045.65 | 9,048.06 | 21,251.37 | 14,918.19 | 55,263.27 |

给 `AgentService.ask` 提供相同的正确 SQL，脚本模型在反思阶段固定建议通过。单候选拒绝了正确 SQL，理由是缺少按渠道分组。双候选时，第二份相同 SQL 被去重，系统追加的编译候选未带渠道筛选，按地区和渠道分组返回 **12 行**，包含 App 和门店，且 `semantic_validation.verified=true`。这证明现有确定性检查可以放过错误候选，无法据此估计真实模型犯错的频率。

另一个对照是只问 `net revenue where sales_channel = 'Web'`。分别提供 Web、App 和无筛选 SQL，三者都通过了问数路径的语义校验，给出 55,263.27、56,805.96 和 165,460.15。

**定位与改法**

1. [MetricSearchNode](../../queryforge/workflow/node/metric_search_node.py#L194) 在整句中寻找分组词，匹配会跨过 `where`。复用 [extract_filters 和 bind_filters](../../queryforge/domain/semantic/query_constraints.py#L77)，先区分分组、筛选和字面值，再匹配维度。只绑定当前指标允许的字段。
2. [QuerySpecCompiler.for_context](../../queryforge/domain/semantic/query_spec_compiler.py#L79) 和 [SemanticSQLValidator.for_context](../../queryforge/domain/semantic/sql_validator.py#L124) 未传递普通用户筛选。两者从同一份已绑定的 `AnalysisRequest` 取值。参考 [规划执行器](../../queryforge/orchestration/planner/executor.py#L906) 的谓词核对，给模型 SQL 补充别名解析与有效聚合作用域识别。仅传参仍不够，[单指标校验](../../queryforge/domain/semantic/sql_validator.py#L241) 也要检查普通谓词。
3. 在 [候选预览前](../../queryforge/workflow/sql_selector.py#L179) 和 [最终执行前](../../queryforge/workflow/node/execute_sql_node.py#L87) 使用同一规则。漏掉筛选、改值、用 OR 放宽或仅在无关 CTE 中出现的条件均不可通过。无法证明等价时标记未验证。若编译器不能保留全部要求，跳过该候选并记录原因。

**验收**　单候选、双候选和分析规划器都只返回上述四行。另测一个不存在的渠道，任何路径都不能以全渠道结果替代空集。

### P0-2　时间解析和 SQL 校验分别存在缺口

| 请求与路径 | 实际观察 | 正确行为 |
| --- | --- | --- |
| `net revenue in Q1 2024`，分析 | 解析为全年，返回 165,460.15，状态为 `succeeded` | 1 月 1 日至 3 月 31 日为 32,453.73，显式起止日期对照正确 |
| 同上再加 `where store.store_format = 'Outlet'` | 返回 3,984.25 | 当季该业态没有订单，独立查询为 0 条、SUM 为 NULL，应明确无观测值 |
| `net revenue in 2024-02-30`，分析 | 时间条件消失，返回全量收入 | 澄清非法日期，禁止执行无时间限制的业务查询 |
| `net revenue in 2024`，问数 | 传入只查一月的 SQL 也通过验证，返回 9,589.86 | 年度窗口必须完整匹配，全年为 165,460.15 |

[日期规则](../../queryforge/workflow/node/date_parser_node.py#L257) 识别了月份和裸年份，却没有优先识别指定年份的季度。[规划器日期处理](../../queryforge/application/analysis_planner.py#L1224) 将解析异常与不存在时间条件都处理成空值。[边界验证](../../queryforge/domain/semantic/sql_validator.py#L1167) 接受落在所求窗口内部的较短区间，还会分别在多个谓词中寻找上下界。

**改法**　区分无时间要求、已解析、非法、待澄清。解析完整的时间短语，优先处理 `Q1 2024`、`2024 Q1`、`first quarter of 2024` 和“2024 年第一季度”。分开表示目标期、基期和分组粒度。按事件字段、日历和时区规范化区间，在同一有效指标作用域验证完整边界。基期扩展单独记录，不能因此扩大目标期。

**验收**　等价的闭区间与次日开区间均通过，少一天、多一个月、只查一月或非法日期均不能交付为年度答案。分别断言解析结果、最终 SQL 约束、行值和终态，避免正确参考 SQL 遮蔽错误解析。

### P0-3　指标、维度和排名只满足了一部分

| 离线分析请求 | 实际观察 | 建议处理 |
| --- | --- | --- |
| `net revenue by store` | 成功返回一个总数。改用 `by store name` 得到 24 行 | 绑定经审核的门店键与名称，未定义默认展示维度时追问 |
| `按地区统计 net revenue` | 返回全量总数 | 绑定地区同义词，若门店地区和客户地区都合理，列出两者供选择 |
| `net revenue and gross profit` | 成功返回净收入，毛利缺失 | 明确毛利口径尚未定义，询问口径或仅交付标明缺项的部分结果 |
| `net revenue by region and brand_name` | 只按地区分组却成功 | 提示品牌维度不可用，不允许静默丢弃 |
| `net revenue by region top 2` | 返回全部 4 行，问数路径也接受不排序的 4 行 SQL | 按净收入降序，只返回 South 48,709.86、West 46,055.53 |
| `net revenue by channel` | 已匹配 `sales_channel` 仍要求澄清，物理名称可用 | 使用同一份维度同义词表，避免重复判断冲突 |

[请求构造](../../queryforge/application/analysis_planner.py#L565) 主要保存已匹配项。[分组检查](../../queryforge/application/analysis_planner.py#L1243) 只检查英文 `by` 后的单词，词表缺少维度别名。[交付要求](../../queryforge/application/analysis_planner.py#L709) 未绑定排名。若早期就丢失要求，后续证据只能证明缩减后的问题。

**改法**　扩展现有 `AnalysisRequest`，为每个明确要求保存原文、绑定对象、未解析原因和对应校验结果。用户指定的 Top N、排序指标、方向、并列规则与系统行数上限分开处理。将这些约束传到 `QuerySpec`、`require_request` 和恢复指纹中。遇到含糊的指标，只问影响结果的一个问题。

**提示词与校验应同步改动。** 工作区 [生成提示词](../../queryforge/workflow/node/gen_sql_node.py#L427) 要求仅输出用户指定列。问“Which region had the highest net revenue? Return only the region.”时，按净收入总和降序取一行、只投影地区的 SQL 在独立查询中得到 South，却被 [聚合依赖检查](../../queryforge/domain/semantic/sql_ast_index.py#L393) 拒绝。建议显式区分“要返回的指标”和“决定排名的指标”。后者只有在排序表达式实际决定最终选行、方向和数量均吻合时才成立。继续拒绝无关子查询和无效聚合。

## 2. 让用户看清结论的依据

### P0　把执行成功和业务验证分开显示

给问数路径传入以 `SUM(...) OVER ()` 求净收入的候选，得到 `semantic_validation.status=unsupported`、`verified=false`，同时顶层和 `final_answer.status` 都为 `success`。该例数值恰好正确，问题在于未验证状态可能被成功提示掩盖。

[执行节点](../../queryforge/workflow/node/execute_sql_node.py#L96) 记录了不支持的形状，[输出节点](../../queryforge/workflow/node/output_node.py#L109) 仍写入成功。[Studio 信任面板](../../web/app/lib/trust-trace.ts#L137) 展示匹配和工件存在性，而 [结果卡片](../../web/app/studio/views/ask-view.tsx#L479) 使用统一的 GOVERNED 标识。看到 SQL 被允许的用户仍需知道哪些业务口径已被证明。

建议沿用 [QualityGateEvaluator](../../queryforge/orchestration/gates.py) 和 [终态推导](../../queryforge/core/outcomes.py)。受治理指标的必需约束未验证时，按证据可用性返回 `partial` 或 `blocked`，保留原始原因。普通字段查询单独标明指标校验不适用。界面分开展示执行结果、语义校验、时间覆盖和截断状态。REST、SSE、历史回放及报告应保留相同结论，工件数量只表示记录是否齐全。

### P1　把已有诊断做成能继续追问的分析流程

[Studio 请求入口](../../web/app/studio/use-studio-workspace.ts#L332) 使用 `/ask` 或 `/ask/stream`。[代理](../../web/app/api/queryforge/[...path]/route.ts) 已允许 `/analyze`，但 [请求体](../../web/app/studio/query-runtime.ts#L116) 没传会话标识，结果解析也预期顶层 `rows` 和 `columns`。分析接口使用 `succeeded`、嵌套 `answer.rows`，HTTP 400 还可能携带需要澄清的问题。直接换 URL 会丢失有效结果。

1. 先在 Studio 提供“问数”和“分析变化”两种明确入口。简单查询保留原有流程。对已绑定的指标、期间和维度展示解析摘要，再调用分析规划器。无法解析时显示可点击的澄清选项，禁止自动退回不带约束的查询。
2. 给分析结果单独做适配，显示总量、基期、变化量、正负贡献、对账残差和限制。按列角色选图，避免 [固定将第二列转数字](../../web/app/studio/views/ask-view.tsx#L568) 把渠道名称显示成 0。部分结果应保留有证据的中间产物。
3. 问数请求按域和数据版本隔离 `session_id`，切换域或新建分析时清空。规划器还没有同样的会话接口，先用可见的结构化条件继续分析。复用现有 [追问改写](../../queryforge/orchestration/agents/product_analyst.py#L126)，统一 [请求补丁](../../queryforge/domain/analysis/request.py#L359) 的中文捕获逻辑，测试“只看 Web → 按地区 → 前 2 名 → 改成上月”。只保存条件和版本，不写入结果行。

**建议的答案样例**　对[零售诊断题](../../evaluation/diagnostics/regression.jsonl) 分别重算月度总量和各渠道金额后，可以这样交付。

> 2024 年 3 月观测净收入为 10,791.91，较 2 月减少 1,280.05，下降 10.60%。Web 减少 1,369.25，门店减少 94.94，App 增加 184.14，部分抵消了降幅。三个渠道的变化合计与总额变化一致。
>
> 两期数据不足以判断是否异常，期间完整性尚未核验。渠道拆解说明变化分布，无法确定成因。下一步可以比较 Web 订单数和客单价各自的环比变化率，判断哪一项降幅更大。

用 `answer.diagnosis` 和 `evidence_ids` 固定数字来源，由 [EvidenceStore 和 AnswerComposer](../../queryforge/domain/analysis/evidence.py) 校验。将后续问题显示成可选动作，点击后再按原范围运行，避免把假设写成发现。零售样例未声明指标单位，示例未自行补币种。

**可试用的分析摘要提示词**　供可选的文字生成环节使用。相比检索到的通用分析模板，增加了证据引用、短序列处理和因果限制。

> 你负责向业务读者解释已核验的分析结果。只使用这次运行提供的指标定义、对比结果、贡献拆解、完整性状态和证据编号。先说统计范围和变化，再说明主要下降项及抵消项。每个定量结论都要指向输入中存在的证据编号和字段，不自行补算、补零或猜测单位。期间未核验时写明“基于已观测数据”。历史不足时写明“无法判断是否异常”。把可能原因写成一个可核查的后续问题，不把渠道贡献描述成原因。缺少支持时列出待确认条件。不要给出运行是否通过的判断。

由程序核对编号、字段和值是否一致，再渲染最终数字。校验失败时使用确定性摘要并保留未验证提示。

### P2　提示词和成本优化的实验顺序

- **生成前**，只给模型已经授权且与任务相关的指标、维度、连接路径、过滤条件、时间窗口和输出列。保留现有同义词、技能与历史审核机制。完整请求能由编译器表达时，先验证确定性候选，记录跳过模型的原因和覆盖率。
- **生成与修复**，让模型提出候选及未满足条件。将具体错误反馈给修复节点，例如“目标是 Web，当前条件是 App”。让模型区分用户输出列、排序依据和内部审计列。验证仍由代码完成。
- **最小化模型输入**，[反思提示词](../../queryforge/workflow/node/reflect_node.py#L63) 会包含最多 20 行结果样本。对接外部模型前，按敏感性和用途决定是否允许提供值，优先发送列类型、空值率、数量和校验结果。用本地假模型拦截请求体做回归，不将样本发往外部。
- **验证收益**，先用离线反例比较正确候选保留率，再对相同任务做 1 与 2 个候选的配对实验，固定自动技能选择，分别统计准确率、纠错率、查库次数、P95 延迟和每个正确答案的实测成本。真实模型实验需另行确认预算。工作区的 `scripts/prepare_bird_mini_dev.py` 生成空指标和关系集合，默认拼接外部提示。建议分别报告有提示和无提示的 NL2SQL 结果，另设经审核的指标任务评估业务正确性。

## 3. 交付顺序和验收

| 顺序 | 改动范围 | 建议的发布条件 |
| --- | --- | --- |
| 第一批 | 新增反例并锁定正例，修筛选和时间解析，共用请求约束 | Web 与全渠道、季度与全年、无数据与零值均可区分。正确候选保留，漏条件和错值候选均不能通过 |
| 第二批 | 补齐排名、未解析维度、多指标、终态与展示 | 本文反例中错误答案标为已验证的次数为零。明确可答的对照题全部正确，不能靠全部拒答过关 |
| 第三批 | Studio 诊断、追问、证据回看 | 三个诊断样例的独立总量与分组合计一致，缺失基期和短序列显示限制，跨域追问不继承旧条件 |
| 第四批 | 模型上下文、确定性候选优先、按需并行 | 在同一任务和模型版本上做重复配对，报告置信区间、未计价请求及失败样例，再决定默认策略 |

每个问题配一条正确 SQL 和只改变一个条件的错误 SQL。对同一问题比较规划器、单候选、双候选的解析字段、候选被拒原因、结果集和终态。两个核心指标建议分别计算为“错误候选被验证的数量 / 已知错误候选数”和“正确候选被拒绝的数量 / 已知正确候选数”。真实模型另报可答任务正确率与需澄清任务的召回率。

## 4. 证据与复现

范围为本地 SQLite 样例、两个 Python 应用服务、Studio 源码和离线评测。未做浏览器端到端验证、跨数据库回放或付费模型评测。模型生成质量、线上时延和成本均无本次实测结论。

| 检查 | 本次观察 |
| --- | --- |
| `./init.sh` | 运行 1,116 项，跳过 25 项，结果 OK |
| `make semantic-check` | Anime 样例无漂移，86 项契约检查均通过 |
| Tier 1 默认任务 | 23/23 通过，含 17 个脚本化工作流、4 个规划任务、2 个策略探针 |
| Tier 1 诊断任务 | 3/3 通过。分别回放参考分组 SQL 与独立总量 SQL，三个数据域结果均吻合 |

逐条检查 `raw_traces` 发现，17 个脚本化工作流中有 16 个 `semantic_validation.status=not_run`，1 个为 `passed`。其中包含不依赖业务指标的字段查询，不能把未运行比例视为错误率。[retail_orders_regression_5](../../evaluation/tasks/regression.jsonl#L5) 要求首季度订单数，运行时日期上下文是全年，脚本直接给出首季参考 SQL，返回正确计数 96。这说明还需单独核对解析和语义覆盖。复核中，默认任务带参考查询的 19 个结果均与回放吻合，两项策略探针被只读规则拒绝，另两项返回澄清。

从仓库根目录执行以下命令。回放脚本通过 `DatabaseTool` 查询参考数据，运行规划器，并复用 [ScriptedModel](../../scripts/benchmark_runners.py#L16) 固定 SQL 与反思建议。显式选择简单模式，关闭重试和历史检索，使用临时状态目录。脚本只输出观察值，退出码 0 表示回放完成。修复后的判据见上表。

```bash
./init.sh
make semantic-check
LOG_LEVEL=CRITICAL .venv/bin/python -B -m docs.demo.replay_data_agent_review
LOG_LEVEL=CRITICAL .venv/bin/python -B scripts/benchmark_agent.py \
  --tier 1 --gate --report /tmp/queryforge-audit-1221-tier1.json
LOG_LEVEL=CRITICAL .venv/bin/python -B scripts/benchmark_agent.py \
  --tier 1 --tasks-dir evaluation/diagnostics --split dev --split regression \
  --split holdout --gate --report /tmp/queryforge-audit-1221-diagnostics.json
```

- 版本为 Python 3.12.11、SQLite 3.50.4、SQLGlot 28.10.1、Pydantic 2.13.4、PyYAML 6.0.3。基准运行时 Git HEAD 为 `f95da204cbb191ccfd947611370e0d4110602b8a`，工作区含未提交的连接器、生成提示词和其他改动。
- 报告中 `source_sha256` 为 `2fb442d81b6955a73b6e69ae56b8b031c28b9f23a0fe066aa36343288bb28a5b`。零售数据库 SHA-256 为 `04a18a5d5bc8118eae21b88a4159c1857f3caf86d5b0eb527e41a395f855543f`。默认任务与诊断任务的 `gold_sha256` 前缀依次为 `f180f4230a59` 和 `1e20b448f9e7`。
- 使用 `prompt-lookup` 从 prompts.chat 检索并读取 [The Data Detective](https://prompts.chat/prompts/cmv8agbcy0004jm06t4q4wg5l_the-data-detective)，作者 susin1，分类 Startup & Entrepreneurship，未列标签。借鉴其异常、缺失信息与后续行动的检查思路。项目结论来自本地代码和回放，因果判断仍受项目的证据规则约束。
