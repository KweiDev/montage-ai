param([string]$DataDir)
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$workspaceRoot = Split-Path -Parent $projectRoot
$localDeps = Join-Path $projectRoot '.deps'
if (Test-Path -LiteralPath $localDeps) {
    $env:PYTHONPATH = $localDeps + [IO.Path]::PathSeparator + $workspaceRoot
} else {
    $env:PYTHONPATH = $workspaceRoot
}
Set-Location -LiteralPath $workspaceRoot
if ($DataDir) {
    python -m montage.apps.launcher.main --data-dir $DataDir
} else {
    python -m montage.apps.launcher.main
}
