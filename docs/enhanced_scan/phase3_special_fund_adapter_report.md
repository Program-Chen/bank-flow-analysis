# 阶段3：专项/集体资金适配器实施记录

## 1. 阶段目标

本阶段在不改写默认风险规则、不重复扫描流水、不覆盖历史风险结果的前提下，将现有 `PUBLIC_COLLECTIVE_FUND_ATTENTION` 规则结果转换为统一的专项资金异常事实 `SpecialFundAnomaly`。

仓库中不存在独立的旧专项资金应用、专用 API 或专用历史结果表。本阶段所称“旧专项资金能力”是当前风险引擎内嵌的专项/集体资金识别能力，适配器直接消费其已保存结果，不虚构不存在的旧模块。

## 2. 实际调用链

```text
AnalysisOrchestrator
  -> RiskService.run_rules()                         # 原默认分析，保持原行为
  -> 检查功能开关、适用范围和专项资金上下文
  -> LegacySpecialFundAdapter.build_legacy_input()  # 读取既有 risk_clues
  -> run_legacy_analysis()                          # 保留旧结果、规则和阈值
  -> convert_result()                               # 转成 SpecialFundAnomaly
  -> 保存 special_fund_anomalies                    # 独立扩展表
```

适配器不会再次调用 `RiskService.run_rules()`，也不会复制 `PUBLIC_COLLECTIVE_FUND_ATTENTION` 的检测代码。

## 3. 规则映射

| 旧规则ID | 旧算法版本 | 新检测器 | 新场景 | 输出事实 |
|---|---|---|---|---|
| `PUBLIC_COLLECTIVE_FUND_ATTENTION` | `embedded-public-fund-v1` | `LEGACY_PUBLIC_FUND_CONTEXT_DETECTOR` | `SPECIAL_FUND_CONTEXT_ATTENTION` | `SPECIAL_FUND_CONTEXT_IDENTIFIED` |

同一账户命中的 `QUICK_IN_OUT`、`RETURN_FLOW`、`BATCH_DISBURSEMENT` 等默认规则只作为待核对关联提示。适配器明确说明“尚未确认属于同一条资金链”，避免把账户级重叠误写成确定资金回流。

## 4. 输出边界

统一输出保留：

- 原 `risk_clues.id`；
- 原规则ID、名称、参数和算法版本；
- 涉及账户、交易对手和交易ID；
- 原计算明细、金额、笔数和置信度；
- 同账户其他默认规则ID；
- 配置快照ID和结果来源。

当前输出标题为“专项/集体资金信息待核对”，只描述资金性质识别事实。默认 `context_status` 为 `INSUFFICIENT_DATA`，不会在缺少政策、资格、审批、合同或资金路径证据时输出违法犯罪结论。

## 5. 启用条件

适配器必须同时满足：

1. `enable_special_fund_context = true`；
2. 当前项目存在专项/集体资金上下文；
3. `enable_legacy_special_fund_adapter = true`；
4. `enable_special_fund_auto_activation = true`，或者 `scenario_scope = SPECIAL_FUND_ONLY`。

新增开关默认关闭。因此旧客户端不传参数时，仍只运行原默认分析。

## 6. 数据库变更

新增：

- SQLite：`legacy_special_fund_rule_mapping`；
- DuckDB：`special_fund_anomalies`；
- 迁移：`028_legacy_special_fund_mapping_sqlite.sql`；
- 迁移：`028_special_fund_adapter_duckdb.sql`。

迁移只新增表、索引和一条版本化规则映射，没有修改旧表或历史结果。相同配置快照重新运行时，适配器只替换该快照自己的转换结果，不产生重复记录。

## 7. 新增查询接口

```text
GET /api/projects/{project_id}/analysis/special-fund-anomalies
```

可选参数：`analysis_config_snapshot_id`。旧风险列表接口和响应结构不变。

## 8. 真实数据库迁移核对

迁移前备份：

```text
data/backups/enhanced_scan_phase3_20260714/app.sqlite
data/backups/enhanced_scan_phase3_20260714/analysis.duckdb
```

迁移前后核对结果：

| 项目 | 迁移前 | 迁移后 |
|---|---:|---:|
| 流水笔数 | 393,888 | 393,888 |
| 收入合计 | 1,483,486,661.26 | 1,483,486,661.26 |
| 支出合计 | 1,517,749,767.31 | 1,517,749,767.31 |
| 原风险线索 | 1,355 | 1,355 |
| 项目 | 11 | 11 |
| 人员 | 44 | 44 |
| 单位机构 | 3 | 3 |
| 项目账户 | 615 | 615 |
| 原始文件 | 283 | 283 |

迁移后 `special_fund_anomalies` 为0条，说明迁移没有擅自重算真实项目。

## 9. 测试结果

- 阶段3专项测试：5项通过；
- 后端完整回归：124项通过；
- 默认分析 Golden Master 继续通过；
- 默认关闭、显式默认模式和未启用自动激活时均不运行适配器；
- 相同快照重复执行不会重复保存；
- 旧结果ID、交易ID、金额和算法版本保持一致。

## 10. 修改文件

新增：

- `app/models/special_fund.py`
- `app/services/legacy_special_fund_adapter.py`
- `migrations/028_legacy_special_fund_mapping_sqlite.sql`
- `migrations/028_special_fund_adapter_duckdb.sql`
- `tests/test_legacy_special_fund_adapter.py`

修改：

- `app/services/analysis_orchestrator.py`
- `app/api/analysis.py`
- `README.md`
- `docs/enhanced_scan/integration_implementation_plan.md`

## 11. 回滚

优先关闭 `enable_legacy_special_fund_adapter` 和 `enable_special_fund_auto_activation`，默认流程立即恢复为升级前行为。代码回滚后旧版本会忽略新增表；如迁移本身需要整体回退，应停止服务并恢复本阶段备份，不直接删除审计结果。

## 12. 下一阶段

阶段4实现第一个主体增强垂直切片：政府部门领导干部、有效任职时间、工程审批/工程款审核职权、关系人和控制账户扩展、专项资金上下文关联、支持证据、正常解释和缺失证据。增强结果仍与原风险分开保存，不覆盖默认分析。
