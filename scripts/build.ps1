# 설치 파일 만들기: 화면 빌드 → 테스트 → PyInstaller → 엔진 넣기 → Inno Setup
#   powershell -ExecutionPolicy Bypass -File scripts\build.ps1            # 전부
#   powershell -ExecutionPolicy Bypass -File scripts\build.ps1 -SkipTests # 테스트 빼고
# 결과: dist\MiniHeaven-Setup-<버전>.exe 와 dist\설치 안내.txt
param([switch]$SkipTests)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"
$version = (& $py -c "import sys; sys.path.insert(0, r'$root'); from app.core import paths; print(paths.VERSION)").Trim()
Write-Host "미니프로그램천국 $version 설치 파일 만들기"

# 1. 화면
Push-Location (Join-Path $root "ui")
try {
    if (-not (Test-Path node_modules)) { npm install }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "화면 빌드 실패" }
} finally { Pop-Location }

# 2. 테스트(실제 창·인터넷 테스트 빼고)
if (-not $SkipTests) {
    & $py -m pytest (Join-Path $root "tests") -q -n 3 --dist loadgroup -m "not e2e and not network"
    if ($LASTEXITCODE -ne 0) { throw "테스트 실패" }
}

# 3. 아이콘과 PyInstaller(onedir)
if (-not (Test-Path (Join-Path $root "packaging\icon.ico"))) { & $py (Join-Path $root "scripts\make_icon.py") }
$dist = Join-Path $root "build\dist"
& $py -m PyInstaller (Join-Path $root "packaging\mini-heaven.spec") --noconfirm --distpath $dist --workpath (Join-Path $root "build\work") --log-level WARN
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 실패" }
$app = Join-Path $dist "MiniHeaven"
# 사용 설명서 문서: guide\guide.md(글을 고치는 곳) + 그림 → 한 파일짜리 HTML(시작 메뉴 바로 가기, 설치 파일 옆에도)
& $py (Join-Path $root "scripts\make_guide_doc.py") (Join-Path $app "사용 설명서.html")
if ($LASTEXITCODE -ne 0) { throw "사용 설명서 문서 만들기 실패" }

# 4. 동봉 엔진: FFmpeg(ffmpeg·ffprobe + DLL), yt-dlp, Deno, 7-Zip, Ghostscript. 문서 엔진은 처음 쓸 때 받는다.
$engines = Join-Path $root "engines"
$target = Join-Path $app "engines"
if (Test-Path $target) { Remove-Item $target -Recurse -Force }
New-Item -ItemType Directory -Force (Join-Path $target "ffmpeg\bin") | Out-Null
Copy-Item (Join-Path $engines "ffmpeg\bin\*") (Join-Path $target "ffmpeg\bin") -Exclude "ffplay.exe"
Copy-Item (Join-Path $engines "ffmpeg\LICENSE.txt") (Join-Path $target "ffmpeg") -ErrorAction SilentlyContinue
foreach ($e in @("yt-dlp", "deno", "7zip", "ghostscript")) {
    if (-not (Test-Path (Join-Path $engines $e))) { throw "engines\$e 가 없어요: scripts\fetch_engines.py 를 먼저 실행하세요" }
    Copy-Item (Join-Path $engines $e) $target -Recurse
}
# Ghostscript는 VC++ 런타임이 필요하다(깨끗한 PC에는 없을 수 있음) → 옆에 함께 둔다
foreach ($dll in @("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "vcruntime140.dll", "vcruntime140_1.dll")) {
    Copy-Item (Join-Path "$env:SystemRoot\System32" $dll) (Join-Path $target "ghostscript\bin") -Force
}
# versions.json 은 넣지 않는다: 덮어 설치할 때 앱이 기록한 문서 엔진 버전을 지우지 않게(동봉 엔진은 실행해서 버전을 읽음)

# 5. 설치 파일
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6(ISCC.exe)을 찾지 못했어요" }
& $iscc /Q "/DAppVersion=$version" "/DSourceDir=$app" (Join-Path $root "packaging\installer.iss")
if ($LASTEXITCODE -ne 0) { throw "Inno Setup 실패" }

# 6. 함께 보낼 안내
Copy-Item (Join-Path $root "packaging\설치 안내.txt") (Join-Path $root "dist\설치 안내.txt") -Force
Copy-Item (Join-Path $app "사용 설명서.html") (Join-Path $root "dist\사용 설명서.html") -Force
Get-ChildItem (Join-Path $root "dist") | Format-Table Name, @{n = "MB"; e = { [math]::Round($_.Length / 1MB, 1) } }
