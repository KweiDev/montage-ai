$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$workspaceRoot = Split-Path -Parent $projectRoot
$localDeps = Join-Path $projectRoot '.deps'
if (Test-Path -LiteralPath $localDeps) {
    $env:PYTHONPATH = $localDeps + [IO.Path]::PathSeparator + $workspaceRoot
} else {
    $env:PYTHONPATH = $workspaceRoot
}
Set-Location -LiteralPath $workspaceRoot
python -m montage.apps.launcher.main
