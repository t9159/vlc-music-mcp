# Installs music-mcp on this computer. Safe to run again.
# Run: powershell -ExecutionPolicy Bypass -File .\setup.ps1
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'

# 1. Create the project's own Python environment.
if (-not (Test-Path $python)) {
    if (-not (Get-Command py -ErrorAction Ignore)) {
        throw 'Python was not found. Install 64-bit Python 3.11 or newer from python.org.'
    }
    py -3 -m venv (Join-Path $root '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the virtual environment.' }
}

# 2. Check the Python version.
& $python -c "import sys; sys.exit(sys.version_info < (3, 11))"
if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 or newer is required.' }

# 3. Install the libraries listed in pyproject.toml.
Write-Host 'Installing libraries...'
& $python -m pip install --quiet --disable-pip-version-check -e "${root}[dev]"
if ($LASTEXITCODE -ne 0) { throw 'Installing the libraries failed.' }

# 4. Check that VLC is installed and can be loaded.
& $python -c "import vlc; vlc.Instance('--quiet').release()"
if ($LASTEXITCODE -ne 0) {
    throw 'VLC could not be loaded. Install VLC with the same bitness as Python (usually 64-bit).'
}

# 5. Show how to connect the server to a model.
Write-Host 'Ready. Set your music folder in config.toml, then connect the server to your MCP client:'
Write-Host "  command:   $python"
Write-Host '  arguments: -m music_mcp.server --user <name>'
