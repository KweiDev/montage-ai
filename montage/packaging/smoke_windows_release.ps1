param(
    [Parameter(Mandatory=$true)][string]$Installer,
    [Parameter(Mandatory=$true)][string]$InstallDir,
    [Parameter(Mandatory=$true)][string]$DataDir
)
$ErrorActionPreference = 'Stop'
$Installer = (Resolve-Path -LiteralPath $Installer).Path
$InstallDir = [IO.Path]::GetFullPath($InstallDir)
$SelectedDataDir = [IO.Path]::GetFullPath($DataDir)
if ($InstallDir.Length -gt 3) { $InstallDir = $InstallDir.TrimEnd('\') }
if ($SelectedDataDir.Length -gt 3) { $SelectedDataDir = $SelectedDataDir.TrimEnd('\') }
$DataDir = $SelectedDataDir
while ($InstallDir.Equals($DataDir, [StringComparison]::OrdinalIgnoreCase) -or
    $InstallDir.StartsWith(($DataDir.TrimEnd('\') + '\'), [StringComparison]::OrdinalIgnoreCase)) {
    $DataDir = Join-Path $DataDir 'UserData'
}
$runtimeDir = Join-Path $InstallDir '_internal'
if ($DataDir.Equals($runtimeDir, [StringComparison]::OrdinalIgnoreCase) -or
    $DataDir.StartsWith(($runtimeDir + '\'), [StringComparison]::OrdinalIgnoreCase)) {
    $DataDir = Join-Path $InstallDir 'UserData'
}
if ((Test-Path -LiteralPath $InstallDir) -or (Test-Path -LiteralPath $SelectedDataDir)) {
    throw 'The acceptance install and data directories must both be new.'
}
$sourceDir = "$DataDir.source-empty"
if (Test-Path -LiteralPath $sourceDir) { throw 'The isolated source directory must be new.' }
$registration = 'HKCU:\Software\Montage'
$oldRegistration = Get-ItemProperty -Path $registration -ErrorAction SilentlyContinue
$hadDataRoot = $null -ne $oldRegistration -and
    $oldRegistration.PSObject.Properties.Name -contains 'DataRoot'
$oldDataRoot = if ($hadDataRoot) { $oldRegistration.DataRoot } else { $null }

function Install-TestCopy {
    param([switch]$SelectData)
    $arguments = if ($SelectData) {
        @('/S', "/DATADIR=`"$SelectedDataDir`"", "/SOURCEDATADIR=`"$sourceDir`"", "/D=$InstallDir")
    } else { @('/S', "/D=$InstallDir") }
    $run = Start-Process -FilePath $Installer -ArgumentList $arguments `
        -PassThru -Wait -WindowStyle Hidden
    if ($run.ExitCode -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $InstallDir 'MontageLauncher.exe'))) {
        throw "Installer failed with exit code $($run.ExitCode)."
    }
}

function Test-InstalledShortcuts {
    $expectedIcon = Join-Path $InstallDir '_internal\montage\packaging\montage-transparent.ico'
    if (-not (Test-Path -LiteralPath $expectedIcon -PathType Leaf)) {
        throw 'The installed Montage icon is missing.'
    }
    $shell = New-Object -ComObject WScript.Shell
    foreach ($shortcutPath in @(
        (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Montage.lnk'),
        (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Montage\Montage.lnk')
    )) {
        if (-not (Test-Path -LiteralPath $shortcutPath -PathType Leaf)) {
            throw "Installer did not create shortcut: $shortcutPath"
        }
        $shortcut = $shell.CreateShortcut($shortcutPath)
        if ($shortcut.IconLocation -ne "$expectedIcon,0") {
            throw "Shortcut icon points elsewhere: $shortcutPath -> $($shortcut.IconLocation)"
        }
    }
}

function Test-InstalledLaunch {
    $savedPath = $env:PATH
    try {
        $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
        $process = Start-Process -FilePath (Join-Path $InstallDir 'MontageLauncher.exe') `
            -ArgumentList @('--no-browser') `
            -PassThru -WindowStyle Hidden
    } finally {
        $env:PATH = $savedPath
    }
    try {
        $healthy = $false
        $lastHealthError = ''
        for ($attempt = 0; $attempt -lt 120; $attempt++) {
            Start-Sleep -Milliseconds 500
            $process.Refresh()
            if ($process.HasExited) { throw "Packaged launcher exited: $($process.ExitCode)" }
            foreach ($line in (& netstat -ano -p tcp)) {
                if ($line -match ('^\s*TCP\s+127\.0\.0\.1:(\d+)\s+\S+\s+LISTENING\s+' + $process.Id + '\s*$')) {
                    try {
                        $reply = Invoke-RestMethod -Uri "http://127.0.0.1:$($Matches[1])/health" -TimeoutSec 2
                        if ($reply.status -eq 'ok') { $healthy = $true; break }
                    } catch { $lastHealthError = $_.Exception.Message }
                }
            }
            if ($healthy) { break }
        }
        if (-not $healthy -or -not (Test-Path -LiteralPath (Join-Path $DataDir 'montage.sqlite3'))) {
            throw "The installed app did not create its local database and healthy loopback service. Last health error: $lastHealthError"
        }
        Write-Output "HEALTH_OK process=$($process.Id)"
    } finally {
        if (-not $process.HasExited) {
            Stop-Process -Id $process.Id -Force
            $process.WaitForExit()
        }
    }
}

try {
    Install-TestCopy -SelectData
    Test-InstalledShortcuts
    $chosen = (Get-ItemProperty -Path $registration).DataRoot
    if ([IO.Path]::GetFullPath($chosen) -ne $DataDir) { throw 'Installer did not save the chosen data directory.' }
    Test-InstalledLaunch
    $before = (Get-Item -LiteralPath (Join-Path $DataDir 'montage.sqlite3')).Length
    Install-TestCopy
    Test-InstalledShortcuts
    Test-InstalledLaunch
    $after = (Get-Item -LiteralPath (Join-Path $DataDir 'montage.sqlite3')).Length
    if ($before -ne $after) { throw 'Same-version reinstall unexpectedly changed the database size.' }
    $uninstaller = Join-Path $InstallDir 'Uninstall.exe'
    $removed = Start-Process -FilePath $uninstaller -ArgumentList '/S' `
        -PassThru -Wait -WindowStyle Hidden
    if ($removed.ExitCode -ne 0 -or (Test-Path -LiteralPath (Join-Path $InstallDir 'MontageLauncher.exe'))) {
        throw 'Silent uninstall did not remove the program.'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $DataDir 'montage.sqlite3'))) {
        throw 'Uninstall deleted the test data.'
    }
    Write-Output 'INSTALL_REINSTALL_UNINSTALL_DATA_RETAINED'
} finally {
    if ($hadDataRoot) {
        New-Item -Path $registration -Force | Out-Null
        Set-ItemProperty -Path $registration -Name 'DataRoot' -Value $oldDataRoot
    } else {
        Remove-ItemProperty -Path $registration -Name 'DataRoot' -ErrorAction SilentlyContinue
    }
}
