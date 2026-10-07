# 参与开发

请沿用当前 Vue、FastAPI、SQLite 和 DuckDB 结构，优先复用已有分析服务、账户口径和前端表格组件，不为不同页面复制同一套算法。

## 提交问题

写清楚页面、操作步骤、预期结果和实际结果。导入问题优先提供表头和少量合成行，不需要上传整份真实流水。不得在 Issue、PR 或附件中上传真实账号、身份信息、密钥和案件材料。

## 回归测试

```bash
cd apps/backend
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -m pytest -q
```

```bash
cd apps/desktop
npm test
npm run build
```

后端测试在临时数据库中运行。Golden Master 固定样本用于保护默认分析和旧专项资金检测行为，不能通过刷新快照掩盖回归。

## 发布边界

运行数据放在 `data/`，打包产物放在 `build/`，它们不进入 Git。Windows 默认空白初始化；公开版本不得使用真实项目作为安装模板。依赖和模型的许可证分别遵循其原协议。

请在提交前运行隐私检查，并说明测试结果、兼容影响和未验证环境。
