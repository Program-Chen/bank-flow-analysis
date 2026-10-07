# 阶段6国企人员与村干部增强包实施记录

## 1. 实现方式

本阶段没有复制资金追踪、专项资金识别、评分或证据解释算法，而是在现有`ProfileEnhancementService`前增加主体场景注册表。注册表根据主体类型、事项性质、有效职权和管理资源选择对应场景，之后复用同一套专项资金事实、最多五层资金路径、关系人/控制主体匹配、评分和证据链。

## 2. 新增场景

### 国企人员

场景ID：`SOE_FUNDS_TO_RELATED_ACCOUNT`

适用主体：国有企业管理人员、国有企业工作人员。

重点职权：采购、供应商选择、招投标、合同签订、项目付款、投资决策、国有资产处置和财务监督。

重点资源：国有资金、国有资产、单位资金、项目资金、采购预算、供应商和合同资源。

当公共管理职责尚未核实时，系统仍可作为候选场景运行，但降低主体适用把握，并明确提示需要补充职责依据。

### 村干部和基层组织管理人员

适用主体：村支书、村主任、基层组织管理人员。

系统明确区分三种事项性质：

1. `ASSIST_GOV_ADMINISTRATION`：协助政府管理补偿、补助、救助等事项。
2. `MANAGE_VILLAGE_COLLECTIVE_AFFAIRS`：管理村集体资金、资产、工程或合同。
3. `MIXED_OR_UNKNOWN`：两类事项都有或当前材料无法区分。

对应场景ID：

- `VILLAGE_GOVERNMENT_ASSIST_FUND_TO_RELATED_ACCOUNT`
- `VILLAGE_COLLECTIVE_FUND_TO_RELATED_ACCOUNT`
- `VILLAGE_PUBLIC_COLLECTIVE_FUND_TO_RELATED_ACCOUNT`

混合或待区分场景不会强行选择法律适用路径，会在缺失证据中提示办案人员进一步区分事项性质。

## 3. 控制范围补强

增强扫描范围现包括：

- 主要对象本人账户；
- 已核实关系人账户；
- 人工明确选择的控制账户；
- 主要对象明确控制的公司账户。

公司账户保留公司主体名称和核实状态，不再被当成人员账户或遗漏。

## 4. 运行门禁

1. 主体类型必须有已注册场景。
2. 任职时间必须与项目调查期间重合。
3. 至少存在一项调查期间有效且与该主体场景匹配的职权。
4. 专项/集体资金事实必须来自现有适配器并保留旧规则ID。
5. 资金路径必须实际进入本人、关系人或明确控制主体账户。
6. 职权不匹配时，预览即显示资料缺口，不启动深度扫描。

## 5. 解释和评分

每条线索继续分别展示：资金异常程度、职权相关程度、事项时间相关程度、关系强度、路径层级、主体适用把握、资金性质把握、证据完整度、数据质量和反向证据扣减。

不同主体包只改变场景选择、解释文字、相关职权/资源和主体适用把握，不覆盖默认风险分，也不直接输出违法犯罪结论。

## 6. 主要文件

- `apps/backend/app/services/profile_scenario_registry.py`
- `apps/backend/app/services/profile_enhancement_service.py`
- `apps/backend/app/services/analysis_preview_service.py`
- `apps/backend/app/services/explanation_service.py`
- `apps/backend/app/services/subject_profile_service.py`
- `apps/desktop/src/components/SubjectEnhancedProfileDialog.vue`
- `apps/backend/tests/test_subject_profile_enhanced_slice.py`

## 7. 验证范围

定向测试覆盖：

- 国企采购/供应商场景；
- 村干部补偿审核场景；
- 村集体工程场景；
- 混合事项待区分提示；
- 控制公司账户进入扫描范围；
- 职权类型不匹配时阻断；
- 国企公共职责待核实时降低适用把握；
- 原政府领导干部垂直切片继续兼容。

所有测试均使用临时脱敏数据，不读取或自动重跑真实项目。
