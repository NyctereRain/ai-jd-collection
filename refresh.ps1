# 更新数据：采集 → 导出 → 分析
param(
    [switch]$NoLlm,     # 跳过 LLM，只出统计版报告
    [int]$Days = 7
)
$ErrorActionPreference = "Continue"
$env:PYTHONIOENCODING = "utf-8"
Set-Location $PSScriptRoot

$py = "C:\Users\Lattee\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if (-not (Test-Path $py)) { $py = "python" }

$t0 = Get-Date
& $py -m pipeline.collect
$collectExit = $LASTEXITCODE
& $py -m pipeline.export

$analyzeArgs = @("-m", "pipeline.analyze", "--days", $Days)
if ($NoLlm) { $analyzeArgs += "--no-llm" }
& $py @analyzeArgs

Write-Host ("耗时 {0:N1} 分钟" -f ((Get-Date) - $t0).TotalMinutes) -ForegroundColor DarkGray
if ($collectExit -ne 0) { Write-Host "注意：部分数据源采集失败，详见上方日志" -ForegroundColor Yellow }
exit $collectExit
