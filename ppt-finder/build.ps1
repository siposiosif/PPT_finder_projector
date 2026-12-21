param(
    [string]$VoiceEnv = (Join-Path $PSScriptRoot '.venv'),
    [switch]$ReuseResources,
    [switch]$Installer
)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not $ReuseResources) {
        python restore_bibles.py
        if ($LASTEXITCODE) { throw 'Bible restore failed.' }
        $env:VOICE_ENV = (Resolve-Path -LiteralPath $VoiceEnv).Path
        python package_resources.py
        if ($LASTEXITCODE) { throw 'Resource packaging failed.' }
    }
    foreach ($archive in '.build/voice.zip', '.build/bibles.zip') {
        if (-not (Test-Path -LiteralPath $archive)) { throw "Missing $archive. Run build.ps1 without -ReuseResources." }
    }
    python -m PyInstaller --noconfirm --distpath ../release --workpath .build/freeze PPT_Finder.spec
    if ($LASTEXITCODE) { throw 'PPT Finder build failed.' }
    Copy-Item -LiteralPath '../README_RO.txt', 'Register-PPT-Finder.cmd' -Destination '../release/' -Force
    if (Test-Path -LiteralPath '../Ghid_PPT_Finder_RO.docx') {
        Copy-Item -LiteralPath '../Ghid_PPT_Finder_RO.docx' -Destination '../release/' -Force
    }
    python -c "from app.core.windows_app import create_shortcuts; create_shortcuts('../release/PPT_Finder.exe')"
    if ($LASTEXITCODE) { throw 'Windows shortcut creation failed.' }
    if ($Installer) {
        python installer/build.py
        if ($LASTEXITCODE) { throw 'Installer build failed.' }
        python installer/manifest.py
        if ($LASTEXITCODE) { throw 'Update manifest generation failed.' }
    }
} finally {
    Pop-Location
}
