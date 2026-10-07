param(
    [switch]$SkipSeed,
    [switch]$SkipTests,
    [switch]$SkipOcrModels
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Backend = Join-Path $Root "apps\backend"
$Desktop = Join-Path $Root "apps\desktop"
$Seed = Join-Path $Root "build\windows\package-resources\seed_data"
$OcrModels = Join-Path $Root "build\windows\package-resources\ocr-models"
$Output = Join-Path $Root "build\windows\output"
$SidecarDir = Join-Path $Desktop "src-tauri\resources\windows\backend"
$TargetTriple = "x86_64-pc-windows-msvc"

function Require-Command([string]$Name, [string]$Hint) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "缺少 $Name。$Hint"
    }
}

function Invoke-Native([string]$FilePath, [string[]]$Arguments) {
    Write-Host "  > $FilePath $($Arguments -join ' ')" -ForegroundColor DarkGray
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "命令执行失败（退出码 $LASTEXITCODE）：$FilePath"
    }
}

function Test-PeFile([string]$Path) {
    if (-not (Test-Path $Path)) { return $false }
    $bytes = Get-Content -Path $Path -Encoding Byte -TotalCount 2
    return $bytes.Length -eq 2 -and $bytes[0] -eq 0x4D -and $bytes[1] -eq 0x5A
}

function Test-PackagedBackend([string]$BackendExe) {
    $TestRoot = Join-Path $Root "build\windows\backend-self-test"
    if (Test-Path $TestRoot) { Remove-Item $TestRoot -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $TestRoot | Out-Null
    $previousRoot = $env:BANK_FLOW_ROOT_DIR
    try {
        $env:BANK_FLOW_ROOT_DIR = $TestRoot
        Invoke-Native $BackendExe @("--self-test")

        $env:BANK_FLOW_PORT = "18710"
        $process = Start-Process -FilePath $BackendExe -PassThru -WindowStyle Hidden
        $ready = $false
        try {
            for ($attempt = 0; $attempt -lt 180; $attempt++) {
                if ($process.HasExited) {
                    throw "封装后的本地分析服务提前退出（$($process.ExitCode)）"
                }
                try {
                    $health = Invoke-RestMethod -Uri "http://127.0.0.1:18710/api/health" -TimeoutSec 1
                    if ($health.status -eq "ok") {
                        $ready = $true
                        break
                    }
                } catch {
                    Start-Sleep -Milliseconds 500
                }
            }
            if (-not $ready) { throw "封装后的本地分析服务在 90 秒内未通过启动检查" }
        } finally {
            if ($process -and -not $process.HasExited) {
                Stop-Process -Id $process.Id -Force
                $process.WaitForExit()
            }
        }
    } finally {
        $env:BANK_FLOW_ROOT_DIR = $previousRoot
        Remove-Item Env:BANK_FLOW_PORT -ErrorAction SilentlyContinue
    }
}

if (-not [Environment]::Is64BitOperatingSystem) {
    throw "安装包必须在 64 位 Windows 10/11 构建环境中生成。"
}
Require-Command "python" "请在构建电脑安装 Python 3.12 x64。目标电脑不需要安装 Python。"
Require-Command "node" "请在构建电脑安装 Node.js 22.6 或更新版本 x64。目标电脑不需要安装 Node.js。"
Require-Command "npm" "请在构建电脑安装 Node.js 22.6 或更新版本 x64。"
Require-Command "cargo" "请在构建电脑安装 Rust stable 和 Visual Studio 2022 C++ Build Tools。"
Require-Command "rustup" "请使用 rustup 安装 Rust stable。"

$PythonVersion = & python -c "import platform,sys; print(f'{sys.version_info.major}.{sys.version_info.minor}|{platform.architecture()[0]}')"
if ($LASTEXITCODE -ne 0 -or -not $PythonVersion.StartsWith("3.12|64bit")) {
    throw "检测到 Python $PythonVersion；请使用 Python 3.12 x64 构建后端。"
}

Write-Host "[1/7] 检查公开版构建环境（默认不携带用户项目）" -ForegroundColor Cyan

Write-Host "[2/7] 创建独立的 Windows Python 构建环境" -ForegroundColor Cyan
$PackageVenv = Join-Path $Root "build\windows\.venv-package"
if (-not (Test-Path (Join-Path $PackageVenv "Scripts\python.exe"))) {
    Invoke-Native "python" @("-m", "venv", $PackageVenv)
}
$PackagePython = Join-Path $PackageVenv "Scripts\python.exe"
Invoke-Native $PackagePython @("-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel")
Invoke-Native $PackagePython @(
    "-m", "pip", "install",
    "--extra-index-url", "https://www.paddlepaddle.org.cn/packages/stable/cpu/",
    "-r", (Join-Path $Backend "requirements-windows-package.txt")
)

# 在依赖安装完成后生成空白初始化库，构建机不需要已有用户数据库。
if (-not $SkipSeed) {
    Invoke-Native $PackagePython @((Join-Path $Root "scripts\prepare_windows_seed.py"), "--force")
}
if (-not (Test-Path (Join-Path $Seed "data\app.sqlite")) -or -not (Test-Path (Join-Path $Seed "data\analysis.duckdb"))) {
    throw "首次启动数据不完整。请先生成空白初始化资源。"
}
$SeedInfo = Get-Content (Join-Path $Seed "seed-manifest.json") -Raw | ConvertFrom-Json
if ($SeedInfo.contains_user_data -ne $false -or $SeedInfo.seed_type -ne "EMPTY_PUBLIC") {
    throw "公开版安装包拒绝携带用户项目，请重新生成空白初始化资源。"
}
Invoke-Native $PackagePython @((Join-Path $Root "scripts\validate_public_seed.py"), $Seed)

if (-not $SkipTests) {
    Write-Host "[3/7] 运行后端回归测试" -ForegroundColor Cyan
    Invoke-Native $PackagePython @("-m", "pip", "install", "pytest")
    Push-Location $Backend
    try {
        Invoke-Native $PackagePython @("-m", "pytest", "-q")
    } finally {
        Pop-Location
    }
} else {
    Write-Host "[3/7] 已跳过回归测试" -ForegroundColor Yellow
}

Write-Host "[4/7] 封装无需 Python 的本地分析服务" -ForegroundColor Cyan
if (Test-Path $SidecarDir) { Remove-Item $SidecarDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $SidecarDir | Out-Null
$PyInstallerWork = Join-Path $Root "build\windows\pyinstaller"
if (Test-Path $PyInstallerWork) { Remove-Item $PyInstallerWork -Recurse -Force }
Invoke-Native $PackagePython @(
    "-m", "PyInstaller",
    "--noconfirm", "--clean", "--onedir", "--console",
    "--name", "bank-flow-backend",
    "--paths", $Backend,
    "--add-data", "$Backend\migrations;migrations",
    "--collect-submodules", "uvicorn",
    "--collect-submodules", "app",
    "--collect-all", "duckdb",
    "--collect-all", "polars",
    "--collect-all", "cv2",
    "--collect-all", "paddle",
    "--collect-all", "paddleocr",
    "--collect-all", "paddlex",
    "--collect-all", "pdfplumber",
    "--collect-all", "reportlab",
    "--distpath", $SidecarDir,
    "--workpath", (Join-Path $PyInstallerWork "work"),
    "--specpath", (Join-Path $PyInstallerWork "spec"),
    (Join-Path $Backend "run_local.py")
)

$Sidecar = Join-Path $SidecarDir "bank-flow-backend\bank-flow-backend.exe"
if (-not (Test-PeFile $Sidecar)) { throw "本地分析服务 EXE 无效：$Sidecar" }

if (-not $SkipOcrModels) {
    Write-Host "  正在准备离线中文 OCR 模型（只在构建时下载）" -ForegroundColor DarkCyan
    if (Test-Path $OcrModels) { Remove-Item $OcrModels -Recurse -Force }
    Invoke-Native $PackagePython @(
        (Join-Path $Root "scripts\prepare_windows_ocr_models.py"),
        "--output", $OcrModels
    )
    Copy-Item $OcrModels (Join-Path $SidecarDir "ocr-models") -Recurse -Force
}
Test-PackagedBackend $Sidecar

Write-Host "[5/7] 构建前端静态资源" -ForegroundColor Cyan
Push-Location $Desktop
try {
    Invoke-Native "npm" @("ci", "--no-audit", "--no-fund")
    Invoke-Native "npm" @("run", "build")

    Write-Host "[6/7] 生成 Windows 10/11 x64 离线 NSIS 安装包" -ForegroundColor Cyan
    Invoke-Native "rustup" @("target", "add", $TargetTriple)
    Invoke-Native "npm" @("run", "tauri:build", "--", "--target", $TargetTriple, "--bundles", "nsis")
} finally {
    Pop-Location
}

Write-Host "[7/7] 校验并收集安装包" -ForegroundColor Cyan
New-Item -ItemType Directory -Force -Path $Output | Out-Null
$BundleDir = Join-Path $Desktop "src-tauri\target\$TargetTriple\release\bundle\nsis"
$Installer = Get-ChildItem $BundleDir -Filter "*.exe" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $Installer) { throw "未找到 NSIS 安装包：$BundleDir" }
if (-not (Test-PeFile $Installer.FullName)) { throw "安装包不是有效的 Windows PE 文件：$($Installer.FullName)" }
if ($Installer.Length -lt 10MB) { throw "安装包体积异常（$($Installer.Length) 字节），可能缺少运行资源" }

$FinalInstaller = Join-Path $Output $Installer.Name
Copy-Item $Installer.FullName $FinalInstaller -Force
$Hash = Get-FileHash $FinalInstaller -Algorithm SHA256
$PackageInfo = [ordered]@{
    product = "银行流水智能分析系统"
    version = (Get-Content (Join-Path $Desktop "package.json") -Raw | ConvertFrom-Json).version
    architecture = "x86_64"
    supported_windows = @("Windows 10 22H2 x64", "Windows 11 x64")
    installer = $Installer.Name
    installer_bytes = (Get-Item $FinalInstaller).Length
    sha256 = $Hash.Hash
    bundled_runtime = @("Python 3.12 后端", "WebView2 离线安装器", "DuckDB", "Polars", "PaddleOCR 中文模型")
    target_requires_development_environment = $false
    generated_at = (Get-Date).ToString("o")
}
$PackageInfo | ConvertTo-Json -Depth 4 | Out-File (Join-Path $Output "windows-package-manifest.json") -Encoding utf8
"$($Hash.Hash)  $($Installer.Name)" | Out-File (Join-Path $Output "$($Installer.Name).sha256.txt") -Encoding utf8
@"
银行流水智能分析系统 Windows 离线安装包

支持系统：Windows 10 22H2 x64、Windows 11 x64
安装方式：双击 $($Installer.Name)
目标电脑无需安装：Python、Node.js、Rust、Visual Studio、DuckDB
首次启动：初始化空白数据库，不携带用户项目
本地数据：%LOCALAPPDATA%\cn.local.bank-flow-analysis\data
完整性校验：SHA-256 $($Hash.Hash)

注意：导入后的用户数据保存在本机，不得随安装包或公开仓库传播。
"@ | Out-File (Join-Path $Output "安装与验收说明.txt") -Encoding utf8

Write-Host "" 
Write-Host "Windows 离线安装包已生成并通过校验：" -ForegroundColor Green
Write-Host $FinalInstaller -ForegroundColor Green
Write-Host "SHA-256: $($Hash.Hash)"
Write-Host "目标电脑无需安装 Python、Node.js、Rust 或数据库。"
