# Publishes a new version: checks, builds the installer, tests it, and uploads it to GitHub Releases, where
# installed copies find it (electron-updater reads latest.yml there). See docs/packaging-plan.md.
#
# 1. Set "version" in desktop/package.json (e.g. 0.2.0), commit, and push.
# 2. $env:GH_TOKEN = "<a fine-grained GitHub token: this repository only, Contents: read and write>"
# 3. In desktop/: npm run release
#
# Nothing is published unless every check passes. The release is tagged v<version> on GitHub.
$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
$Desktop = Join-Path $Repo "desktop"
$Py = Join-Path $Repo ".venv\Scripts\python.exe"

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed: nothing was published." } }

$Version = (Get-Content (Join-Path $Desktop "package.json") -Raw | ConvertFrom-Json).version
if (-not $env:GH_TOKEN) { throw "Set GH_TOKEN first (see the top of this script)." }
$start = Get-Location
try {
    Set-Location $Repo
    Step "SelfOrg ${Version}: committed and pushed"
    if (git status --porcelain) { throw "There are uncommitted changes. Commit and push them first." }
    git fetch --quiet
    if ((git rev-parse HEAD) -ne (git rev-parse "@{u}")) { throw "This branch isn't pushed (or is behind). Push first." }
    # The tag v<version> marks the released commit. A tag already on this commit = retrying a failed upload: fine.
    $tagged = git ls-remote origin "refs/tags/v$Version^{}" "refs/tags/v$Version" | Select-Object -First 1
    if ($tagged -and -not $tagged.StartsWith((git rev-parse HEAD))) {
        throw "v$Version is already released (from another commit). Raise the version in desktop/package.json."
    }

    Step "Dependencies have no known vulnerabilities"
    & $Py -m pip_audit -r requirements/app.lock --require-hashes --disable-pip --progress-spinner off; Check "pip-audit"
    Set-Location $Desktop
    npm audit --omit=dev; Check "npm audit"  # what ships; the build tools' own advisories don't gate a release

    Step "Tests"
    Set-Location $Repo
    & $Py -m pytest -q; Check "Python tests"
    Set-Location $Desktop
    npm test; Check "UI tests"

    Step "Build: the private Python, the page, the installer"
    npm run build:runtime; Check "build-runtime"
    npm run dist; Check "the installer build"
    npm run test:packaged; Check "the packaged app test"

    Step "Publish to GitHub Releases"
    # GitHub publishes a release only for an existing tag: tag the commit that was just tested and built.
    Set-Location $Repo
    if (-not (git tag --list "v$Version")) { git tag -a "v$Version" -m "SelfOrg $Version"; Check "tagging" }
    git push origin "v$Version"; Check "pushing the tag v$Version"
    Set-Location $Desktop
    npx electron-builder --win nsis --publish always
    if ($LASTEXITCODE -ne 0) {
        throw "Uploading failed. The tag v$Version is pushed but no release was made: fix the problem and run npm run release again."
    }
    Write-Host "`nPublished SelfOrg $Version. Installed copies update within 4 hours (or Settings → Check now)." -ForegroundColor Green
}
finally {
    Set-Location $start
}
