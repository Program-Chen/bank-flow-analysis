# 阶段4：主体身份与职权增强垂直切片实施记录

## 1. 实施范围

本阶段完成第一个可运行垂直切片：政府部门领导干部/工作人员 + 工程、财政或专项资金相关职权 + 结构化专项资金项目 + 多层资金路径进入本人或关系人账户。

增强模式始终先运行原默认分析。主体身份只影响扫描范围、追踪深度、线索排序和证据清单，不直接形成违法犯罪结论。

## 2. 新增能力

### 2.1 版本化主体画像

主体画像复用 `project_people`、`project_accounts`、`project_companies` 和 `entity_relations`，新增独立扩展表保存：

- 主体类型、单位、职务和任职时间；
- 公务职责状态及可信度；
- 职权有效期；
- 管理资源有效期；
- 关系人、控制账户和控制公司引用；
- 信息性质、来源和核实状态；
- 履职事项、合同、验收、原始材料和正常解释。

每次确认生成新的 `profile_version`，旧版本只停用不覆盖。分析任务保存画像版本，可按原版本复现。

### 2.2 结构化专项资金上下文

新增专项资金项目、类型、来源、用途、限制用途、拨付批次、金额、受益对象、审核人、审批人和原始材料。完整度达到0.7且已核实的上下文标记为 `APPLICABLE`；仅有流水文字时继续标记为 `INSUFFICIENT_DATA`。

### 2.3 政府工程资金增强场景

场景ID：

```text
GOVERNMENT_PROJECT_FUND_TO_RELATED_ACCOUNT
```

形成增强线索必须同时满足：

1. 主要对象为政府部门领导干部或工作人员；
2. 任职时间与项目调查期间重合；
3. 调查期间存在工程、财政或专项资金相关有效职权；
4. 已有专项/集体资金异常事实；
5. 多层资金追踪路径实际进入本人或关系人账户。

只有身份、只有职权、同账户命中其他规则，均不会单独生成该增强线索。

### 2.4 解释与复核

每条线索保存：

- 原默认风险分和增强后优先级；
- 增强原因；
- 原专项资金规则和旧结果ID；
- 有效职权；
- 关联履职事项；
- 资金路径和交易ID；
- 关系人及核实状态；
- 支持证据；
- 正常解释和反向证据；
- 缺失证据；
- 各评分维度和配置快照；
- 人工复核状态与结论。

输出使用“待核对”“线索”等表述，不输出确定性罪名结论。

## 3. 新增接口

```text
GET  /api/projects/{project_id}/analysis/subject-profiles/{person_id}
PUT  /api/projects/{project_id}/analysis/subject-profiles/{person_id}

GET  /api/projects/{project_id}/analysis/special-fund-contexts
POST /api/projects/{project_id}/analysis/special-fund-contexts

GET   /api/projects/{project_id}/analysis/enhanced-clues
PATCH /api/projects/{project_id}/analysis/enhanced-clues/{clue_id}
```

原风险运行接口继续通过可选 `analysis_mode` 启动增强模式，旧客户端不传时保持 `DEFAULT_ANALYSIS`。

## 4. 新增数据表

SQLite：

- `subject_enhanced_profiles`
- `subject_authority_periods`
- `subject_resource_control_periods`
- `case_duty_events`
- `special_fund_context_extensions`

DuckDB：

- `unified_clue_results`

迁移文件：

- `029_subject_enhanced_context_sqlite.sql`
- `029_enhanced_clue_results_duckdb.sql`

## 5. 评分边界

增强分不覆盖原风险分。当前优先级为：

```text
原风险基础分
+ 职权相关增量
+ 关系相关增量
+ 履职事项时间相关增量
- 已核实正常解释扣分
```

增量上限默认30分，权重从 `enhanced_score_weights` 读取。线索强度、主体适用置信度、资金性质置信度和证据完整度分开保存。

## 6. 降噪措施

1. 任职时间不重合时，在默认规则运行前拒绝启动增强扫描。
2. 没有调查期间有效职权时不运行场景。
3. 路径没有进入本人或关系人账户时不生成增强线索。
4. `include_related_persons=false` 时不扩展关系人账户。
5. 相同配置快照和相同线索指纹只保存一条结果。
6. 正常合同、借款、履约、验收等解释降低优先级但不删除原始事实。
7. 未导入账户、关系未核实、专项资金资料不完整均进入缺失证据清单。

## 7. 审计事件

新增并实际写入：

- `SUBJECT_PROFILE_CONFIRMED`
- `SUBJECT_AUTHORITY_CHANGED`
- `SPECIAL_FUND_CONTEXT_LINKED`
- `ENHANCED_SCAN_STARTED`
- `ENHANCED_SCAN_COMPLETED`
- `CLUE_MERGED`
- `CLUE_REVIEWED`

日志只保存主体ID、标签和数量，不写完整银行卡号、身份证号或手机号。

## 8. 测试

新增5项垂直切片测试，覆盖：

- 迁移幂等；
- 画像版本保留；
- 任职时间有效性；
- 财政专项资金经承包商流向配偶账户；
- 职权、履职事项、合同、验收和正常解释；
- 同快照去重；
- 人工复核；
- 不扩展关系人时不产生噪音线索。

后端完整回归：`129 passed`。默认分析 Golden Master 继续通过。

## 9. 真实数据库迁移

迁移前备份：

```text
data/backups/enhanced_scan_phase4_20260714/app.sqlite
data/backups/enhanced_scan_phase4_20260714/analysis.duckdb
```

迁移前后：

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

迁移后主体画像、结构化专项资金上下文和增强线索均为0条，没有对真实项目自动套用身份或重算结果。

## 10. 回滚

关闭 `enable_subject_profile_enhanced_scan` 即可恢复旧操作流程；关闭专项资金适配器及自动激活开关可同时停止上下文转换。新增表不修改旧表，代码回滚后旧版本会忽略这些扩展数据。需要整体恢复时停止服务并使用本阶段备份。

## 11. 下一阶段

阶段5进入统一前端与报告：在现有风险页面增加分析模式、主要对象画像确认、专项资金项目预览、增强结果分类、证据抽屉和复核操作，并在综合报告中增加可选增强章节。旧风险页面和旧报告格式继续保留。
