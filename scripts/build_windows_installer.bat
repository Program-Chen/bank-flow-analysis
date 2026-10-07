@echo off
chcp 65001 >nul
setlocal

if /i not "%~1"=="--inner" (
  start "银行流水分析系统 Windows 打包" cmd.exe /d /k call "%~f0" --inner
  exit /b 0
)

title 银行流水分析系统 Windows 打包
set "SCRIPT_DIR=%~dp0"
set "PS_SCRIPT=%SCRIPT_DIR%build_windows_installer.ps1"

if not exist "%PS_SCRIPT%" (
  echo [错误] 找不到：%PS_SCRIPT%
  echo 请先完整解压构建包，不要在 ZIP 预览窗口中运行。
  goto :finished
)

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%PS_SCRIPT%"
set "BUILD_EXIT_CODE=%ERRORLEVEL%"
echo.
if not "%BUILD_EXIT_CODE%"=="0" (
  echo [失败] 构建失败，退出码：%BUILD_EXIT_CODE%
) else (
  echo [完成] 安装包位于 build\windows\output。
)

:finished
echo.
echo 本窗口不会自动关闭，确认结果后手动关闭即可。
endlocal
