# 전체 시험을 빨리 돌리기(한 줄로 돌리면 12분쯤 → 10분쯤).
# 1단계: 창을 띄우지 않는 시험을 3갈래로 나눠 동시에(화면 녹화·음성 모델·한글 프로그램은 tests/conftest.py 의 묶음대로 한 갈래에서 차례로).
# 2단계: 실제 창을 띄우는 시험(e2e)은 시간 재는 검사가 있어 컴퓨터가 한가할 때 하나씩.
# 쓰기: powershell -ExecutionPolicy Bypass -File scripts\test.ps1 [-Quick]   (-Quick: 1단계만)
param([switch]$Quick)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$py = Join-Path $root ".venv\Scripts\python.exe"
$tests = Join-Path $root "tests"
$failed = $false

$sw = [Diagnostics.Stopwatch]::StartNew()
& $py -m pytest $tests -q -n 3 --dist loadgroup -m "not e2e and not network"
if ($LASTEXITCODE -ne 0) { $failed = $true }
Write-Host ("1단계(창 없는 시험) {0}초" -f [int]$sw.Elapsed.TotalSeconds)

if (-not $Quick) {
    $sw.Restart()
    & $py -m pytest $tests -q -m "e2e"
    if ($LASTEXITCODE -ne 0) { $failed = $true }
    Write-Host ("2단계(실제 창 시험) {0}초" -f [int]$sw.Elapsed.TotalSeconds)
}

if ($failed) { Write-Host "실패한 시험이 있어요" -ForegroundColor Red; exit 1 }
Write-Host "모두 통과" -ForegroundColor Green
