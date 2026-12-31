<div align="center">

<img src="docs/assets/queryforge-logo.svg" width="76" height="76" alt="QueryForge 标志">

# QueryForge

### 受治理的 AI 数据分析平台 — 从自然语言到确定性证明的 SQL 与可对账归因诊断

把业务提问转化为安全、可审计的只读查询与有证据引用的月度变化诊断，统一支持 **SQLite**、**DuckDB** 与 **PostgreSQL**。

[English](README.md) · [产品界面](#产品界面) · [快速开始](#快速开始) · [系统架构](#系统架构) · [项目文档](#项目文档)

![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white)
![Dialects](https://img.shields.io/badge/数据库引擎-SQLite%20%7C%20DuckDB%20%7C%20PostgreSQL-1F6F3F)
![SQLGlot](https://img.shields.io/badge/AST%20安全策略-SQLGlot-313131)
![Semantic Checks](https://img.shields.io/badge/语义契约检查-86%2F86-46926B)
![Tests](https://img.shields.io/badge/离线测试-1142%20passed%2C%2025%20skipped-2EA44F)
![Offline Acceptance](https://img.shields.io/badge/自动验收-13%2F13-181818)
![License](https://img.shields.io/badge/License-Apache--2.0-blue.svg)

<br>

<img src="docs/assets/queryforge-hero.svg" width="100%" alt="QueryForge — 从自然语言经过语义契约与 AST 安全门禁到已核验证据的受治理分析架构">

</div>

---

QueryForge 是一个本地优先、以数据域（Data Domain）为第一入口的受治理 AI 数据分析与 NL2SQL 平台，围绕一条核心工程不变量构建：
**确定性代码门禁高于大模型判断 —— 模型生成的 SQL 必须像生产代码一样经过静态与语义证明，绝不直接轻信自然语言输出。**

用户先创建或选择相互隔离的数据域（如零售交易、客服工单，或内置的 Anime Streaming 示例域），在域内上传数据并评审语义契约，再发起指标查询或变化归因。所有 SQL 统一经由唯一的 `DatabaseTool` 边界执行，依次通过 SQLGlot AST 只读策略、业务语义口径证明与 `EvidenceStore` 证据核验后，才允许交付为已验证结果。

> Studio 默认面向本地单用户桌面工作流，采用只读 SQLite 分析与域隔离的 D1/R2 本地持久化；CLI 与编程接口同时支持只读 DuckDB 与 PostgreSQL 适配器。

## 产品界面

QueryForge Studio 基于双层色彩令牌（`Core Colors` → 深浅双模式 `Color System`）、`Geist` / `Geist Mono` 字体体系与严格的 Tailwind 字阶及嵌套圆角规范打造。以下截图均采集自本地实际运行的 **1440 × 1000** Retina 桌面视口（内置 Anime Streaming 合成示例域，离线演示数据均显式保留 **DEMO** 标识）。

<div align="center">
  <img src="docs/assets/queryforge-studio-domains.png" width="100%" alt="QueryForge 数据域中心：创建和切换相互隔离的业务上下文">
  <sub><b>Data Domains（数据域中心）</b> · 创建或切换相互隔离的业务上下文，清晰展示从接入到分析的四步激活路径。</sub>
</div>

<br>

<div align="center">
  <img src="docs/assets/queryforge-studio-overview.png" width="100%" alt="QueryForge Studio 总览：86/86 语义契约健康度、核心指标卡片与治理宣言">
  <sub><b>Overview（工作台总览）</b> · 直接发起受治理查询，查看 86/86 项语义契约健康度、趋势概览与运行时状态。</sub>
</div>

<br>

<div align="center">
  <img src="docs/assets/queryforge-studio-semantic.png" width="100%" alt="QueryForge 语义工作台：实体检索、自适应缩放关系图与契约检查器">
  <sub><b>Semantic Studio（语义工作台）</b> · 检索实体与业务指标，缩放查看实体关系图，核查粒度、归属人与安全 Join Path。</sub>
</div>

<br>

<div align="center">
  <img src="docs/assets/queryforge-studio-analysis.png" width="100%" alt="QueryForge 分析工作区：独立业务语义校验徽标、多指标图表切换、生成 SQL、CSV 复制与 Trust Trace">
  <sub><b>Ask &amp; Analyze（问数与诊断工作区）</b> · 独立标识业务语义核验层级，自由切换多指标柱状图，并排对比 SQL、右对齐等宽数据表与右侧 Trust Trace 证据链。</sub>
</div>

<details>
<summary><b>展开查看 Data Sources（数据源）与 Run History（运行历史）界面</b></summary>

<br>

<div align="center">
  <img src="docs/assets/queryforge-studio-sources.png" width="100%" alt="QueryForge 数据源管理：物理表清单检索与五步原子发布流水线">
  <sub><b>Data Sources（数据源管理）</b> · 搜索物理表与语义覆盖率，在当前域内通过五步原子流水线上传并评审 CSV / Parquet 数据。</sub>
</div>

<br>

<div align="center">
  <img src="docs/assets/queryforge-studio-runs.png" width="100%" alt="QueryForge 运行历史：状态筛选、搜索、DEMO 溯源标签与 JSON 审计导出">
  <sub><b>Run History（运行历史）</b> · 按状态筛选或搜索历史提问，零模型调用回放绑定原数据版本的快照，并支持导出 JSON 审计记录。</sub>
</div>

</details>

## 为什么选择 QueryForge？

大多数 NL2SQL 工具在大模型吐出一条 `SELECT` 语句后就结束了；QueryForge 用确定性代码覆盖从意图绑定到证据交付的完整闭环：

| 常见分析失真与风险 | QueryForge 的确定性治理机制 |
| --- | --- |
| **自然语言条件被静默丢弃**（漏掉连续月份、`不含 Web` 或空值条件却标为已验证） | 在生成 SQL 前统一绑定 `AnalysisRequest`（连续日历区间、声明维度 `filter_values` 自然排除/切片、必填 `NULL` 谓词）；遇到未解析业务限定词直接进入澄清拦截，绝不静默扩大统计口径 |
| **越权访问或写库风险** | 唯一执行边界 `DatabaseTool` 基于 SQLGlot 解析 AST，强制单条只读语句、表/列白名单、连接与行数预算，并在引擎层使用只读连接 |
| **指标公式漂移与多表连接扇出** | `SemanticSQLValidator` 与 `QuerySpecCompiler` 对照 YAML 语义契约核验指标表达式、比例分子分母、跨事实表先聚合后连接以及已评审的 Join Path |
| **“为什么变化”类问题胡乱归因** | `/ask`、`/ask/stream`、`/analyze` 与 Studio 共用 `AnalysisPlannerService` 月度变化诊断：两期独立总量与分组合计零残差对账、自动纠正错误涨跌前提、检查可比窗口历史异常，并为每条结论绑定 `[1][2]` 证据编号 |
| **前端把“语法合法”混同于“业务正确”** | 回答卡片独立展示 `Reconciled diagnosis`（双期对账诊断）、`Semantic verified`（业务语义已证明）与 `Policy checked · Unbound SQL`（普通字段查询，仅通过只读策略） |
| **多业务域上下文串染** | 数据源、语义模型、SQL 策略、会话记忆与历史回放快照均严格绑定 `domain_id` 与 `data_version` |

## 快速开始

### 1. 安装环境

环境要求：**Python 3.11 或 3.12**；前端 Studio 需要 **Node.js 22.13+**。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
cp -n .env.example .env
```

按需安装可选组件：`pip install -e ".[api,mcp,assets,duckdb,postgres,vector]"` 或直接运行 `make install-all`。

### 2. 配置模型密钥

在 `.env` 中配置任一 LLM Provider（[`models.yml`](models.yml) 已内置 OpenAI-compatible、Claude、Gemini、Qwen、DeepSeek 与 GLM 映射）：

```dotenv
LLM_PROVIDER=deepseek
DEEPSEEK_API_KEY=your-api-key
```

### 3. 运行受治理 CLI 查询

```bash
queryforge --prepare-sample-data

# 单步受治理问数
queryforge \
  --database sample_data/anime_streaming/anime_streaming.sqlite \
  --question "Which anime generated the most watch hours?"

# 带显式语义模型与安全策略的多跳跨事实指标查询
queryforge \
  --database sample_data/anime_streaming/anime_streaming.sqlite \
  --semantic-model sample_data/anime_streaming/semantic_model.yml \
  --sql-policy sample_data/anime_streaming/sql_policy.yml \
  --question "Compare watch completion and merchandise GMV by anime genre"
```

### 4. 启动 QueryForge Studio 可视化工作台

```bash
# 终端 1：启动受治理 Python API（可选；未启动时示例域自动以显式 DEMO 模式供浏览）
python -m pip install -e ".[api,assets]"
queryforge --serve-api --api-host 127.0.0.1 --api-port 8000

# 终端 2：启动 QueryForge Studio
make web-install
make web-dev
```

浏览器打开 <http://localhost:3000>：

1. **Data Domains**：选择内置 Anime Streaming 示例域，或新建空白业务数据域。
2. **Data Sources**：上传 CSV 或 Parquet，查看有界采样画像，完成强制语义评审并原子发布数据与契约。
3. **Semantic Studio**：搜索实体与指标，缩放适配关系图，核查受治理 Join Path。
4. **Ask & Analyze**：输入问题（支持 `⌘Enter` 快捷运行），切换多指标图表或列结构摘要，查看带 `[1]` 证据引用的月度对账诊断，一键复制 SQL 或 CSV，并在右侧核查 Trust Trace。
5. **Run History**：按状态筛选或检索运行记录，回放绑定原数据版本的快照或导出 JSON。

## 系统架构

<div align="center">
  <img src="docs/assets/queryforge-flow.svg" width="100%" alt="QueryForge 受治理运行时架构图">
</div>

所有传输入口（Studio、CLI、REST、SSE、MCP、Gateway）统一汇聚至应用门面，按五个确定性阶段流转：

```text
01 意图绑定与路由 → 02 候选编译或规划 → 03 AST 与语义证明门禁 → 04 DatabaseTool 只读执行 → 05 独立对账与证据交付
```

终态推导（`succeeded`、`needs_clarification`、`blocked`、`partial`、`failed`、`cancelled`）、AST 策略、语义校验和证据完整性全部由确定性代码裁决，大模型无权自行宣布验证通过。

## SQL 安全与业务语义契约

### 只读 AST 安全策略（`SQLPolicyEngine`）

```yaml
version: 1
name: anime_streaming
allowed_tables:
  - fact_watch_session
  - dim_anime
require_limit: true
max_limit: 500
max_tables: 2
max_joins: 1
allow_cross_join: false
```

任何写操作/DDL、多语句注入、高危函数、递归 CTE、笛卡尔积连接、未授权表列或超出表/连接/行数预算的查询，均在触达数据库前被拦截并返回结构化 `SQL_SECURITY_ERROR`。

### 可执行的业务语义契约（`SemanticModel`）

```yaml
metrics:
  - name: watch_hours
    description: Total valid viewing time in hours.
    entity: watch_session
    aggregation: sum
    expression: SUM(fact_watch_session.watch_seconds) / 3600.0
    default_filters:
      - fact_watch_session.is_valid = 1
    allowed_dimensions: [calendar.month, anime.title, watch_session.device]
    time_field: fact_watch_session.watch_date_key
    owner: engagement-analytics
    sensitivity: internal
```

- **自然语言筛选与未解析限定词拦截**：维度可声明经审核的 `filter_values`（如 `[Web, App, In-Store]`），使 `excluding Web`、`不含 Web`、`2024 年 1 月至 3 月` 等表达精确绑定为必选谓词；未知地区、未授权月份编号（`calendar.month_number`）或含糊时间词自动转入澄清。
- **跨事实表与比例指标保护**：多事实表指标先在各自事实粒度独立聚合再按公共维度对齐；比例指标强制基于声明的 `numerator` / `denominator` 重算，禁止对分组比例直接求平均。
- **零模型调用的自主月度变化诊断**：针对“为什么 2024 年 3 月净收入增长？”等月度变化问题，系统直接通过 `DatabaseTool` 独立查询两期总量与维度明细，核验差额残差为零，自动指出与错误前提相反的真实降幅（`-1,280.05` / `-10.60%`），扫描可比历史窗口异常，并输出可溯源的证据引用。

常用语义构建与漂移检查命令：

```bash
# 从已有 SQLite 数据库推断、校验并原子发布语义模型
python scripts/build_semantic_model.py \
  --database warehouse.sqlite \
  --output warehouse.semantic.yml \
  --owner data-platform

# 对照审核基线执行 Schema 与 86 项语义契约漂移检查
make semantic-check
```

### 内置示例数据域：Anime Streaming

仓库内置确定性合成示例域 **Anime Streaming**（**370,762 行**、**15 张物理表**、**30 条声明关系**、**7 条受治理 Join Path**、**11 个核心业务指标**、**86/86 项契约检查**），同时配备 `retail_orders` 与 `support_tickets` 两个辅助基准数据域：

```mermaid
flowchart LR
  Studio[制作公司] --> Anime[动漫]
  Genre[类型] --- Bridge[动漫-类型桥表] --- Anime
  Anime --> Episode[剧集] --> Watch[观看会话]
  User[用户] --> Watch
  User --> Rating[评分] --> Anime
  User --> Subscription[订阅]
  Watch --> Ad[广告曝光]
  User --> Order[周边订单] --> Item[订单明细]
  Product[周边商品] --> Item
  Anime --> Product
  User --> Follow[用户关注] --> User

  classDef dimension fill:#1f1f1f,stroke:#46926b,color:#f7f7f8;
  classDef fact fill:#272727,stroke:#86c3a3,color:#f7f7f8;
  class Anime,Studio,Genre,Episode,User,Product,Bridge dimension;
  class Watch,Rating,Subscription,Ad,Order,Item,Follow fact;
```

## 常用工程工作流

```bash
# 仅生成并校验执行计划与语义契约，不执行数据库查询
queryforge --plan-mode --question "Compare monthly watch hours by subscription tier"

# 实时流式输出进度帧（SSE 协议 v1）或生成静态 HTML 审计报告
queryforge --stream --question "List the top ten anime by watch hours"
queryforge --report --question "Build a report for monthly engagement by genre"

# 从 CSV/Parquet 构建受治理数据资产（任何契约失败均整批原子回滚）
python scripts/scaffold_data_asset.py --source events.csv --output events.assets.yml --owner engagement-analytics
python scripts/build_data_assets.py --config sample_data/data_assets/assets.yml --publish-database .queryforge/demo/analytics.sqlite

# 启动标准 stdio MCP Server 供 IDE 与智能体调用
python -m queryforge.interfaces.mcp.server --transport stdio
```

## 接口与交付形态

| 交付表面 | 启动入口 | 适用场景 |
| --- | --- | --- |
| **Studio** | `make web-dev` | 数据域管理、可视化接入评审、月度变化对账诊断与 Trust Trace 审计 |
| **CLI** | `queryforge --question "..."` | 本地交互探索、计划预检、流式输出与自动化脚本 |
| **REST API** | `POST /ask`、`POST /analyze` | 会话式问数、确定性多步规划诊断与报告生命周期管理 |
| **SSE 流式接口** | `POST /ask/stream` | 遵循协议 v1 的实时进度客户端（断开连接自动在执行边界协作式取消） |
| **MCP Server** | `queryforge.interfaces.mcp.server` | Claude Desktop、Cursor 等兼容 MCP 的开发工具与智能体 |
| **Gateway** | `POST /gateway/webhook` | 绑定用户/频道会话的企业消息网关适配 |

## 项目架构与目录组织

代码库采用向内单向依赖的整洁分层架构（Clean / Hexagonal Architecture）：

```text
queryforge/
├── cli.py                 # 标准命令行入口（`queryforge`）
├── interfaces/            # 传输层适配器：FastAPI REST/SSE、MCP Server、Webhook Gateway
├── application/           # 协议无关应用门面：AgentService、AnalysisPlannerService、DirectTaskExecutor
├── orchestration/         # 确定性路由、角色 Agent、阶段质量门禁、规划 DAG 与持久化恢复日志
├── workflow/              # 反思式 NL2SQL 节点、日期解析、多候选选择器、有界修复与可视化报告
├── domain/                # 领域真值核心：SQLPolicyEngine、SemanticSQLValidator、Bound AnalysisRequest、EvidenceStore
├── data_assets/           # CSV/Parquet/API 数据接入、物理采样画像、血缘记录与原子发布
├── infrastructure/        # 只读数据库适配器（SQLite/DuckDB/PostgreSQL）、LLM Provider、历史库与 LanceDB
├── evaluation/            # 冻结基准阈值与结果集/物理源契约比对器
├── core/                  # 配置加载、类型化 Schema、工作区路径解析与可观测性 Span/Token 计量
└── bundled_skills/        # 随包分发的领域分析提示词技能定义

web/                       # QueryForge Studio 前端（Next.js / React 19 / Vinext + 本地 Miniflare D1/R2）
├── app/design-system.css  # 双层色彩系统（Core -> Light/Dark）、Tailwind 字阶、间距圆角与动效曲线
├── app/studio/            # 模块化视图（Domains、Overview、Sources、Semantic、Ask、Diagnosis、Runs）与弹窗
└── tests/                 # SSE 协议帧、原子发布门禁、对账证据校验、多指标图表与 SSR 自动化测试

sample_data/               # 开箱即用的合成 SQLite 数据集、YAML 语义模型、漂移基线与 SQL 策略
evaluation/                # 多域/跨方言 NL2SQL 金标集、Tier-1..3 任务集、诊断任务与 live_tasks_v3
scripts/                   # 语义构建、配对基准实验与仓库卫生门禁脚本（详见 scripts/README.md）
docs/                      # 架构、接口、语义契约、评测指南及 docs/reviews/ 阶段审核档案
tests/                     # 1,142 项离线单元、契约、跨方言、安全策略与端到端回归测试
```

## 开发验证与质量门禁

```bash
./init.sh             # 环境自检 + 全量离线测试套件（1,142 项通过，25 项 PostgreSQL 实机跳过）
make check            # 仓库卫生检查（542+ 文件链接/密钥扫描）+ 13/13 项离线全链路验收
make semantic-check   # 示例库语义漂移与 86/86 项契约检查
make web-check        # Studio ESLint + TypeScript + 生产构建 + 37/37 项前端测试
```

离线 Tier-1 / Tier-2 基准用于验证确定性治理门禁、候选过滤与 REST/MCP 协议契约（不消耗模型额度）；评测真实大模型生成质量需配置有效密钥并在确认余额后运行 Tier-3，详见 [NL2SQL 与 Agent 评测指南](docs/nl2sql_evaluation.md)。

## 项目文档

| 主题 | 文档链接 |
| --- | --- |
| 文档总览 | [全部指南与免密钥可运行示例](docs/README.md) |
| 系统架构 | [Agent Team 与运行时架构](docs/agent_team_architecture.md) |
| 数据库适配器 | [SQLite、DuckDB 与 PostgreSQL 适配器说明](docs/database_adapters.md) |
| Studio 指南 | [可视化工作台与强制语义接入流程](docs/studio.md) |
| 语义契约 | [操作规则、比例指标、受控请求绑定与变化诊断](docs/semantic_contracts.md) |
| 语义层构建 | [自动推断、人工评审、原子发布与每周漂移监控](docs/semantic_authoring.md) |
| REST 与 SSE API | [HTTP 接口契约、状态码与报告隔离恢复](docs/api_reference.md) |
| MCP Server | [向 MCP 客户端暴露受治理数据工具](docs/mcp_server.md) |
| 数据资产接入 | [CSV、Parquet 与分页 JSON API 构建指南](docs/data_assets.md) |
| 评测方法 | [Tier-1..3 基准、配对消融实验与回放核验](docs/nl2sql_evaluation.md) |
| 规格与规模边界 | [默认模型规格、并发限流与已验证数据规模](docs/runtime_limits.md) |
| 配置参考 | [环境变量、模型配置与网络白名单](docs/configuration.md) |
| 工程脚本索引 | [构建、评测与验收脚本说明](scripts/README.md) |

## 部署边界、数据隐私与合规声明

- **项目形态**：QueryForge 是基于 [Apache-2.0 许可证](LICENSE) 发布的**开源、本地优先（Local-first）、自带密钥（BYOK）**软件项目，**不运营中心化公网 SaaS 托管服务**，不收集任何遥测或业务数据。
- **数据驻留与模型输入边界**：数据库文件、只读 SQL 执行、会话状态与交付产物全部保留在用户本机或私有内网。确定性 `/analyze` 规划与月度变化诊断**零大模型调用**；在生成式问数路径（`/ask`）下，发往用户在 `.env` 中所选 LLM Provider 的提示词包含相关表结构/语义元信息、用户提问，以及 `ReflectNode` 结果质量核验时的有界样本行（最多前 20 行返回结果）——在接入生产敏感表前，请结合所选模型服务商地域与脱敏要求进行评估。
- **传输与接口加固**：Studio 默认仅监听本地回环地址（`127.0.0.1`）并拒绝跨源浏览器请求。在受控内网部署 REST / SSE / Gateway / MCP 时，请将密钥保存在已被 Git 忽略的 `.env` 中，并启用 `QUERYFORGE_API_KEY`、`DATABASE_ALLOWLIST`、`REPORT_ROOT_ALLOWLIST` 与 `REPORT_RETENTION_DAYS`（默认 30 天）。

## Roadmap

- 为 `ReflectNode` 提供结果样本脱敏/禁用开关，并在无 `LIMIT` 策略路径下统一全局最大返回行数截断提示
- 扩充去重后的多业务域自然语言改写与跨期诊断基准集
- 面向多用户部署的一等身份认证与租户级 RBAC 策略边界
- 外部数仓目录同步（dbt / Iceberg / Unity Catalog 元数据导入）
- 跨 Provider 的流式与批处理实测 Token 及成本账本

## 社区与开源治理

- [贡献指南](CONTRIBUTING.md) · [安全策略](SECURITY.md) · [行为准则](CODE_OF_CONDUCT.md) · [试用登记](ADOPTERS.md) · [变更记录](CHANGELOG.md) · [Apache-2.0 许可证](LICENSE)
