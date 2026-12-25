<#
    Music Player for Libre Panel: puts the plugin folder where the app looks for it.

    It copies <this repo>/plugin/spotify_canvas into <settings>/plugins/spotify_canvas
    and, when there is no secrets file yet, writes an empty one for you to fill in.
    Nothing is downloaded, nothing else is touched, and no secret is printed.

    Run:  powershell -ExecutionPolicy Bypass -File scripts\install.ps1
    Then restart Libre Panel (quit it from the tray, start it again).
#>

[CmdletBinding()]
param(
    [string]$Settings,          # where config.toml lives; found when left out
    [switch]$Force              # overwrite an installed plugin of the same name
)

$ErrorActionPreference = 'Stop'

function Resolve-SettingsDir {
    # The folder may not exist yet: a first run before Libre Panel has written anything.
    if ($Settings) {
        return [System.IO.Path]::GetFullPath($Settings.TrimEnd('\', '/'))
    }

    $where = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Libre Panel\libre-panel.exe'),
        (Join-Path $env:LOCALAPPDATA 'Libre Panel\libre-panel.exe'),
        (Join-Path $env:ProgramFiles 'Libre Panel\libre-panel.exe')
    )
    $cli = $where | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($cli) {
        try {
            $line = & $cli config path 2>$null | Select-Object -First 1
            if ($line) {
                $found = (Get-Item $line.Trim()).DirectoryName
                if ($found) { return $found }
            }
        } catch { }
    }
    if ($env:APPDATA) { return (Join-Path $env:APPDATA 'LibrePanel') }
    return (Join-Path $env:HOME '.config/LibrePanel')
}

$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root 'plugin\spotify_canvas'
if (-not (Test-Path (Join-Path $source 'plugin.toml'))) {
    throw "plugin.toml not found under $source"
}

$settings = Resolve-SettingsDir
$target = Join-Path $settings 'plugins\spotify_canvas'
Write-Host "settings folder: $settings"

if ((Get-Process -Name 'LibrePanel' -ErrorAction SilentlyContinue) -or
    (Get-Process -Name 'libre-panel-plugins' -ErrorAction SilentlyContinue)) {
    Write-Warning 'Libre Panel is running: quit it first, or the plugin host keeps the old code.'
}

if (Test-Path $target) {
    if (-not $Force) {
        Write-Host "already installed at $target (use -Force to replace it)"
    } else {
        Copy-Item $source $target -Recurse -Force
        Write-Host "replaced $target"
    }
} else {
    New-Item -ItemType Directory -Path (Split-Path -Parent $target) -Force | Out-Null
    Copy-Item $source $target -Recurse
    Write-Host "installed $target"
}

# The private folder is never copied with the plugin: it holds the account's secrets.
$private = Join-Path $settings 'private'
New-Item -ItemType Directory -Path $private -Force | Out-Null
$secrets = Join-Path $private 'spotify.toml'
if (-not (Test-Path $secrets)) {
    $template = @(
        '# Music Player: what the plugin reads, and only this file.',
        '# Keep it out of config.toml, which backups copy around.',
        '#',
        '# sp_dc     : open.spotify.com''s cookie (browser DevTools -> Application -> Cookies).',
        '#             Needed only for the Canvas video.',
        '# client_id, client_secret : a Personal-tier app at developer.spotify.com.',
        '#             Needed only to look the track up for its Canvas.',
        'sp_dc = ""',
        'client_id = ""',
        'client_secret = ""',
        ''
    ) -join [Environment]::NewLine
    Set-Content -Path $secrets -Value $template -Encoding UTF8
    Write-Host "wrote $secrets (fill in the empty values for Canvas; lyrics need nothing)"
} else {
    Write-Host "secrets file already there: $secrets"
}

$config = Join-Path $settings 'config.toml'
$enabled = $false
if (Test-Path $config) {
    $enabled = (Get-Content $config -Raw) -match 'enabled\s*=\s*\[[^\]]*spotify_canvas'
}
Write-Host ''
if ($enabled) {
    Write-Host 'The service is listed in config.toml already.'
} else {
    Write-Host 'Last step: turn the service on in Libre Panel (Settings -> Services -> spotify_canvas),'
    Write-Host 'or add it to the enabled list in config.toml:'
    Write-Host '    [services]'
    Write-Host '    enabled = ["spotify_canvas"]'
}
Write-Host 'Then restart Libre Panel and play something in the Spotify desktop app.'
Write-Host 'The theme is called "Music Player"; picking it, or another theme, in the app controls the takeover.'
