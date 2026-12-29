$ErrorActionPreference = "Stop"

Write-Host "Gerando executável LeitorPartituras (--onedir)..." -ForegroundColor Cyan

.\.venv\Scripts\pyinstaller.exe `
    --noconfirm `
    --clean `
    --windowed `
    --onedir `
    --name "LeitorPartituras" `
    --collect-all "librosa" `
    --collect-all "soundfile" `
    --collect-data "lazy_loader" `
    --hidden-import "scipy.special._cdflib" `
    app.py

if ($LASTEXITCODE -ne 0) {
    Write-Error "Falha no PyInstaller (código $LASTEXITCODE)."
    exit $LASTEXITCODE
}

Write-Host "Concluído! Executável em: dist\LeitorPartituras\LeitorPartituras.exe" -ForegroundColor Green
