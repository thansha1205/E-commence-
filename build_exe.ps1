param(
    [string]$Python = ".venv\Scripts\python.exe"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $Python)) {
    throw "Python executable not found at '$Python'. Create the project virtual environment and install requirements first."
}

& $Python -m pip install pyinstaller
if ($LASTEXITCODE -ne 0) {
    throw "Could not install PyInstaller."
}

& $Python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --workpath build-single-5 `
    --windowed `
    --name ECommerceSalesDashboard `
    --collect-all streamlit `
    --collect-data streamlit `
    --add-data "dashboard;dashboard" `
    --add-data "src;src" `
    --add-data "data;data" `
    --add-data ".streamlit;.streamlit" `
    launcher.py

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed. Review the build output above."
}

Write-Host "Build complete: dist\ECommerceSalesDashboard.exe"
