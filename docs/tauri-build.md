# Tauri 打包说明

## 开发运行

```bash
cd apps/desktop
npm install
npm run tauri:dev
```

## macOS 打包

```bash
cd apps/desktop
npm run tauri:build
```

## Windows 打包

最终 Windows x64 安装程序必须在 Windows x64 构建机上生成。项目根目录提供 `scripts\build_windows_installer.bat`，会依次封装 Python 后端、构建前端、生成 NSIS 安装器并进行完整性检查。干净构建机可使用 `scripts\bootstrap_windows_builder.bat` 自动准备构建工具。

正式版本会将 Python 本地服务和 WebView2 离线安装器一并封装，目标电脑无需任何开发环境。本地服务默认只监听 `127.0.0.1:8710`。

## 离线 OCR 打包

正式桌面包使用 PyInstaller 目录模式封装的 Python 3.12 运行时，不复用目标电脑 Python。目录模式避免每次启动重复解压。运行时包含：

- `PaddleOCR` 与 `PaddlePaddle`；
- 中文识别模型文件；
- OpenCV 图像预处理库；
- FastAPI 本地服务与 DuckDB/SQLite 驱动。

模型和运行库均作为应用资源随安装包分发，默认不访问互联网。首次启动只解压本地资源，不下载模型。开发机若使用 Python 3.14，PaddlePaddle 暂无兼容轮子；macOS 开发环境会自动回退到系统 Vision OCR，正式包仍使用 Python 3.12 的 PaddleOCR。

发布前应在目标系统执行一次扫描 PDF、JPG、PNG 的离线识别验收，并确认原始文件、OCR 中间结果和导出报告均保存在应用本地数据目录。
