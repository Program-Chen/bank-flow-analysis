# Windows 10/11 x64 构建和验收

公开版本默认初始化空白数据库，不包含用户项目、原始流水、账号档案或 API 凭据。合成演示数据需要用户主动生成和导入。

## 目标与当前验证范围

构建目标为 NSIS 格式的 `.exe` 安装程序，面向 Windows 10 22H2 x64 和 Windows 11 x64。安装包封装 Tauri 主程序、Python 后端及分析运行库，并配置 WebView2 离线安装资源，目标电脑不需要 Python、Node.js、Rust 或其他开发工具。

本次公开准备在 macOS 完成，不能据此确认 Windows 安装、启动或离线 OCR 已验收。OCR 依赖和模型应在构建时准备齐全，并在断网设备上实际测试。缺少模型或未验证的安装包不得标为已支持完全离线 OCR。

## 在 Windows 上构建

已有 Python 3.12 x64、Node.js 22.6 或更新版本、Rust 和 Visual Studio 2022 C++ Build Tools 的构建电脑，可运行 `scripts\build_windows_installer.bat`。

没有构建环境时，运行 `scripts\bootstrap_windows_builder.bat`，按提示安装工具并生成安装包。构建环境只在构建电脑使用，不是目标电脑的安装要求。请先完整解压源码，不要在压缩包预览窗口内双击脚本。

脚本保留失败窗口，并将构建诊断写入 `scripts\windows-builder-last-run.log`。日志可能包含本机路径，公开提交问题前应人工检查和脱敏。

安装产物位于 `build\windows\output\`，包括安装程序、SHA-256 校验文件、包清单和安装验收说明。构建脚本会进行后端测试、前端检查、封装服务自检、HTTP 健康检查和 Windows PE 文件检查；这些检查不能代替实际设备验收。

## 数据和发布边界

首次启动时，空白数据库初始化到 `%LOCALAPPDATA%\cn.local.bank-flow-analysis\data`。已有数据库不会被安装模板覆盖。卸载前需要保留个人分析结果时，应自行备份这个目录。

`prepare_windows_seed.py` 默认只创建空白模板。指定私人项目必须显式使用 `--include-user-data`，该产物仅供私下测试。公开构建脚本拒绝私人模板，禁止把包含流水或原始材料的安装包、备份和构建目录上传到公共仓库。

## 设备验收

1. 在未安装开发工具的 Windows 11 x64 电脑上安装，并另测 Windows 10 22H2 x64。
2. 断网安装和启动，确认 WebView2 不需在线下载。
3. 确认首次启动为空白项目列表，不出现任何历史用户资料。
4. 主动导入合成样本，检查流水、统计、风险线索、图谱及原始定位。
5. 断网测试文字 PDF、扫描件和报告导出，记录 OCR 引擎及模型版本。
6. 关闭应用，确认封装后端退出；再次启动确认数据未被覆盖。
7. 使用 `certutil -hashfile 安装包.exe SHA256` 与随包哈希比对。

未配置代码签名时，Windows 可能提示未知发布者。不要关闭系统安全保护来跳过检查；正式分发应签名并完成以上设备验收。
