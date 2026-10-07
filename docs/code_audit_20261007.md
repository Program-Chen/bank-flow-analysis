# 代码精简、逻辑修复与性能审计

日期：2026-10-07。基于现有系统增量修改，没有建立平行系统。

## 范围与基线

- 全仓自动读取、遍历245个开发源文件、SQL迁移和脚本，合计38,443行；Python AST识别1,097个函数，包含测试函数。逐文件路径、行数和哈希见[遍历清单](code_inventory_20261007.md)。第三方依赖、生成产物、运行数据不是本轮代码修改对象。
- 人工重点检查数据库生命周期、导入/重解析、跨渠道去重、主体/账户口径、统计下钻、图谱、风险/专项资金/主体增强合并、搜索、导出、任务状态、前端筛选与缓存、桌面启动及构建脚本。自动遍历不等于所有平台和所有业务情形均已手工验收。
- 修改前，隔离副本初始化测试库后，原有264项后端测试全部通过；用原有默认分析和旧专项资金Golden Master锁定算法基线。
- 所有新增回归测试使用临时数据库或合成响应；没有遍历或重算真实案件的全部流水，没有修改真实SQLite/DuckDB或原始银行材料。
- 当前目录不是Git仓库。修改前源码备份：`data/backups/source-before-code-audit-20261007.tar.gz`，561KB，排除依赖、运行数据和生成产物。

## 已修复问题

| 问题 | 修复 | 保留的行为 |
|---|---|---|
| SQLite的with语句只提交/回滚，不关闭连接，重复调用可能积累句柄 | 统一连接上下文在退出时关闭 | 原提交/回滚语义不变 |
| 重解析先删除旧流水，插入失败可能损失旧结果 | 重解析、去重、删除使用共用DuckDB事务上下文 | 失败回滚，原始材料与重复证据保留 |
| 风险写入各自维护重复事务样板 | 复用同一DuckDB事务上下文 | 原风险分、规则阈值、结果内容不变 |
| 每发现一笔重复流水就扫描全部风险引用 | 累积编号映射，每项目只更新一次 | 历史非法JSON不强行改写；证据定位仍保留 |
| 字段补充使用永久项目缓存，后续新增流水被跳过 | 仅查询尚未补充的流水；强制重算入口保留 | 新流水可持续补充，账户归属改变仍可强制刷新 |
| 每个扩展字段重复扫描原始列 | 预建别名索引，原始列单次遍历 | 优先采用第一个非空匹配值 |
| 分类条件优先级错误，空资金性质可能变成字符串None | 明确条件分支，定向补充已写成None的分类 | 不改金额或历史风险结论，无需读取全部原始材料 |
| 统计聚合排除内部/渠道记录，下钻却再次纳入 | 聚合与下钻复用同一where生成器，前端传递当前排除选项 | 旧下钻客户端不传新参数仍维持原默认行为 |
| 多账户同日同一行号的分页顺序不稳定 | 增加原文件ID、交易ID作为稳定排序尾键 | 原时间/行号主顺序不变 |
| 大金额汇总转float损失分位精度 | 用Decimal汇总 | 金额仍按原两位小数字符串输出 |
| 人员图每笔流水重复读取人员资料 | 图构建前读取一次 | 图节点、边、算法和评分不变 |
| 每条已解释线索重复读取评分配置 | 一次投影至多读取一次配置 | 原分值和解释惩罚不变 |
| 搜索合并项目字典覆盖人员/公司ID | 只附加项目名称与编号 | 实体ID保留；删除项目不再返回残留流水 |
| 统计库失败被吞掉并显示0 | 删除静默兜底，错误正常上报 | 避免把加载失败当成无资金往来 |
| 已取消任务被晚到的完成/失败回调覆盖 | 状态更新仅作用于running任务 | 已完成、失败、取消状态保留 |
| 缓存失效后旧请求写回新缓存或移除新请求 | 共用有界RequestCache，按Promise身份判断提交与清理 | 失败不缓存，无法确认版本时直接读取 |
| 建档、合并、复核等写操作未统一失效缓存 | 在已有API封装补齐项目缓存失效 | 其他项目缓存不受影响 |
| 筛选空金额按0匹配，单边区间/0边界不正确 | 共用筛选函数明确区分空白、0和单边区间 | 保留旧min/max筛选格式、范围与勾选值取交集 |
| 每次表格渲染提前生成所有列的候选清单 | 通用表头与流水/统计/对手/待调取页点击时才计算清单 | 候选项仍按其他列已生效条件联动 |
| 异步旧响应覆盖新统计，旧流水请求影响新加载状态 | 统计与流水页校验当前请求编号；分页捕获项目和查询条件 | 必要的竞态保护保留，不视作冗余防御 |
| PDF正文把银行材料中的尖括号当作标记 | 动态段落统一XML转义，再处理换行 | 原文字内容不被删除 |
| Excel把等号开头的材料内容当作公式 | 报告和统计导出将公式型单元格保留为文本 | 原材料字面值保留 |
| 项目编号含路径字符或长中文导致导出失败/路径越界 | 共用安全导出文件名生成，限制UTF-8长度 | 不改项目编号及银行原始字段 |
| Windows打开报告通过cmd解释文件名 | 使用os.startfile | 保留默认关联程序打开方式 |
| 打包先遍历整个依赖目录再过滤 | os.walk进入目录前排除依赖/缓存/构建产物 | 打包文件选择规则不变，合成目录测试验证 |

## 精简原则

删除了固定StandardTransaction字段上的getattr兜底、已经过Pydantic验证字段的第二遍白名单循环、重复缓存实现、重复事务样板、未使用的导入和私有重复范围逻辑。旧测试使用的_scope_identity保留为调用统一口径的兼容入口。

以下保护明确保留：金额/日期/账号校验、SQL参数化、原始证据只读与哈希、ZIP安全限额和路径校验、事务回滚、案件隔离、敏感日志脱敏、必要的缺失依赖错误、旧结果JSON容错、文件逐项失败记录、异步竞态防护。没有为了减少行数删除这些业务边界。

不删除旧页面或旧入口。当前/flows、/review、/entities为原有兼容跳转，原页面文件仍留存；没有把未挂载的旧页面误认为新的独立分析实现。

## 功能检查矩阵

| 功能域 | 现有实现/共享边界 | 本轮验证 |
|---|---|---|
| 项目/案件 | project_service、项目API | 现有回归；统计失败不能伪装为0 |
| 导入/OCR/模板/字段映射 | import_service、parsers、field_mapping_service | 现有解析/映射/压缩包测试；重解析失败回滚；不全扫真实材料 |
| 主体与账户 | account_identity_service、analysis_scope_service、analysis_service | 人员、机构、账户、卡号别名和时期相关现有回归 |
| 统计与明细 | statistics_service、现有统计API与页面 | 同口径排除、Decimal、分页稳定键；合成UI下钻/筛选 |
| 交易对手 | analysis_service及已有口径服务 | 现有回归、共用筛选与缓存测试 |
| 默认风险 | risk_service | 默认Golden Master、写入失败保留旧风险、人工状态回归 |
| 专项资金/主体增强 | 原适配器、增强调度、统一结果服务 | 旧专项Golden Master、现有增强/评分/合并/反向证据测试 |
| 资金追踪/待调取 | flow_service及原待调取服务 | 现有多层追踪、账户别名、调取同步回归；未改追踪算法 |
| 图谱 | graph_service | 现有图查询回归；20笔样本只读取人员资料一次 |
| 搜索/自然语言/实体合并 | 现有搜索、实体、自然语言服务 | 现有回归；实体ID与删除项目过滤测试 |
| 任务与日志 | task_service、log_service、刷新服务 | 取消状态不可覆盖；已有日志脱敏/刷新测试 |
| 报告 | report_service、statistics_service、原报告API | 原报告/快照测试；PDF转义、Excel字面值、安全文件名测试 |
| 表格与请求 | tableFilters、RequestCache、通用组件、原API封装 | 11项前端单元测试；6项合成UI流程；页面无JS异常 |
| 桌面与打包 | 原Tauri、Windows构建与种子脚本 | 源码审阅；打包遍历单测；未在Windows实机运行 |

## 回归与性能结果

- 后端最终：286 passed，28.23秒。原264项加22项新增回归，不更新Golden Master掩盖差异。
- 前端：11项单元测试通过；TypeScript检查和生产构建通过，最近构建4.83秒。保留第三方PURE注释和大分包警告，没有隐藏警告或声称警告为功能失败。
- 浏览器采用3笔合成流水、拦截API响应，验证流水数值范围、候选名单排除0/负值、统计数值清单、清除筛选、快速切换条件忽略旧响应、虚拟表格下钻。1440px桌面和768px窄窗口检查；无pageerror。这不等同于真实OCR导入或全页面逐项点击验收。
- 四个现有Shell启动/打包脚本通过bash语法检查。合成UI截图：[流水联动筛选](audit_assets_20261007/bank-flow-filter-desktop.png)、[统计抽屉](audit_assets_20261007/bank-flow-statistics-desktop.png)、[窄窗口](audit_assets_20261007/bank-flow-statistics-narrow.png)。临时浏览器与预览服务已关闭，不遗留测试服务。
- 默认分析快照SHA-256：bd0d7852061d96fc0650e30358491878a35c5bf45861870d2a9fdb278522467d；旧专项快照：181b4d4642f1b820b667cf10fc511f1ff2c8cf63d460243bac1314e4bd968378。修改前后完全一致。

本机Node微基准，50,000行、12次计算的中位数：

| 场景 | 修改前 | 修改后 | 结果数量 |
|---|---:|---:|---:|
| 20个列条件，1个生效 | 79.260ms | 2.621ms | 都为45,000 |
| 4个条件都生效 | 114.28ms | 106.79ms | 都为3,300 |
| 无生效筛选 | 0.927ms | 低于0.001ms，直接复用原数组 | 都为50,000 |

这些是筛选函数计算耗时，不包含网络、数据库或DOM，不可推断所有页面提速30倍。其他结构优化的可验证结果：3笔跨来源重复只改写风险引用一次；20笔人员图样本只查人员一次；20条已解释线索只查一次评分配置。

## 实际修改文件

- `apps/desktop/tests/requestCache.test.ts`
- `apps/desktop/tests/tableFilters.test.ts`
- `apps/desktop/src/utils/requestCache.ts`
- `apps/desktop/src/utils/tableFilters.ts`
- `apps/desktop/src/components/EnhancedColumnHeader.vue`
- `apps/desktop/src/components/EnhancedTable.ts`
- `apps/desktop/src/components/EnhancedTableColumn.ts`
- `apps/desktop/src/components/TableColumnFilter.vue`
- `apps/desktop/src/api/projects.ts`
- `apps/desktop/src/views/statistics/StatisticsView.vue`
- `apps/desktop/src/views/requests/FlowRequestsView.vue`
- `apps/desktop/src/views/transactions/TransactionsView.vue`
- `apps/desktop/src/views/counterparties/CounterpartiesView.vue`
- `apps/backend/app/parsers/ocr_table_parser.py`
- `apps/backend/app/utils/export.py`
- `apps/backend/app/db/duckdb.py`
- `apps/backend/app/db/sqlite.py`
- `apps/backend/app/api/analysis.py`
- `apps/backend/app/api/reports.py`
- `apps/backend/app/services/analysis_orchestrator.py`
- `apps/backend/app/services/extended_field_service.py`
- `apps/backend/app/services/graph_service.py`
- `apps/backend/app/services/project_service.py`
- `apps/backend/app/services/report_service.py`
- `apps/backend/app/services/risk_service.py`
- `apps/backend/app/services/search_service.py`
- `apps/backend/app/services/statistics_service.py`
- `apps/backend/app/services/task_service.py`
- `apps/backend/app/services/transaction_service.py`
- `apps/backend/app/services/unified_result_service.py`
- `apps/backend/tests/conftest.py`
- `apps/backend/tests/test_code_audit_regressions.py`
- `apps/backend/tests/test_unified_result_service.py`
- `scripts/create_windows_build_bundle.py`
- `apps/desktop/package.json`：增加前端测试入口，无新增依赖。
- `apps/desktop/tsconfig.json`：明确vite/client类型入口，避免环境中重复@types目录导致隐式类型污染。
- `README.md`：补充审计、验证与数据安全说明。
- `docs/code_inventory_20261007.md`：逐文件清单。
- `docs/code_audit_20261007.md`：本报告。

## 运行与恢复

后端测试（自动隔离数据库）：

```bash
cd apps/backend
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -m pytest -q
```

前端测试和构建：

```bash
cd apps/desktop
npm test
npm run build
```

前端测试使用Node内置TypeScript去类型能力，开发验证需要Node22.6或更新版本；这不改变正式桌面软件无需开发环境的运行要求。

本次无数据库结构变更，无新增数据迁移，不需要修改已有表或重新计算历史结果。API仅增量增加可选统计下钻参数；旧客户端默认行为保留。

恢复时先停止服务并保留当前源码，将备份解压到单独临时目录，仅对照本报告恢复本次修改的源文件与配置；新文件可按清单移除。不要整体覆盖data目录、真实案件或用户后续改动。恢复旧源码后重新构建前端即可，不需要数据库降级。本次没有执行恢复或删除操作。

## 验证边界

没有执行Windows编译/安装/实机验证，没有重新生成旧Windows安装包；本次开发代码不会自动更新已经交付的安装包。未逐一人工点开所有页面按钮，未对全部真实银行材料执行OCR或重分析。残留20处广义异常处理主要是导入逐项失败、后台任务/增强阶段失败记录和启动修复日志等必要边界，不以机械删除catch为清理目标。
