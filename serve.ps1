# 启动本地站点：http://127.0.0.1:8787
$ErrorActionPreference = "Stop"
$py = "C:\Users\Lattee\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if (-not (Test-Path $py)) { $py = "python" }

if (-not (Test-Path (Join-Path $PSScriptRoot "site\data\jobs.json"))) {
    Write-Host "尚未生成数据，先运行 .\refresh.ps1" -ForegroundColor Yellow
    exit 1
}

Write-Host "AI JD Collection → http://127.0.0.1:8787" -ForegroundColor DarkYellow
Start-Process "http://127.0.0.1:8787/"
& $py -m http.server 8787 --bind 127.0.0.1 --directory (Join-Path $PSScriptRoot "site")
