<#
    One line, straight from the repository:

        powershell -ExecutionPolicy Bypass -File scripts\install-online.ps1

    or, from a shell, once the repository is public:

        powershell -ExecutionPolicy Bypass -Command "iwr -useb https://raw.githubusercontent.com/jackychan4891-2/Music-Player-Plugin-for-Libre-Panel/main/scripts/install-online.ps1 | iex"

    What it does: download the archive of a tag, check the plugin is in it, copy it into
    Libre Panel's settings folder, and write an empty secrets file if there is not one.
    It asks before replacing anything. Nothing else is run from the download.
#>

[CmdletBinding()]
param(
    [string]$Tag = 'v1.1.0',                       # what to install; -Branch overrides it
    [string]$Branch = '',
    [string]$Repo = 'jackychan4891-2/Music-Player-Plugin-for-Libre-Panel',
    [string]$Settings,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Get-SettingsDir {
    if ($Settings) { return [System.IO.Path]::GetFullPath($Settings.TrimEnd('\', '/')) }

    foreach ($guess in @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Libre Panel\libre-panel.exe'),
        (Join-Path $env:LOCALAPPDATA 'Libre Panel\libre-panel.exe'),
        (Join-Path $env:ProgramFiles 'Libre Panel\libre-panel.exe')
    )) {
        if (-not (Test-Path $guess)) { continue }
        try {
            $line = & $guess config path 2>$null | Select-Object -First 1
            if ($line -and (Split-Path $line)) { return (Get-Item $line).Directory.FullName }
        } catch { }
    }
    if ($env:APPDATA) { return (Join-Path $env:APPDATA 'LibrePanel') }
    return (Join-Path $env:HOME '.config/LibrePanel')
}

$settings = Get-SettingsDir
$target = Join-Path $settings 'plugins\music_player'
$what = if ($Branch) { "heads/$Branch" } else { "tags/$Tag" }
$url = "https://codeload.github.com/$Repo/zip/refs/$what"
if ($url -notmatch '^https://codeload\.github\.com/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+/zip/refs/(tags|heads)/[A-Za-z0-9._-]+$') {
    throw "refusing a download URL that is not a GitHub archive: $url"
}

Write-Host "settings folder: $settings"
if ((Get-Process -Name 'LibrePanel', 'libre-panel-plugins' -ErrorAction SilentlyContinue)) {
    Write-Warning 'Libre Panel is running: quit it first, or the plugin host keeps the old code.'
}

$work = Join-Path ([System.IO.Path]::GetTempPath()) ("music-player-" + [Guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $work -Force | Out-Null
try {
    $archive = Join-Path $work 'plugin.zip'
    Write-Host "downloading $url"
    Invoke-WebRequest -Uri $url -OutFile $archive -UseBasicParsing -TimeoutSec 120

    Expand-Archive -Path $archive -DestinationPath $work -Force
    # one folder deep, whatever the ref is called
    $root = Get-ChildItem $work -Directory | Where-Object { Test-Path (Join-Path $_.FullName 'plugin\music_player\plugin.toml') } | Select-Object -First 1
    if (-not $root) { throw 'the archive did not contain plugin\music_player\plugin.toml' }
    $source = Join-Path $root.FullName 'plugin\music_player'

    if ((Test-Path $target) -and -not $Force) {
        $answer = Read-Host "Music Player is already installed at $target. Replace it? [y/N]"
        if ($answer -notin 'y', 'Y', 'yes', 'Yes') { throw 'left as it was' }
    }
    Copy-Item $source $target -Recurse -Force
    Write-Host "installed $target"

    $private = Join-Path $settings 'private'
    New-Item -ItemType Directory -Path $private -Force | Out-Null
    $secrets = Join-Path $private 'music_player.toml'
    $oldSecrets = Join-Path $private 'spotify.toml'
    if ((Test-Path $oldSecrets) -and -not (Test-Path $secrets)) {
        # version 1.0.0 kept the same values under the older name: move them, write no template
        Move-Item $oldSecrets $secrets
        Write-Host "moved the older secrets file to $secrets"
    }
    if (-not (Test-Path $secrets)) {
        @(
            '# Music Player: what the plugin reads, and only this file.',
            '# Keep it out of config.toml, which backups copy around.',
            'sp_dc = ""',
            'client_id = ""',
            'client_secret = ""',
            ''
        ) | Set-Content -Path $secrets -Encoding UTF8
        Write-Host "wrote $secrets (only the Canvas needs values in it)"
    }
} finally {
    Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
}

# The first release was called spotify_canvas: warn about the duplicate.
$old = Join-Path $settings 'plugins\spotify_canvas'
if (Test-Path $old) {
    Write-Warning 'The older spotify_canvas plugin is still installed: delete <settings>\plugins\spotify_canvas, and rename spotify-canvas / spotify_canvas in config.toml to music-player / music_player.'
}

Write-Host ''
Write-Host 'Then:'
Write-Host '  1. Settings -> Services -> music_player on (or add it to [services] enabled in config.toml)'
Write-Host '  2. restart Libre Panel'
Write-Host '  3. play something in the Spotify desktop app'
