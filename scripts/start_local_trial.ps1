param([switch]$NoBrowser)

$ErrorActionPreference = 'Stop'
$projectDir = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $projectDir 'apps\backend'
$frontendDir = Join-Path $projectDir 'apps\desktop'
$trialDir = Join-Path $projectDir 'build\local-trial'
$backendEntry = Join-Path $backendDir 'run_local.py'
$frontendEntry = Join-Path $frontendDir 'node_modules\vite\bin\vite.js'
$pythonExe = Join-Path $backendDir '.venv\Scripts\python.exe'
$nodeExe = (Get-Command node.exe).Source
$frontendPort = 4173
$frontendUrl = "http://127.0.0.1:$frontendPort/"
$env:BANK_FLOW_ROOT_DIR = $trialDir
$env:BANK_FLOW_HOST = '127.0.0.1'
$env:BANK_FLOW_PORT = '8710'
$env:BANK_FLOW_RELOAD = '0'
$env:PYTHONUTF8 = '1'

function Start-LocalService($name, $port, $entry, $exe, $arguments, $workingDir, $url) {
    $errorLog = Join-Path $trialDir "$name.stderr.log"
    $listener = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($listener) {
        foreach ($connection in $listener) {
            $owner = Get-CimInstance Win32_Process -Filter "ProcessId=$($connection.OwningProcess)"
            if ($connection.LocalAddress -ne '127.0.0.1' -or $owner.CommandLine -notlike "*$entry*") {
                throw "Port $port is already in use by another service."
            }
        }
    } else {
        $process = Start-Process -FilePath $exe -ArgumentList $arguments -WorkingDirectory $workingDir `
            -RedirectStandardOutput (Join-Path $trialDir "$name.stdout.log") `
            -RedirectStandardError $errorLog -WindowStyle Hidden -PassThru
    }

    for ($attempt = 0; $attempt -lt 40; $attempt++) {
        if ($process -and $process.HasExited) { break }
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 2
            if ($response.StatusCode -eq 200) { return }
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
    throw "$name did not start. See $errorLog"
}

if (-not (Test-Path (Join-Path $trialDir 'data\app.sqlite')) -or
    -not (Test-Path $pythonExe) -or -not (Test-Path $frontendEntry) -or
    -not (Test-Path (Join-Path $frontendDir 'dist\index.html'))) {
    throw 'The local trial installation is incomplete.'
}

Start-LocalService 'backend' 8710 $backendEntry $pythonExe "`"$backendEntry`"" `
    $backendDir 'http://127.0.0.1:8710/api/health'
Start-LocalService 'frontend' $frontendPort $frontendEntry $nodeExe "`"$frontendEntry`" preview --host 127.0.0.1 --port $frontendPort --strictPort" `
    $frontendDir $frontendUrl

if (-not $NoBrowser) { Start-Process $frontendUrl }
