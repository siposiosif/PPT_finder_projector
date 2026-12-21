param([switch]$WithVoice)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath '.venv/Scripts/python.exe')) {
        python -m venv .venv
        if ($LASTEXITCODE) { throw 'Could not create the Python environment.' }
    }
    $python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
    & $python -m pip install -r requirements.txt 'pyinstaller==6.21.0'
    if ($LASTEXITCODE) { throw 'Could not install application dependencies.' }
    if ($WithVoice) {
        & $python -m pip install 'torch==2.14.1+cu130' --index-url https://download.pytorch.org/whl/cu130
        if ($LASTEXITCODE) { throw 'Could not install CUDA PyTorch.' }
        & $python -m pip install -r requirements-voice.txt
        if ($LASTEXITCODE) { throw 'Could not install speech dependencies.' }
    }
} finally {
    Pop-Location
}
