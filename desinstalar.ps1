# Desinstala o FY Entrevista: tira atalhos e o "abrir com o Windows".
# Os DADOS (planilha, relatórios, login do WhatsApp) só são apagados se você confirmar.
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'Continue'
$destino = Join-Path $env:LOCALAPPDATA 'FY Entrevista'

Get-Process -Name 'FY Entrevista' -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2
Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'FY Entrevista' -ErrorAction SilentlyContinue
foreach ($pasta in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
    Remove-Item (Join-Path $pasta 'FY Entrevista.lnk') -ErrorAction SilentlyContinue
}
Remove-Item (Join-Path $destino 'FY Entrevista.exe') -ErrorAction SilentlyContinue
Write-Host ''
Write-Host '  Programa removido (atalhos e início com o Windows).'
Write-Host "  Seus dados continuam em: $destino"
$r = Read-Host '  Apagar TAMBÉM a planilha, relatórios e login do WhatsApp? Isso não tem volta. (digite APAGAR para confirmar)'
if ($r -eq 'APAGAR') {
    Remove-Item $destino -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host '  Dados apagados.'
} else {
    Write-Host '  Dados mantidos.'
}
