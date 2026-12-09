param(
    [string]$Proxy = "http://127.0.0.1:10808",
    [switch]$SkipRelease,
    [switch]$SkipTests,
    [switch]$ResumeFromPush
)

$ErrorActionPreference = 'Stop'
$BundleName = "v1_1_3_logistics_rooms_v2"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PatchFile = Join-Path $ScriptDir "$BundleName.patch"
$ReleaseJson = Join-Path $ScriptDir "release.json"

$Rel = Get-Content -Raw -Encoding UTF8 $ReleaseJson | ConvertFrom-Json
$Tag = $Rel.tag
$CommitMsg = $Rel.commit_message
$RelTitle = $Rel.title
$RelNotes = $Rel.notes

git config maintenance.auto false
git config gc.auto 0

if (-not $ResumeFromPush) {
    Write-Host "Applying patch..."
    git apply --whitespace=nowarn $PatchFile
    if ($LASTEXITCODE -ne 0) { Write-Host "PATCH_RESULT=FAIL:APPLY"; exit $LASTEXITCODE }

    Write-Host "Building frontend bundle..."
    Push-Location ui
    node build.mjs
    $BuildExit = $LASTEXITCODE
    Pop-Location
    if ($BuildExit -ne 0) { Write-Host "PATCH_RESULT=FAIL:BUILD"; exit $BuildExit }

    Write-Host "Compiling Python modules..."
    python -m py_compile server/main.py server/storage.py server/prompts.py server/domains/logistics.py
    if ($LASTEXITCODE -ne 0) { Write-Host "PATCH_RESULT=FAIL:BUILD"; exit $LASTEXITCODE }

    if (-not $SkipTests) {
        Write-Host "Running unit tests..."
        python -m unittest discover -s tests -v
        if ($LASTEXITCODE -ne 0) { Write-Host "PATCH_RESULT=FAIL:TEST"; exit $LASTEXITCODE }
    }

    Write-Host "Cleaning temporary patch bundle before commit..."
    if (Test-Path "$BundleName.zip") { Remove-Item -Force "$BundleName.zip" }

    git add server/ ui/src/ tests/ dist/app.html
    git -c gc.auto=0 commit -m $CommitMsg
    if ($LASTEXITCODE -ne 0) { Write-Host "PATCH_RESULT=FAIL:COMMIT"; exit $LASTEXITCODE }
    git tag -f $Tag
}

Write-Host "Pushing main and tag $Tag..."
git push origin main
if ($LASTEXITCODE -ne 0) { Write-Host "PATCH_RESULT=FAIL:PUSH"; exit $LASTEXITCODE }
git push origin $Tag --force
if ($LASTEXITCODE -ne 0) { Write-Host "PATCH_RESULT=FAIL:PUSH"; exit $LASTEXITCODE }

if (-not $SkipRelease) {
    Write-Host "Publishing GitHub release $Tag..."
    if ($Proxy) {
        $env:HTTP_PROXY = $Proxy
        $env:HTTPS_PROXY = $Proxy
    }
    $RelOk = $false
    for ($i = 1; $i -le 3; $i++) {
        gh release create $Tag --title $RelTitle --notes $RelNotes
        if ($LASTEXITCODE -eq 0) { $RelOk = $true; break }
        Start-Sleep -Seconds 3
    }
    if (-not $RelOk) { Write-Host "PATCH_RESULT=FAIL:RELEASE"; exit 1 }
}

Write-Host "PATCH_RESULT=OK"
exit 0
