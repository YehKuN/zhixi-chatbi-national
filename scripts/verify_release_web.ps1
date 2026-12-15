param(
    [switch]$SkipBuild
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    $python = ".venv\Scripts\python.exe"
    if (-not (Test-Path $python)) {
        throw "缺少 $python，无法执行发布形态预检"
    }
    if (-not $SkipBuild) {
        Write-Host "== 构建前端 =="
        npm run build
        if ($LASTEXITCODE -ne 0) {
            throw "前端构建失败，预检终止"
        }
    }
    $env:PYTHONIOENCODING = "utf-8"
    & $python "scripts\verify_release_web.py"
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
