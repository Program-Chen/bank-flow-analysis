# 界面重构与回归记录

日期为 2026-10-07。本轮基于现有 Vue 前端增量修改，没有重建系统，也没有修改后端分析算法。

## 版本保护

- 升级前源码保留在 `baseline/public-pre-ui`，提交为 `4c60721`。
- 本轮修改位于独立分支 `codex/ui-language-refresh`。
- 发布历史使用 GitHub 隐私邮箱和清理后的源码，不上传原个人邮箱提交链。
- 基线只保留代码和合成资料，不恢复已按用户要求永久删除的真实运行数据。

## 实际修改

导航与页面标题统一从 `apps/desktop/src/utils/navigation.ts` 读取，旧路由不改名。

| 区域 | 当前名称 |
|---|---|
| 项目与材料 | 项目管理、材料导入、流水明细 |
| 分析与核查 | 统计分析、人员与机构、交易对手、核查线索、资金关系图、调取清单 |
| 报告与工具 | 分析报告、全文检索、系统设置 |

- 主导航支持收起和窄窗口覆盖展开。展开时主内容不可操作，Escape 关闭并恢复焦点。
- 统一页面间距、字体、数值排版、表头、焦点与按钮样式，页面主体使用非浮动的布局。
- 人员选择栏在桌面固定为 240px，资金总览留给右侧主体；窄窗口改为上下排列。
- 修复动态指标组件的作用域样式问题，标签、金额和收支颜色分别显示。
- 修复共享列组件按内部英文属性名估算自定义表头宽度的问题，保留显式列宽并为控件留出最小空间。
- 流水明细移除重复的本地筛选头，复用已有 `TableColumnFilter`、`buildTableFilterOptions` 和 `filterTableRows`。
- 两类表头共用数值比较选项。中文状态名称复用同一映射，筛选仍使用原始枚举值。
- 流水底部区分已加载数量、筛选后数量和当前显示数量。
- 人员、机构和账户详情请求按最新选择更新，旧请求不得覆盖新选择；切换项目也使旧详情失效。
- 报告、检索、交易对手等页面移除窄窗口溢出的固定布局。宽表仍在表格内横向滚动。
- 将无条件“本地离线”文案改为“本机数据”，避免与用户可配置的远程模型混淆。

## 兼容性

没有修改 API 路径、数据库结构、规则阈值、金额计算、报告模型和历史数据。没有新增依赖。

`/transactions`、`/accounts`、`/risks` 等路径继续使用。`/people` 和兼容入口 `/entities` 仍归入人员与机构工作区。默认分析和增强模式的配置行为保持原样。

界面状态翻译不会把未知状态显示成“已通过”。原始英文枚举保留在 API 和筛选条件中。

本轮无需数据库迁移。公共说明已去掉当前代码中没有独立导出入口的调取清单导出承诺，避免文章夸大功能。

## 回归结果

| 项目 | 改动前 | 改动后 |
|---|---|---|
| 后端完整测试 | 293 通过，32.03s | 293 通过，26.71s |
| 前端单元测试 | 11 通过 | 16 通过，95.68ms |
| 类型检查与生产构建 | 通过，5.01s | 通过，4.24s |
| 默认分析 Golden Master | 固定快照 | 未改变 |
| 旧专项资金 Golden Master | 固定快照 | 未改变 |
| JS/CSS 总大小 | 3,024,556 字节 | 3,035,833 字节 |
| JS/CSS gzip 合计 | 903,852 字节 | 905,758 字节 |

增加五项前端测试，覆盖导航唯一性、旧入口映射、真实状态翻译、旧请求晚返回和项目切换失效处理。

构建产物原始体积增加约 0.37%，gzip 增加约 0.21%。未增加组件库或图表引擎。构建仍有已有的大依赖块及注释提示，未以提高告警阈值掩盖。

测试与构建耗时会受到缓存和本机负载影响，这些数字不代表真实案件处理速度提升。

### 合成大表测量

使用 50,000 行编造记录，执行收入大于零与姓名组合筛选，再生成受其他列约束的姓名候选项。每版运行十二轮，去掉前两轮后取中位数。

- 基线为 7.96ms，本轮为 7.80ms。
- 两版都命中 500 行，结果 ID 哈希一致。
- 哈希为 `e3f6c5a8a343bfcefe080c976312f6977fee7af1aeca77720a756d8bfc1e9bea`。

该检查只验证共享筛选函数在合成数据上的结果和耗时，没有对真实流水全量分析，也不能替代大案件实测。

### 浏览器操作

全部使用独立运行目录中的 12 笔合成交易，没有重新导入真实资料。

1. 收入大于零后，交易对手候选只保留该范围的两项；继续选姓名后只剩一笔，清除后恢复四笔。
2. 收入排序得到 `0、0、12000、60000`。
3. 流水详情显示原始 CSV 行号，资金来源和去向正常加载，展开后可查看二级和三级来源。
4. 统计分类下钻到流水，再进入证据和资金追踪正常；缺口账户成功加入调取清单。
5. 人员、单位机构和单账户视图正常。连续快速切换人员三轮，最终显示与最后选择一致。
6. 资金关系图实际渲染非空，点击重点关系显示金额、笔数、方向和期间。
7. 从报告页面生成 Excel，导出历史出现新记录；实际文件可解析，包含八个工作表和对应合成交易。
8. 在 390×844 窄窗口检查十三个页面，没有整页横向溢出；导航展开、Escape 关闭和焦点恢复通过。
9. 正式构建预览加载 `/assets/main-DlwBwbXA.js`，人员选择与资金总览正常，不依赖开发服务器。

Excel 浏览器下载事件未被内置浏览器捕获；已验证服务器生成文件和页面历史，不将此写成目标电脑下载、安装或离线运行验收。

## 文件清单

新增文件如下。

- `apps/desktop/src/utils/navigation.ts`
- `apps/desktop/src/utils/labels.ts`
- `apps/desktop/src/components/MetricValue.vue`
- `apps/desktop/tests/navigation.test.ts`
- 本文和七张合成演示 JPG，替换原六张 PNG

修改文件如下。

- `apps/desktop/package.json`
- `apps/desktop/src/layouts/MainLayout.vue`
- `apps/desktop/src/assets/styles.css`
- `apps/desktop/src/utils/tableFilters.ts`
- `apps/desktop/src/utils/requestCache.ts`
- `apps/desktop/tests/requestCache.test.ts`
- `apps/desktop/src/components/EnhancedColumnHeader.vue`
- `apps/desktop/src/components/EnhancedTableColumn.ts`
- `apps/desktop/src/components/TableColumnFilter.vue`
- `apps/desktop/src/components/GlobalTaskCenter.vue`
- `apps/desktop/src/components/TransactionEvidenceDrawer.vue`
- 十三个现有页面，分别位于 `views/projects`、`imports`、`transactions`、`statistics`、`accounts`、`counterparties`、`risks`、`graph`、`requests`、`entities`、`reports`、`search`、`settings`
- `README.md`、`docs/public-release-checklist.md`

## 回滚与发布

本机保留重构前后版本，可在本机建立修复分支核对差异。新公开仓库不包含旧历史，不能通过新仓库回滚到重构前版本。不要删除运行数据或使用硬重置覆盖未提交工作。两版没有数据库迁移差异。

重新发布目标为 [bank-flow-analysis](https://github.com/alphonsescofield-dotcom/bank-flow-analysis)。业务代码采用本轮已完成回归的版本；新发布内容只保留源码、使用文档与合成截图，不包含项目分享文章。

新公开仓库只包含 `main` 和全新的根提交，不上传旧分支、标签或提交历史。发布作者和提交者使用 GitHub 隐私邮箱。上传权限只用于本次发布，完成后应撤销临时权限，不使用持久写入的自动工作流。

Windows 10/11 x64 安装、离线 OCR 和真实大案件性能仍未实机验收。
