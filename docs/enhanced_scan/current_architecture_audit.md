# 主体增强扫描：当前架构审计

审计日期：2026-07-14

## 1. 审计结论

当前仓库是一个可运行的本地桌面银行流水分析系统，不需要也不应另建平行系统。系统采用 Vue/Tauri + FastAPI + SQLite/DuckDB 双库架构，已具备流水导入、标准化、复核、主体档案、账户画像、交易对手、规则风险、资金追踪、关系图谱、报告和操作日志等基础能力。

本次新增能力应围绕现有 `RiskService`、`AnalysisRefreshService`、`AnalysisService`、`FlowService`、`GraphService`、`EntityService` 和 `ReportService` 增量扩展。当前不存在独立的分析作业模型、配置快照、按时间生效的任职/职权模型和统一线索来源模型，这是第一垂直切片需要补齐的主要缺口。

仓库根目录没有 `.git`，无法执行“创建功能分支”。实施前应继续使用数据库备份、Golden Master、文件级修改清单和可逆迁移保护现状；正式进入核心流程改造前建议先初始化版本管理。

## 2. 技术栈

| 层级 | 当前实现 |
|---|---|
| 桌面壳 | Tauri 2，配置位于 `apps/desktop/src-tauri` |
| 前端 | Vue 3、TypeScript、Vite 6、Element Plus、Pinia、Vue Router |
| 图表/图谱 | ECharts、Cytoscape.js |
| 后端 | Python 3.11+、FastAPI、Pydantic |
| 轻量数据库 | SQLite，直接使用 `sqlite3` 参数化 SQL，无 ORM |
| 分析数据库 | DuckDB，直接使用 `duckdb` 参数化 SQL，无 ORM |
| 数据库迁移 | 自研 SQL 文件迁移器：SQLite 记录 `schema_migrations`；DuckDB 每次执行幂等 SQL |
| 文件分析 | openpyxl、Polars/Pandas、pdfplumber/Camelot、PaddleOCR/OpenCV（按依赖可用性启用） |
| 图分析 | NetworkX；大图介数中心性使用固定种子抽样 |
| 报告 | openpyxl、python-docx、ReportLab |
| 测试 | pytest；前端通过 `vue-tsc && vite build` 做类型与构建校验 |

## 3. 运行入口和默认分析调用链

### 3.1 后端入口

`apps/backend/run_local.py` -> `app.main:create_app()` -> `init_databases()` -> 注册 `/api` 路由。

### 3.2 默认分析主流程

当前系统没有独立的 `analysis_jobs` 调度表。默认分析以项目为单位，通过以下两条路径启动：

```text
新流水导入/复核/字段修正/文件删除
  -> AnalysisRefreshService.mark_changed()
  -> FastAPI BackgroundTasks
  -> AnalysisRefreshService.refresh()
  -> RiskService.run_rules()
  -> 14组规则检测
  -> 批量写入 risk_clues
  -> AlgorithmService.build_profiles()
  -> 写入 account_algorithm_profiles
  -> 更新 project_analysis_state
  -> 写入 operation_logs
```

```text
风险线索页面“运行规则”
  -> POST /api/projects/{project_id}/risks/run
  -> RiskService.run_rules(params)
  -> 同上
```

重要现状：`RiskService.run_rules()` 会先删除该项目全部 `risk_clues` 再重算。因此当前结果是“项目最新状态”，不是可复现的历史分析作业快照。主体增强实施时不能继续用该行为保存多模式历史结果。

### 3.3 当前规则调用顺序

1. `QUICK_IN_OUT`
2. `SCATTER_IN_CONCENTRATED_OUT`
3. `HIGH_FREQUENCY_INTEGER`
4. `PERIODIC_FIXED_AMOUNT`
5. `SUDDEN_ACTIVE_AFTER_DORMANT`
6. `THRESHOLD_SPLIT`
7. `RAPID_ZERO_BALANCE`
8. `BATCH_DISBURSEMENT`
9. `SAME_DAY_CASH_IN_OUT`
10. `TEST_THEN_LARGE`
11. `ROBUST_AMOUNT_ANOMALY`
12. `FAN_IN_OUT`
13. `RETURN_FLOW`
14. `PUBLIC_COLLECTIVE_FUND_ATTENTION`

默认阈值集中在 `apps/backend/app/services/risk_service.py:DEFAULT_RISK_PARAMS`。当前 API 通过 `RiskRunRequest` 保持相同默认值。

## 4. 资金追踪调用链

```text
GET /api/projects/{project_id}/flows/trace-outflow/{transaction_id}
GET /api/projects/{project_id}/flows/trace-inflow/{transaction_id}
GET /api/projects/{project_id}/flows/trace-multi/{transaction_id}
  -> FlowService
  -> TransactionService.get_transaction()
  -> 复用 DuckDB 标准化交易集
  -> 以时间先后估算资金来源/去向
  -> 通过账户别名库判断下一级账户是否已导入
  -> 最多追踪5层，记录盲区、循环和待调取账户
```

当前界面已避免使用“归因”等术语，展示为“按转出时间先后估算”“可能来源/去向”。增强模式应复用该服务，只通过上下文调整默认深度和关系扩展范围。

## 5. 数据模型审计

### 5.1 SQLite 主数据和业务状态

- `projects`：项目。
- `project_people`：人员主档，已有工作单位、职务、公职人员、案件角色、资金角色等可空扩展字段，但没有任职时间段和版本。
- `project_companies`：企业、政府、集体、事业单位等统一组织主档。
- `project_accounts`：账户主档，支持人员/单位所有人和核实状态。
- `entity_relations`：主体关系，已有信息属性、置信度、核实状态和来源文本，但没有有效时间。
- `account_ownership_evidence`：账户归属证据。
- `account_number_aliases`：同一账户的多个账号/卡号映射。
- `source_files`、`review_tasks`：原始文件和复核任务。
- `background_tasks`：批量解析、OCR、报告任务；不是分析作业快照。
- `project_analysis_state`：项目数据版本和最新分析状态。
- `analysis_saved_filters`、`analysis_snapshots`：用户保存的筛选和展示快照。
- `operation_logs`：操作日志。
- `app_settings`：全局配置。

### 5.2 DuckDB 交易和结果

- `transactions`：标准流水、原始字段、来源/去向分类、数据质量、证据定位。
- `transaction_validation_results`：校验结果。
- `risk_clues`：当前风险线索，尚无分析模式、场景版本、来源引擎和反向证据字段。
- `account_algorithm_profiles`：账户规则/行为/图/时序融合评分。
- `account_statistics`、`counterparty_statistics`：预留统计表；当前项目中未持续物化使用。
- `graph_nodes`、`graph_edges`：图结果表；主要页面仍可即时聚合。
- `entity_resolution_candidates`：实体匹配候选。

## 6. 现有模型与目标聚合对象映射

| 目标字段/概念 | 当前来源 | 复用结论 |
|---|---|---|
| case_id | `projects.id` / 各表 `project_id` | 直接复用，API继续使用 `project_id`，内部可提供 `case_id` 别名 |
| person_id/main_subject_id | `project_people.id` | 直接复用 |
| subject_type | `project_people.case_role/role_tag/is_public_official` | 信息不足；需可空扩展或独立画像扩展表 |
| case_roles | `project_people.case_role/role_tag` | 先复用，后续支持多值和时间段 |
| organization_id/type | `project_companies`、`project_people.work_unit` | 组织主档可复用；人员到组织目前多为文本或 `entity_relations` |
| position_name | `project_people.job_title` | 可复用当前值，历史任职需独立时间段 |
| authority_tags | 无结构化字段 | 需要独立、按时间生效的扩展结构 |
| resource_control_tags | 无结构化字段 | 需要独立、按时间生效的扩展结构 |
| related_person_ids | `entity_relations` | 可复用，需增加时间过滤适配 |
| controlled_account_ids | `project_accounts`、`account_ownership_evidence` | 直接复用并区分名义归属、实际控制、待核实 |
| controlled_company_ids | `entity_relations`、`project_companies.actual_controller` | 复用并增加结构化控制关系 |
| information_source_ids | `source_files`、来源文本 | 当前多为文本；需要非破坏性来源映射 |
| profile_version | 无 | 需要配置/画像快照 |

## 7. 能力映射表

| 现有能力 | 当前代码位置 | 当前接口 | 当前数据表 | 目标复用方式 | 是否需要修改 |
|---|---|---|---|---|---|
| 流水导入 | `import_service.py` | `/projects/{id}/files*` | `source_files`, `transactions` | 直接复用标准化交易集 | 小改：分析上下文接收数据版本 |
| 流水标准化 | `field_mapping_service.py`, `cleaning_service.py` | 导入内部调用 | `transactions` | 直接复用 | 否 |
| 实体解析 | `entity_service.py` | `/projects/{id}/entities*` | 人员、组织、账户、关系表 | 作为画像解析来源 | 小改 |
| 人员/组织画像 | `analysis_service.py` | `/analysis/people*`, `/analysis/organizations*` | 主数据 + `transactions` | 作为主体上下文基础 | 小改 |
| 账户画像 | `analysis_service.py`, `algorithm_service.py` | `/analysis/accounts*`, `/risks/profiles` | `account_algorithm_profiles` | AnalysisContext共享 | 小改：避免重复计算 |
| 交易对手 | `analysis_service.py` | `/analysis/counterparties*` | 即时聚合 | 作为关系扩展索引 | 否/适配 |
| 默认规则 | `risk_service.py` | `POST /risks/run` | `risk_clues` | 原样保留并由调度器先执行 | 需要包装，不改算法 |
| 专项/集体资金识别 | `public_fund_service.py` | 随风险/图/追踪返回 | `risk_clues`, 交易字段 | 作为现有专项资金检测器 | 需要适配输出 |
| 资金追踪 | `flow_service.py` | `/flows/trace-*` | `transactions`, 账户别名 | 增强模式提高默认深度 | 小改 |
| 关系图谱 | `graph_service.py` | `/graph*` | 即时聚合/图表 | 共享同一交易图 | 小改：上下文缓存 |
| 风险评分 | `algorithm_service.py` | `/risks/profiles` | `account_algorithm_profiles` | 保留旧分，新增优先级扩展 | 需要扩展，不覆盖 |
| 自动刷新 | `analysis_refresh_service.py` | `/analysis/state` | `project_analysis_state` | 作为统一调度入口基础 | 需要扩展 |
| 后台任务 | `task_service.py` | `/tasks*` | `background_tasks` | 显示增强分析进度 | 需要扩展任务类型 |
| 报告导出 | `report_service.py` | `/reports/*` | `operation_logs`, 导出文件 | 保留旧格式，新增章节 | 小改 |
| 操作日志 | `log_service.py` | 服务内部调用 | `operation_logs` | 增加新事件并脱敏 | 需要扩展 |
| 系统开关 | `settings_service.py` | `/settings` | `app_settings` | 增加安全默认关闭/兼容开关 | 需要扩展 |
| 前端框架 | `apps/desktop/src` | Vue Router 页面 | 无 | 复用主布局、抽屉、表格组件 | 小改 |

## 8. 前端入口和结果页

- 当前分析启动入口：`RisksView.vue` 的“运行规则”；导入完成后也会自动刷新分析。
- 当前结果入口：风险线索 `/risks`、主体研判 `/accounts`、关系图谱 `/graph`、流水证据抽屉、报告 `/reports`。
- 当前没有独立“分析任务创建向导”，主体增强模式最小改动应先嵌入风险线索页的启动区域，而不是新增平行首页。
- 当前没有专项资金独立页面或路由；专项资金在风险线索、资金追踪和图谱中作为标签/规则展示。

## 9. 权限和审计

`users` 表包含角色字段，但 FastAPI 路由没有鉴权依赖，前端也没有登录/角色守卫。当前实际权限模型是“本机可信用户”，不能声称已经实现角色权限控制。新增增强功能应先复用现有本地访问边界和操作日志；如果要按用户/角色灰度，必须先补齐认证上下文。

`operation_logs` 已覆盖导入、复核、规则、报告、设置、账户归属等操作，但日志写入函数不会自动脱敏。新增审计事件必须只记录主体ID、标签代码和配置版本，不写完整身份证号、手机号或银行卡号。

## 10. 测试与基线

- 审计前后端基线：`111 passed in 1.73s`。
- 审计时前端：`vue-tsc && vite build` 通过。
- 已新增脱敏默认分析 Golden Master：`tests/test_default_analysis_golden_master.py` 与 `tests/fixtures/golden_master/default_analysis_v1.json`。
- 新基线固定 19 笔流水、7 条统一展示风险、6 类命中规则、3 个账户画像、一条二级资金去向及稳定报告摘要，SHA-256 为 `e01b5d56aa51e92b3294672556d3acde62a5a47a63b3d86c1765c966a5638368`。
- 加入 Golden Master 后后端全量测试：`112 passed in 2.17s`。
- 当前测试仍主要是服务级单元测试；尚无 API 全链路测试和分析任务版本复现测试。
- 现有活动项目只读基线：387,233 笔流水，其中 327,309 笔自动通过、107 笔人工通过、59,817 笔待复核；959 条原始风险结果，396 个账户算法画像。
- 生产项目只用于只读规模与性能参照；Golden Master 必须使用脱敏合成数据，避免把真实账号固化到代码仓库。

## 11. 当前高风险约束

1. `run_rules()` 删除旧结果，无法同时保留默认模式和增强模式结果。
2. 风险结果没有算法版本、配置快照和分析作业ID。
3. 任职、职权、资源控制和关系缺少有效时间。
4. 专项资金只有交易文本级识别，没有项目、批次、资格、合同、审批、验收上下文。
5. 线索合并只按规则+账户+对手，不能跨引擎合并资金路径。
6. 没有结构化反向证据和缺失证据。
7. 数据库迁移没有通用 down migration；需依赖备份回滚。
8. 旧架构文档声称“统一鉴权”，与实际代码不符，后续文档应以本审计为准。
