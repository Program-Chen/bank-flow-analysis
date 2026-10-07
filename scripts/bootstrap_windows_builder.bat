@echo off
chcp 65001 >nul
setlocal

if /i not "%~1"=="--inner" (
  start "银行流水分析系统 Windows 打包" cmd.exe /d /k call "%~f0" --inner
  exit /b 0
)

title 银行流水分析系统 Windows 打包
set "SCRIPT_DIR=%~dp0"
set "PS_SCRIPT=%SCRIPT_DIR%bootstrap_windows_builder.ps1"

echo ============================================================
echo 银行流水智能分析系统 Windows 安装包生成工具
echo 本窗口不会自动关闭，错误日志会保存在 scripts 目录。
echo ============================================================
echo.

if not exist "%PS_SCRIPT%" (
  echo [错误] 找不到：%PS_SCRIPT%
  echo.
  echo 请先右键 ZIP 文件选择“全部解压”，再从解压后的完整目录运行本脚本。
  echo 不要直接在压缩包预览窗口中双击运行。
  goto :finished
)

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%PS_SCRIPT%"
set "BUILD_EXIT_CODE=%ERRORLEVEL%"
echo.
if not "%BUILD_EXIT_CODE%"=="0" (
  echo [失败] 自动准备构建环境或生成安装包失败，退出码：%BUILD_EXIT_CODE%
  echo 请查看：%SCRIPT_DIR%windows-builder-last-run.log
) else (
  echo [完成] 最终安装包位于 build\windows\output。
)

:finished
echo.
echo 可以查看上方信息。确认后手动关闭本窗口即可。
endlocal
