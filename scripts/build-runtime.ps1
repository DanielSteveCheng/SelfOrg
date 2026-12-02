# Builds the private Python that ships inside the installer (docs/packaging-plan.md):
#   desktop/build/runtime/   python.exe (embeddable CPython, pinned + checksum-checked) and site-packages/
#                            (exact, hash-checked versions from requirements/app.lock)
#   desktop/build/engine/    selforg/ and skills/ (the engine's source, run as `python -m selforg.api`)
# Run from anywhere: powershell -ExecutionPolicy Bypass -File scripts/build-runtime.ps1
# Needs the dev environment (.venv, Python 3.12 on Windows x64): its pip installs the wheels.
$ErrorActionPreference = "Stop"

$PythonVersion = "3.12.10"  # 3.12's last release with Windows binaries; the locks are compiled for 3.12
$PythonSha256 = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"  # (python.org's MD5 checked too)
$Repo = Split-Path -Parent $PSScriptRoot
$Build = Join-Path $Repo "desktop\build"
$Cache = Join-Path $Build "cache"
$Runtime = Join-Path $Build "runtime"
$Engine = Join-Path $Build "engine"
$DevPython = Join-Path $Repo ".venv\Scripts\python.exe"

New-Item -ItemType Directory -Force $Cache | Out-Null
$Zip = Join-Path $Cache "python-$PythonVersion-embed-amd64.zip"
if (-not (Test-Path $Zip)) {
    Write-Host "Downloading Python $PythonVersion (embeddable)..."
    Invoke-WebRequest "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip" -OutFile $Zip
}
$hash = (Get-FileHash $Zip -Algorithm SHA256).Hash.ToLower()
if ($hash -ne $PythonSha256) {
    Remove-Item $Zip
    throw "Python download checksum mismatch ($hash). Deleted it; run again, and if it repeats, don't ship."
}

foreach ($dir in $Runtime, $Engine) { if (Test-Path $dir) { Remove-Item -Recurse -Force $dir } }
Expand-Archive $Zip -DestinationPath $Runtime

# The ._pth file is the embeddable Python's whole search path (PYTHONPATH is ignored): its own library,
# the bundled packages, and the engine's source next to it.
$tag = ($PythonVersion.Split(".")[0..1] -join "")
Set-Content -Encoding ascii (Join-Path $Runtime "python$tag._pth") @"
python$tag.zip
.
site-packages
..\engine
import site
"@

Write-Host "Installing the engine's dependencies (hash-checked)..."
& $DevPython -m pip install --quiet --disable-pip-version-check --require-hashes --no-deps --only-binary=:all: `
    --platform win_amd64 --python-version $PythonVersion --implementation cp `
    --target (Join-Path $Runtime "site-packages") -r (Join-Path $Repo "requirements\app.lock")
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
# The packages' command-line launchers (uvicorn.exe, fastapi.exe…) aren't used: the app runs python -m selforg.api.
Remove-Item -Recurse -Force (Join-Path $Runtime "site-packages\bin") -ErrorAction SilentlyContinue

Write-Host "Copying the engine..."
New-Item -ItemType Directory -Force $Engine | Out-Null
foreach ($name in "selforg", "skills") {
    robocopy (Join-Path $Repo $name) (Join-Path $Engine $name) /E /NFL /NDL /NJH /NJS /NP /XD __pycache__ | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "copying $name failed" }
}

$Py = Join-Path $Runtime "python.exe"
& $Py -m compileall -q -j 0 $Engine (Join-Path $Runtime "site-packages") | Out-Null  # faster first start
& $Py -c "import selforg.api, selforg.core.skills as s, fastapi, uvicorn, PIL, icalendar, keyring; assert s.SKILLS_DIR.is_dir(); print('runtime OK')"
if ($LASTEXITCODE -ne 0) { throw "the runtime can't import the engine" }
$size = (Get-ChildItem -Recurse $Runtime, $Engine | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("Runtime ready: {0:N0} MB in {1}" -f $size, $Build)
