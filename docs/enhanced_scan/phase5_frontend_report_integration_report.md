# 阶段5统一前端与报告实施记录

## 1. 完成范围

本阶段在现有风险线索页、系统设置页和报告导出页中增量接入主体增强能力，没有新增平行分析应用，也没有改变默认综合分析入口。

1. 风险线索页增加“默认综合分析”和“主体身份与职权增强分析”两种分析方式。
2. 增强模式支持选择主要对象、确认主体画像、设置追踪层数和时间范围，并在运行前预览可用场景及数据缺口。
3. 新增主体画像确认窗口，复用现有人员、账户、单位机构和关系数据，保存版本化任职、职权、资源、关系人、控制账户、控制公司和履职事项。
4. 风险线索页增加增强线索列表与详情抽屉，展示原始风险分、增强后优先级、增强原因、支持证据、反向证据、正常解释、缺失证据和原始流水。
5. 增强线索支持确认、解释和排除，复用现有审计日志。
6. 系统设置增加五项增强功能开关。全部关闭后，前端和后端恢复升级前默认行为。
7. 报告导出增加可选的“主体增强综合报告”，标准报告类型和历史报告不变。
8. Excel新增“主体增强重点线索”工作表；Word、PDF按需增加增强章节。

## 2. 兼容边界

- `analysis_mode`缺省仍为`DEFAULT_ANALYSIS`。
- 旧风险规则按钮、旧风险列表、旧详情抽屉和旧报告格式继续保留。
- 增强前端由`enable_enhanced_result_ui`控制，默认关闭。
- 主体增强扫描、专项资金适配、自动激活和线索合并分别受独立开关控制。
- 增强结果独立存储，不修改`risk_clues`，不覆盖历史评分和人工结论。
- 报告只有在明确选择“主体增强综合报告”时才增加增强章节。

## 3. 主要文件

- `apps/desktop/src/components/SubjectEnhancedProfileDialog.vue`
- `apps/desktop/src/views/risks/RisksView.vue`
- `apps/desktop/src/views/settings/SettingsView.vue`
- `apps/desktop/src/views/reports/ReportsView.vue`
- `apps/desktop/src/api/projects.ts`
- `apps/desktop/src/types/project.ts`
- `apps/backend/app/services/report_service.py`
- `apps/backend/app/api/reports.py`
- `apps/backend/tests/test_subject_profile_enhanced_slice.py`

## 4. 验证结果

```text
后端完整回归：130 passed
主体增强、调度器和专项资金定向回归：18 passed
前端类型检查与生产构建：通过
```

报告兼容测试确认：标准Excel不含增强工作表，增强报告包含增强线索、主要对象、支持证据和反向证据；旧报告内容不因增强功能存在而自动变化。

## 5. 回滚方式

1. 关闭`enable_enhanced_result_ui`隐藏前端增强入口。
2. 关闭其余增强开关，分析调度恢复默认流程。
3. 不删除增强画像、配置快照和增强结果，保留审计与复现能力。
4. 旧风险接口、旧报告接口和历史报告无需迁移即可继续使用。

## 6. 后续阶段

阶段6在同一增强调度器内增加国有企业人员和村干部/基层组织管理人员场景包。场景必须满足主体类型、任职时间、对应职权和数据上下文后才运行，并继续输出正常解释和缺失证据。
