# 银行流水分析系统

一个本地运行的银行流水分析工作台，覆盖材料导入、字段标准化、人员与机构、交易对手分析、核查线索、资金追踪和报告导出。

**公开版本只包含源码与合成测试数据，不包含真实流水、案件档案、密钥、数据库或旧测试安装包。** 分析结果是待核查线索，不能代替证据审查和人工认定。

[安全与隐私](SECURITY.md) · [参与开发](CONTRIBUTING.md) · [MIT 协议](LICENSE)

![合成演示项目的人员与机构页面](docs/share-assets/subjects.jpg)

## 主要功能

| 模块 | 当前能力 |
|---|---|
| 项目与材料 | 项目管理，多格式导入，批量解析、重解析和删除，原件哈希与来源定位 |
| 标准化与复核 | 多工作表和字段映射，模板校准，借贷方向统一，余额校验，低置信度复核 |
| 去重与银行识别 | 重复文件识别，跨渠道流水去重并保留来源证据，本机账号/BIN/银行代码参考库 |
| 人员与机构 | 人员、公司和政府等机构档案，多账户资金画像，名义归属与控制关系，自然语言候选建档 |
| 统计与交易对手 | 字段统计、时间趋势、收支排行、明细下钻，联动筛选和金额比较/区间筛选 |
| 风险与增强分析 | 基础规则，主体任职与职权增强，专项资金上下文，统一线索、正常解释和人工复核 |
| 资金追踪与图谱 | 时间窗口、一至五层来源/去向追踪，关系图和连线明细，未导入账户缺口提示 |
| 调取清单 | 调取原因、办理状态、批量标记与排除，导入账户流水后自动匹配更新 |
| 报告与留痕 | Excel、Word、PDF 导出，分析配置快照、数据版本、历史记录和操作日志 |

增强分析开关默认关闭，启用后仍运行默认综合分析。识别有冲突时需要人工确认，不会仅凭名称相似自动认定主体关系。

## 技术结构

- 前端为 Vue 3、TypeScript、Element Plus、ECharts 和 Cytoscape。
- 后端为 Python、FastAPI 和 Pydantic。
- SQLite 存储项目、档案、复核、配置与审计，DuckDB 存储流水和分析结果，使用原生 SQL 迁移。
- Tauri 2 承载桌面界面，Windows 构建脚本封装本地 Python 后端。
- OCR 取决于安装的本地引擎。复杂自然语言解析可选接入本机 Ollama，规则解析不要求大模型。

## 从源码运行

建议使用 Python 3.12 和 Node.js 22.6 或更新的受支持版本。以下方式适合开发和本地验证，首次安装依赖需要联网。

```bash
cd apps/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-core.txt
python run_local.py
```

另开终端运行前端。

```bash
cd apps/desktop
npm ci
npm run dev
```

Windows 激活虚拟环境使用 `.venv\Scripts\Activate.ps1`，启动 Python 可以使用 `python`。默认前端地址为 `http://127.0.0.1:5173`，后端为 `http://127.0.0.1:8710`，健康检查为 `/api/health`。

核心依赖不包含 OCR 模型。需要扫描件识别时，按平台安装 `requirements.txt` 中的 OCR 依赖并核验引擎可用性。不要为只处理 Excel/CSV 的环境安装不需要的模型。

首次运行会初始化空白 `data/`。也可通过 `BANK_FLOW_ROOT_DIR` 指定独立运行根目录。数据库、原始文件、报告、日志和备份均为本地敏感资料，不进入 Git。

## 合成演示

下面的脚本只读取仓库内的合成 CSV，通过现有导入和分析服务生成独立演示项目，不复制已有用户数据库。

```bash
apps/backend/.venv/bin/python scripts/create_demo_project.py --output /tmp/bank-flow-demo
BANK_FLOW_ROOT_DIR=/tmp/bank-flow-demo apps/backend/.venv/bin/python apps/backend/run_local.py
```

Windows 可以将 `--output` 改为自己的空目录，并设置同名环境变量。目录已有数据库时脚本会拒绝覆盖。所有演示人物、机构、账号及金额都为编造数据。

![字段统计与金额分布](docs/share-assets/statistics.jpg)

## Windows 桌面打包

源代码中提供 Windows 10/11 x64 构建入口。构建电脑需要 Python、Node.js、Rust 和 C++ 工具；**安装包的使用电脑不需要开发环境**。

- 在 Windows 构建电脑运行 `scripts/bootstrap_windows_builder.bat`，查看提示后准备构建工具。
- 工具齐全时运行 `scripts/build_windows_installer.bat`。
- 生成的安装包在 `build/windows/output/`，公开版默认为空白初始化。

详细步骤见 [Windows 打包说明](docs/windows-test-package.md)。当前 macOS 发布准备未验证最终 Windows EXE 安装、离线启动和 OCR；没有提供已通过目标设备验收的二进制发行版。构建脚本支持的系统范围不等同于已完成的实机测试范围。

## 测试

```bash
cd apps/backend
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -m pytest -q
```

```bash
cd apps/desktop
npm test
npm run build
```

测试使用临时数据库。默认分析和旧专项资金检测保留固定 Golden Master 样本，新增功能不能静默改变原计算口径。公开前测试结果见 [发布检查](docs/public-release-checklist.md)。

## 使用边界

- 导入支持取决于格式和字段，不能保证自动识别所有银行版本；解析失败时先核对少量样本并校准模板。
- 资金路径只覆盖已经导入的账户，混合资金的候选路径不代表已证明的唯一流向。
- 姓名、卡号前缀、职权和风险分都不能单独证明身份、开户支行或违法犯罪事实。
- 本机数据库尚未提供完整的静态加密和多用户鉴权，默认本地服务不能直接公开部署。
- 构建、依赖与模型准备可能联网，运行时是否离线取决于实际配置与打包资源；远程模型会传输输入内容。
- 软件按 MIT 协议提供，不附带适用性保证。第三方库、OCR 模型和运行时分别遵循各自协议。

## 文档

- [系统结构](docs/architecture.md)
- [接口说明](docs/api.md)
- [数据库说明](docs/database.md)
- [主体增强架构审计](docs/enhanced_scan/current_architecture_audit.md)
- [专项资金能力盘点](docs/enhanced_scan/legacy_special_fund_inventory.md)
- [代码审计与回归记录](docs/code_audit_20261007.md)
- [界面重构与功能回归](docs/ui_refresh_20261007.md)

反馈问题请使用合成样本或可靠脱敏材料，禁止在公开 Issue、PR、截图和附件中上传真实银行流水或凭据。
