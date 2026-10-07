# 现有专项/集体资金能力盘点

审计日期：2026-07-14

## 1. 事实结论

当前仓库不存在独立的“旧专项资金分析模块”、独立专项资金 API、专项资金页面、专项资金项目/批次表或专用历史报告格式。不能直接实现一个调用不存在模块的 `LegacySpecialFundAdapter`。

现有专项资金能力是统一系统中的一组嵌入式能力：

```text
PublicFundService.classify()
  -> 严格识别明确专项/财政/集体资金文字和政府拨款主体
  -> RiskService._run_public_fund_attention()
  -> risk_clues: PUBLIC_COLLECTIVE_FUND_ATTENTION

PublicFundService.classify()
  -> FlowService：在来源/去向追踪中附加 public_fund_tags
  -> GraphService：专项/集体资金关系优先展示和筛选
```

因此第一期适配器应命名为兼容性适配器，但内部调用现有 `PublicFundService` 和 `RiskService`，如实记录 `legacy_algorithm_version = embedded-public-fund-v1`。后续若用户另行提供外部旧系统代码或数据库，再扩展为真正的外部旧模块适配器。

## 2. 当前专项资金识别规则

### 明确资金短语

`财政拨款、财政专户、专项资金、专项补助、专项款、村集体资金、集体资金、扶贫资金、乡村振兴资金、惠农补贴、涉农补贴、征地补偿、拆迁补偿、政府采购款、救助金、低保金、社会救助、国库支付`

- 只分析收入交易。
- 明确资金短语最低金额：5,000元。

### 政府/集体付款主体

`财政局、财政所、人民政府、国库、农业农村局、乡村振兴局、村民委员会、居民委员会、街道办事处、镇人民政府、乡人民政府`

- 只要求付款主体名称命中。
- 最低金额：10,000元。

### 输出语义

当前规则输出“专项/集体资金关注事项”，并明确提示：只标记资金性质，不代表交易违法或异常，需结合拨付文件、审批手续和实际用途核对。

## 3. 当前数据、接口、页面和报告

| 项目 | 当前实现 |
|---|---|
| 输入数据 | `transactions` 中收入、交易对手、摘要、账号和证据定位 |
| 专项资金上下文表 | 无 |
| 异常事实结果表 | 复用 `risk_clues` |
| 历史结果ID | `risk_clues.id`，但重新运行会删除并生成新ID |
| API | 无专项专用API；使用 `/risks`、`/flows`、`/graph` |
| 前端入口 | 风险线索、流水资金追踪、关系图谱“只看专项/集体资金” |
| 报告 | 综合/风险报告直接列出 `risk_clues`，无专项资金专章 |
| 阈值配置 | 专项资金金额阈值写在 `PublicFundService` 常量中，不在 `RiskRunRequest` 中 |
| 旧结果存储 | 没有单独历史库；当前项目只保留最近一次重算结果 |

## 4. 旧规则到统一场景映射

| 旧规则ID | 旧规则名称 | 输入数据 | 输出结果 | 阈值 | 当前实现位置 | 新场景ID | 集成方式 |
|---|---|---|---|---|---|---|---|
| PUBLIC_COLLECTIVE_FUND_ATTENTION | 专项/集体资金关注事项 | 收入、对手、摘要 | 资金性质关注事实 | 明确短语5千；政府主体1万 | `public_fund_service.py`, `risk_service.py` | SPECIAL_FUND_NATURE_ATTENTION | 适配为 `SpecialFundAnomaly`，保留原规则ID和阈值 |
| QUICK_IN_OUT | 快进快出 | 入账及窗口内支出 | 快速转出事实 | 5万、3天、80% | `risk_service.py` | SPECIAL_FUND_FAST_OUT | 仅当专项资金上下文成立时作为组合检测器 |
| SCATTER_IN_CONCENTRATED_OUT | 分散转入后集中转出 | 多付款方和后续支出 | 汇集/转出事实 | 3笔、5万、7天、80% | `risk_service.py` | SPECIAL_FUND_GATHER_AND_OUT | 复用基础命中，不重复运行 |
| BATCH_DISBURSEMENT | 同一账户向多人批量转出 | 同日支出和对手 | 批量发放事实 | 5人、5万 | `risk_service.py` | SPECIAL_FUND_BATCH_DISBURSEMENT | 与受益人/批次上下文关联 |
| SAME_DAY_CASH_IN_OUT | 同日大额现金存取 | 现金摘要、收支 | 现金存取事实 | 5千 | `risk_service.py` | SPECIAL_FUND_CASH_WITHDRAWAL | 只在专项资金路径中增强排序 |
| RETURN_FLOW | 双向资金回流 | 双向账号、时间、金额 | 回流事实 | 1万、7天、60% | `risk_service.py` | SPECIAL_FUND_BENEFICIARY_RETURN_FLOW | 复用命中交易和资金路径 |
| FAN_IN_OUT | 多人转入后向多人转出 | 同日对手数及金额 | 扇入扇出事实 | 5人、1天、5万 | `risk_service.py` | SPECIAL_FUND_MULTI_BENEFICIARY_GATHER | 作为多受益人资金汇集候选 |
| THRESHOLD_SPLIT | 接近阈值拆分交易 | 同日近阈值支出 | 分拆事实 | 5万、3笔 | `risk_service.py` | SPECIAL_FUND_SPLIT_DISBURSEMENT | 与批次/审批限额结合后才增强 |
| RAPID_ZERO_BALANCE | 大额支出后余额接近零 | 支出和余额 | 资金快速清空事实 | 支出1万、余额100 | `risk_service.py` | SPECIAL_FUND_ACCOUNT_DRAIN | 作为资金转移辅助事实 |
| ROBUST_AMOUNT_ANOMALY | 金额偏离日常水平 | 账户历史金额 | 统计偏离事实 | Robust Z 6、最低1万 | `risk_service.py` | SPECIAL_FUND_AMOUNT_DEVIATION | 作为辅助分，不单独定性 |

说明：除 `PUBLIC_COLLECTIVE_FUND_ATTENTION` 外，其余均为现有通用规则，不是“旧专项资金专用规则”。映射后的场景必须复用现有结果，不能为了专项资金再跑一次同样算法并重复计分。

## 5. 当前专项资金调用链

```text
RiskService.run_rules(project_id)
  -> _run_public_fund_attention()
  -> 查询已通过校验的收入交易
  -> PublicFundService.classify(transaction)
  -> 按账户+付款主体+标签聚合
  -> 写入 risk_clues
  -> 前端 RisksView 展示
  -> ReportService 导出风险行
```

追踪/图谱调用链：

```text
FlowService / GraphService
  -> 读取相同标准交易
  -> PublicFundService.classify()
  -> 返回 public_fund_tags
  -> 前端高亮或筛选
```

## 6. 与目标体系的差距

现有能力只能确认“流水文字看起来属于专项/财政/集体资金”，无法判断：

- 具体资金项目、政策版本、批次、批准金额和受益资格；
- 审核、审批、拨付、合同、发票和验收事项；
- 主要对象在交易发生时是否具有相关职权；
- 受益人与主要对象的亲属、控制或利益关系；
- 发放后多层回流、改变用途、虚假受益人、超标准/重复领取；
- 正常业务解释、反向证据和缺失证据。

这些能力应由 `SpecialFundContextBuilder + ProfileEnhancementResolver` 增加上下文，而不是重写现有文本识别器。

## 7. 兼容策略

1. 保留现有规则代码、名称、阈值和页面展示。
2. 现有风险结果继续保存在 `risk_clues`；第一期新增映射表/扩展结果时只建立引用。
3. 适配器输出保存原规则ID、原结果ID、原阈值和原证据。
4. 没有专项资金上下文时返回 `NOT_APPLICABLE`，不扩大关键词扫描。
5. 关闭适配开关时完全走当前 `RiskService.run_rules()`。
6. 不虚构当前不存在的旧 API、旧页面和旧报告。
