# Build ScreenTune.exe (Windows, PowerShell)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "1/3  Generating icon..." -ForegroundColor Cyan
python tools\make_icon.py

Write-Host "2/3  Building exe (PyInstaller)..." -ForegroundColor Cyan
python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name ScreenTune `
    --icon "assets\icon.ico" `
    --add-data "assets\icon.ico;assets" `
    --add-data "assets\easter_egg.png;assets" `
    --add-data "assets\easter_egg_click.png;assets" `
    --add-data "assets\preview;assets\preview" `
    --exclude-module numpy `
    --version-file "version_info.txt" `
    run.py

Write-Host "3/3  Copying to project root..." -ForegroundColor Cyan
Copy-Item "dist\ScreenTune.exe" "releases\ScreenTune.exe" -Force

$size = [math]::Round((Get-Item "ScreenTune.exe").Length / 1MB, 1)
Write-Host "Done: $PSScriptRoot\ScreenTune.exe ($size MB)" -ForegroundColor Green
exit 0
