$ErrorActionPreference = "Stop"

Set-Location $PSScriptRoot

Write-Host "== Pecetracker: Windows single-file build =="

function Assert-CommandSuccess {
    param(
        [string]$Message
    )

    if ($LASTEXITCODE -ne 0) {
        Write-Host ""
        Write-Host $Message
        exit $LASTEXITCODE
    }
}

python -c "import PyInstaller" | Out-Null
Assert-CommandSuccess "PyInstaller is not installed in the active Python environment. Run: python -m pip install -r requirements-build.txt"

python -c "import streamlit, pandas, altair, requests, pyarrow, psutil" | Out-Null
Assert-CommandSuccess "One or more application dependencies are missing. Run: python -m pip install -r requirements-build.txt"

$machine = python -c "import platform; print(platform.machine().lower())"
Assert-CommandSuccess "Could not determine the build architecture."
if ($machine -notin @("amd64", "x86_64")) {
    throw "This target requires an x86_64 build host; detected: $machine"
}

Write-Host ("Python:      " + (python --version))
Write-Host ("PyInstaller: " + (python -c "import PyInstaller; print(PyInstaller.__version__)"))
Write-Host ("Streamlit:   " + (python -c "import streamlit; print(streamlit.__version__)"))
Write-Host ""

python -m PyInstaller `
    --clean `
    --noconfirm `
    --workpath build-windows `
    --distpath dist-windows `
    Pecetracker.windows.spec

Assert-CommandSuccess "PyInstaller build failed."

$builtExe = "dist-windows\Pecetracker.exe"
$artifactName = "Pecetracker-Windows-x86_64.exe"
$artifactPath = "dist-windows\$artifactName"
if (-not (Test-Path $builtExe)) {
    throw "PyInstaller did not produce the expected $builtExe"
}
if (Test-Path $artifactPath) {
    Remove-Item -Path $artifactPath -Force
}
Move-Item -Path $builtExe -Destination $artifactPath

Write-Host ""
Write-Host "Build complete."
Write-Host ""
Write-Host "Run it with:"
Write-Host ("  ." + $artifactPath)
Write-Host "Artifact: $artifactPath (local artifact only; nothing published)"
