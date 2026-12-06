param(
    [ValidateSet('server', 'web', 'preview')]
    [string]$Service = 'server',
    [switch]$BranchDemo
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$previousBranchDemo = $env:ECHO_BRANCH_DEMO
Push-Location $projectRoot
try {
    if ($Service -eq 'server') {
        $projectPython = Join-Path $projectRoot 'server\.venv\Scripts\python.exe'
        if (-not (Test-Path -LiteralPath $projectPython)) {
            throw '先运行 python -m venv .\server\.venv，并安装 server\requirements.txt。'
        }
        if ($BranchDemo) { $env:ECHO_BRANCH_DEMO = '1' }
        & $projectPython -m uvicorn server.app:app --host 127.0.0.1 --port 8000
    } else {
        $npmTask = if ($Service -eq 'preview') { 'preview' } else { 'dev' }
        & npm.cmd --prefix web run $npmTask
    }
    if ($LASTEXITCODE -ne 0) { throw "EchoTown 启动命令退出，代码 $LASTEXITCODE。" }
} finally {
    if ($Service -eq 'server' -and $BranchDemo) { $env:ECHO_BRANCH_DEMO = $previousBranchDemo }
    Pop-Location
}

