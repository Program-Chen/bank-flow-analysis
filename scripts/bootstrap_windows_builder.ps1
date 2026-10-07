$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$LogPath = Join-Path $PSScriptRoot "windows-builder-last-run.log"
$TranscriptStarted = $false

try {
    Start-Transcript -Path $LogPath -Force | Out-Null
    $TranscriptStarted = $true
} catch {
    Write-Host "无法创建构建日志：$($_.Exception.Message)" -ForegroundColor Yellow
}

trap {
    Write-Host "" 
    Write-Host "Windows 打包失败：$($_.Exception.Message)" -ForegroundColor Red
    Write-Host "错误日志：$LogPath" -ForegroundColor Yellow
    if ($TranscriptStarted) { Stop-Transcript | Out-Null }
    exit 1
}

function Refresh-Path {
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$machine;$user;$env:USERPROFILE\.cargo\bin"
}

function Install-WingetPackage([string]$Id, [string[]]$ExtraArguments = @()) {
    Write-Host "正在安装构建工具：$Id" -ForegroundColor Cyan
    & winget install --id $Id --exact --silent --accept-package-agreements --accept-source-agreements @ExtraArguments
    if ($LASTEXITCODE -ne 0) {
        throw "无法安装 $Id（退出码 $LASTEXITCODE）"
    }
}

if (-not [Environment]::Is64BitOperatingSystem) {
    throw "只能在 64 位 Windows 10/11 上生成安装包。"
}
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    throw "当前电脑缺少 winget。请先从 Microsoft Store 安装或更新“应用安装程序”。"
}

$pythonReady = $false
if (Get-Command python -ErrorAction SilentlyContinue) {
    $detectedPython = & python -c "import platform,sys; print(f'{sys.version_info.major}.{sys.version_info.minor}|{platform.architecture()[0]}')" 2>$null
    $pythonReady = $LASTEXITCODE -eq 0 -and $detectedPython.StartsWith("3.12|64bit")
}
if (-not $pythonReady) {
    Install-WingetPackage "Python.Python.3.12"
}
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    Install-WingetPackage "OpenJS.NodeJS.LTS"
}
if (-not (Get-Command rustup -ErrorAction SilentlyContinue)) {
    Install-WingetPackage "Rustlang.Rustup"
}

$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$hasCppTools = $false
if (Test-Path $vswhere) {
    $cppInstallation = & $vswhere -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    $hasCppTools = $LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($cppInstallation)
}
if (-not $hasCppTools) {
    Install-WingetPackage "Microsoft.VisualStudio.2022.BuildTools" @(
        "--override",
        "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
    )
}

Refresh-Path
$python312 = @(
    "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
    "$env:ProgramFiles\Python312\python.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($python312) {
    $env:Path = "$(Split-Path $python312);$(Split-Path $python312)\Scripts;$env:Path"
}

& rustup default stable
if ($LASTEXITCODE -ne 0) { throw "Rust stable 初始化失败" }

Write-Host "构建工具准备完成，开始生成最终 Windows 安装包。" -ForegroundColor Green
& (Join-Path $PSScriptRoot "build_windows_installer.ps1")
if ($TranscriptStarted) { Stop-Transcript | Out-Null }
