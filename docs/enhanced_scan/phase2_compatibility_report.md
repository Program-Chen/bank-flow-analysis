# 阶段2：统一分析上下文与兼容入口实施记录

## 1. 实施范围

本阶段只建立分析模式、场景范围、功能开关、配置快照、预览接口和兼容调度器。未修改现有规则算法、阈值、风险评分、排序、资金追踪算法或报告格式。

## 2. 已实现能力

- `analysis_mode`：`DEFAULT_ANALYSIS`、`SUBJECT_PROFILE_ENHANCED`。
- `scenario_scope`：`ALL_APPLICABLE`、`SPECIAL_FUND_ONLY`。
- 旧客户端不传新增字段时默认执行 `DEFAULT_ANALYSIS`。
- 风险规则参数和分析模式参数分开传递，模式字段不会混入旧规则阈值。
- 每次通过统一调度器运行分析时保存不可变配置快照。
- 自动刷新改由统一调度器调用，但仍执行原 `RiskService.run_rules()`。
- 新增分析预览，复用当前人员、账户、公司、关系和交易数据。
- 当前专项资金预览只说明交易文本识别结果；缺少项目、批次、资格、审批和验收资料时明确返回 `INSUFFICIENT_DATA`。
- 历史风险响应增加安全默认来源字段，不修改历史风险表和历史记录。
- 增强检测器尚未完成时，增强模式会明确拒绝执行，不会静默降级或生成伪增强结果。

## 3. API变化

### 兼容扩展

`POST /api/projects/{project_id}/risks/run`

新增可选字段：

- `analysis_mode`，默认 `DEFAULT_ANALYSIS`；
- `main_subject_id`，默认 `null`；
- `scenario_scope`，默认 `ALL_APPLICABLE`；
- `enable_special_fund_context`，默认 `true`；
- `enhancement_options`，默认 `null`。

默认响应新增：

- `analysis_mode = DEFAULT_ANALYSIS`；
- `enhancement_applied = false`；
- `main_subject_id = null`；
- `enhanced_scenarios = []`；
- `profile_version = null`；
- `analysis_config_snapshot_id`。

### 新接口

- `POST /api/projects/{project_id}/analysis/preview`
- `GET /api/projects/{project_id}/analysis/config-snapshots`

## 4. 数据库迁移

新增幂等迁移：`027_analysis_config_snapshots_sqlite.sql`。

只新增 `analysis_config_snapshots` 表和两个索引，不修改旧表、旧字段和旧结果。

真实数据库执行前备份：

`data/backups/enhanced_scan_phase2_20260714/`

迁移前后核对：

| 指标 | 迁移前 | 迁移后 |
|---|---:|---:|
| 流水笔数 | 393,888 | 393,888 |
| 收入合计 | 1,483,486,661.26 | 1,483,486,661.26 |
| 支出合计 | 1,517,749,767.31 | 1,517,749,767.31 |
| 项目 | 11 | 11 |
| 人员 | 44 | 44 |
| 单位机构 | 3 | 3 |
| 账户 | 615 | 615 |
| 原始文件 | 283 | 283 |
| 操作日志 | 930 | 930 |

## 5. 功能开关

以下开关默认关闭：

- `enable_subject_profile_enhanced_scan`
- `enable_legacy_special_fund_adapter`
- `enable_unified_clue_merge`
- `enable_special_fund_auto_activation`
- `enable_enhanced_result_ui`

兼容API开关 `enable_legacy_special_fund_compatibility_api` 默认开启。

## 6. 实际修改文件

- `apps/backend/app/api/analysis.py`
- `apps/backend/app/api/risks.py`
- `apps/backend/app/api/settings.py`
- `apps/backend/app/services/analysis_refresh_service.py`
- `apps/backend/app/services/risk_service.py`
- `apps/backend/app/services/settings_service.py`
- `README.md`
- `docs/enhanced_scan/integration_implementation_plan.md`

## 7. 新增文件

- `apps/backend/migrations/027_analysis_config_snapshots_sqlite.sql`
- `apps/backend/app/models/analysis.py`
- `apps/backend/app/schemas/analysis.py`
- `apps/backend/app/services/analysis_config_service.py`
- `apps/backend/app/services/analysis_preview_service.py`
- `apps/backend/app/services/analysis_orchestrator.py`
- `apps/backend/tests/test_analysis_orchestrator.py`
- `docs/enhanced_scan/phase2_compatibility_report.md`

## 8. 测试结果

- 默认分析 Golden Master：通过，稳定快照未更新。
- 新增迁移、调度、预览、兼容响应、功能开关测试：通过。
- 后端全量测试：`119 passed in 2.57s`。

测试客户端未新增 `httpx2` 依赖；路由兼容测试直接调用现有路由函数和 Pydantic 请求模型，保持当前依赖清单不变。

## 9. 兼容影响

- 旧API请求不需要增加字段。
- 默认规则启用状态、阈值、执行顺序和评分未变。
- 旧风险表未迁移、未重算、未覆盖。
- 响应只增加带安全默认值的新字段。
- 配置快照和新增操作日志属于新增旁路数据。

## 10. 回滚

1. 关闭全部新增功能开关。
2. 将风险接口和自动刷新恢复为直接调用 `risk_service.run_rules()`。
3. 保留 `analysis_config_snapshots` 表，不删除审计快照。
4. 如需数据库级回滚，停止后端后恢复 `data/backups/enhanced_scan_phase2_20260714/app.sqlite`。
5. DuckDB本阶段没有结构变更；备份仅用于金额和数量核对。

## 11. 下一阶段边界

阶段3实现 `LegacySpecialFundAdapter`。第一版只适配当前实际存在的 `public_fund_service` 与 `PUBLIC_COLLECTIVE_FUND_ATTENTION`，并复用 `RETURN_FLOW`、`QUICK_IN_OUT`、`SCATTER_IN_CONCENTRATED_OUT` 等通用异常事实；不得虚构不存在的旧专项资金数据表或历史API。

