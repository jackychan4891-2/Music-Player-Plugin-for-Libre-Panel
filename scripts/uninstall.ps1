<#
    Takes the Music Player plugin out again.

    Removes <settings>/plugins/spotify_canvas. Your secrets file and your config.toml are
    left alone: the plugin restores the light ring's own settings when it stops.

    Run:  powershell -ExecutionPolicy Bypass -File scripts\uninstall.ps1
    Then restart Libre Panel, and take "spotify_canvas" out of [services] enabled if you
    added it by hand.
#>

[CmdletBinding()]
param(
    [string]$Settings
)

$ErrorActionPreference = 'Stop'

if (-not $Settings) {
    $where = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Libre Panel\libre-panel.exe'),
        (Join-Path $env:LOCALAPPDATA 'Libre Panel\libre-panel.exe'),
        (Join-Path $env:ProgramFiles 'Libre Panel\libre-panel.exe')
    )
    $cli = $where | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($cli) {
        try {
            $line = & $cli config path 2>$null | Select-Object -First 1
            if ($line) { $Settings = (Get-Item $line.Trim()).DirectoryName }
        } catch { }
    }
    if (-not $Settings -and $env:APPDATA) { $Settings = Join-Path $env:APPDATA 'LibrePanel' }
}

$target = Join-Path $Settings 'plugins\spotify_canvas'
if (-not (Test-Path $target)) {
    Write-Host "nothing installed at $target"
    return
}

if ((Get-Process -Name 'LibrePanel' -ErrorAction SilentlyContinue) -or
    (Get-Process -Name 'libre-panel-plugins' -ErrorAction SilentlyContinue)) {
    Write-Warning 'Libre Panel is running: quit it first so the plugin host lets go.'
}

Remove-Item $target -Recurse -Force
Write-Host "removed $target"
Write-Host "kept your secrets file: $(Join-Path $Settings 'private\spotify.toml')"
Write-Host 'Restart Libre Panel to finish.'
