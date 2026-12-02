param(
    [string]$Version = '0.5.8',
    [string]$Makensis = '',
    [switch]$Console
)
$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$workspace = Split-Path -Parent $project
$release = Join-Path $project "packaging\dist\Montage-$Version"
$python = Join-Path $project 'packaging\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Create packaging/.venv before building.' }
Push-Location -LiteralPath $project
try {
    $env:PYTHONPATH = $workspace
    & $python -c 'import PyInstaller' 2>$null
    if ($LASTEXITCODE -ne 0) { throw 'Install packaging/requirements-build.txt into the build environment.' }
    & $python (Join-Path $project 'branding\build_icons.py')
    if ($LASTEXITCODE -ne 0) { throw 'Montage icon build failed.' }
    $windowFlag = if ($Console) { '--console' } else { '--windowed' }
    & $python -m PyInstaller --noconfirm --onedir $windowFlag --name MontageLauncher `
      --icon "$project\packaging\montage-transparent.ico" `
      --paths $workspace `
      --distpath (Join-Path $project 'packaging\dist') `
      --workpath (Join-Path $project 'packaging\build') `
      --specpath (Join-Path $project 'packaging') `
      --add-data "$project\alembic.ini;montage" `
      --add-data "$project\apps\web;montage\apps\web" `
      --add-data "$project\packaging\montage.ico;montage\packaging" `
      --add-data "$project\packaging\montage-transparent.ico;montage\packaging" `
      --add-data "$project\packages\persistence\migrations;montage\packages\persistence\migrations" `
      --add-data "$project\packages\domain\template_assets;montage\packages\domain\template_assets" `
      --add-data "$project\packages\ai_gateway\assets;montage\packages\ai_gateway\assets" `
      --collect-all tzdata `
      --collect-submodules montage `
      (Join-Path $project 'packaging\launcher_entry.py')
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed.' }
    $built = Join-Path $project 'packaging\dist\MontageLauncher'
    if (-not (Test-Path -LiteralPath $built -PathType Container)) { throw 'Build output missing.' }
    if (Test-Path -LiteralPath $release) { throw "Release directory already exists: $release" }
    Move-Item -LiteralPath $built -Destination $release
    $releaseRoot = [IO.Path]::GetFullPath($release).TrimEnd('\') + '\'
    foreach ($cacheFile in @(Get-ChildItem -LiteralPath $release -Recurse -File -Filter '*.pyc')) {
        $resolved = [IO.Path]::GetFullPath($cacheFile.FullName)
        if (-not $resolved.StartsWith($releaseRoot, [StringComparison]::OrdinalIgnoreCase)) {
            throw "Cache file outside release directory: $resolved"
        }
        Remove-Item -LiteralPath $resolved
    }
    foreach ($cacheDir in @(Get-ChildItem -LiteralPath $release -Recurse -Directory -Filter '__pycache__' |
        Sort-Object { $_.FullName.Length } -Descending)) {
        $resolved = [IO.Path]::GetFullPath($cacheDir.FullName)
        if (-not $resolved.StartsWith($releaseRoot, [StringComparison]::OrdinalIgnoreCase)) {
            throw "Cache directory outside release directory: $resolved"
        }
        Remove-Item -LiteralPath $resolved
    }
    Copy-Item -LiteralPath (Join-Path $workspace 'LICENSE') -Destination (Join-Path $release 'LICENSE')
    Copy-Item -LiteralPath (Join-Path $workspace 'README.md') -Destination (Join-Path $release 'README.md')
    Copy-Item -LiteralPath (Join-Path $workspace 'docs\THIRD_PARTY.md') -Destination (Join-Path $release 'THIRD_PARTY.md')
    & $python (Join-Path $project 'packaging\write_release_manifest.py') $release $Version
    if ($LASTEXITCODE -ne 0) { throw 'Release manifest validation failed.' }
    if (-not $Makensis) {
        $command = Get-Command makensis -ErrorAction SilentlyContinue
        if ($command) { $Makensis = $command.Source }
    }
    if ($Makensis) {
        Push-Location -LiteralPath (Join-Path $project 'packaging')
        try {
            & $Makensis "/DAPP_VERSION=$Version" "/DRELEASE_ROOT=$release" `
              (Join-Path $project 'packaging\montage-installer.nsi')
            if ($LASTEXITCODE -ne 0) { throw 'NSIS build failed.' }
        } finally {
            Pop-Location
        }
        if (-not (Test-Path -LiteralPath (Join-Path $project "packaging\Montage-$Version-win-x64.exe") -PathType Leaf)) {
            throw 'NSIS output missing.'
        }
    } else {
        Write-Warning 'NSIS is unavailable. Verified onedir payload was built; installer was not built.'
    }
} finally {
    Pop-Location
}
