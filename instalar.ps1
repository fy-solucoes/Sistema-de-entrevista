# Instalador do FY Entrevista (não precisa de administrador).
# Instala em %LOCALAPPDATA%\FY Entrevista, cria atalhos e (opcional) abre junto com o Windows.
# Rodar de novo = ATUALIZAR: troca o programa e mantém planilha, configurações, textos e login do WhatsApp.
param([switch]$SemPerguntas, [string]$Destino = '', [switch]$SoCopiar)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'
$origem  = Split-Path -Parent $MyInvocation.MyCommand.Path
$destino = if ($Destino) { $Destino } else { Join-Path $env:LOCALAPPDATA 'FY Entrevista' }
$exe     = Join-Path $destino 'FY Entrevista.exe'

Write-Host ''
Write-Host '  ===========================================' -ForegroundColor DarkYellow
Write-Host '    FY Soluções - instalando o FY Entrevista' -ForegroundColor DarkYellow
Write-Host '  ===========================================' -ForegroundColor DarkYellow
Write-Host ''

if (-not (Test-Path (Join-Path $origem 'FY Entrevista.exe'))) {
    Write-Host '  Não achei o "FY Entrevista.exe" ao lado deste instalador.' -ForegroundColor Red
    exit 1
}

# 1) Chrome é obrigatório (o WhatsApp Web roda nele)
$chrome = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
            "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
            "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $chrome) {
    Write-Host '  ATENÇÃO: o Google Chrome não está instalado neste PC.' -ForegroundColor Yellow
    Write-Host '  Instale em google.com/chrome antes de usar o FY Entrevista.' -ForegroundColor Yellow
    Write-Host ''
}

# 2) Fecha o programa se estiver aberto (senão não dá para trocar o .exe)
$aberto = if ($SoCopiar) { $null } else { Get-Process -Name 'FY Entrevista' -ErrorAction SilentlyContinue }
if ($aberto) {
    Write-Host '  Fechando o FY Entrevista que está aberto...'
    $aberto | Stop-Process -Force
    Start-Sleep -Seconds 3
}

# 3) Copia o programa (dados existentes NÃO são apagados)
New-Item -ItemType Directory -Force -Path $destino | Out-Null
$novo = -not (Test-Path (Join-Path $destino 'candidatos'))
Copy-Item (Join-Path $origem 'FY Entrevista.exe') $exe -Force
foreach ($f in 'LEIAME.md', 'GUIA_PARA_IA.md', 'MODELO_ENVIOS.xlsx') {
    if (Test-Path (Join-Path $origem $f)) { Copy-Item (Join-Path $origem $f) (Join-Path $destino $f) -Force }
}
# textos: só copia se ainda não existir (não apaga o que você editou)
$textosOrigem = Join-Path $origem 'textos'
if (Test-Path $textosOrigem) {
    New-Item -ItemType Directory -Force -Path (Join-Path $destino 'textos') | Out-Null
    Get-ChildItem $textosOrigem -File | ForEach-Object {
        $alvo = Join-Path (Join-Path $destino 'textos') $_.Name
        if (-not (Test-Path $alvo)) { Copy-Item $_.FullName $alvo }
    }
}
Write-Host "  Programa instalado em: $destino"

if ($SoCopiar) { Write-Host '  (teste: só copiei os arquivos)'; exit 0 }

# 4) Atalhos (Área de Trabalho e Menu Iniciar)
$shell = New-Object -ComObject WScript.Shell
foreach ($pasta in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
    $lnk = $shell.CreateShortcut((Join-Path $pasta 'FY Entrevista.lnk'))
    $lnk.TargetPath = $exe
    $lnk.WorkingDirectory = $destino
    $lnk.Description = 'FY Soluções - Convites de entrevista'
    $lnk.Save()
}
Write-Host '  Atalhos criados na Área de Trabalho e no Menu Iniciar.'

# 5) Abrir junto com o Windows
$responder = 'S'
if (-not $SemPerguntas) {
    $responder = Read-Host '  Abrir o FY Entrevista sozinho quando o computador ligar? (S/N) [S]'
    if ([string]::IsNullOrWhiteSpace($responder)) { $responder = 'S' }
}
$run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
if ($responder -match '^[sS]') {
    Set-ItemProperty -Path $run -Name 'FY Entrevista' -Value ('"' + $exe + '" --minimizado')
    Write-Host '  Vai abrir sozinho quando o computador ligar (fica perto do relógio).'
} else {
    Remove-ItemProperty -Path $run -Name 'FY Entrevista' -ErrorAction SilentlyContinue
}

Write-Host ''
if ($novo) {
    Write-Host '  PRONTO! Na primeira vez: aba Envio -> Conectar todos -> leia o QR Code com o celular.' -ForegroundColor Green
    Write-Host '  Tem um backup de outro PC? Configurações -> Restaurar backup.' -ForegroundColor Green
} else {
    Write-Host '  PRONTO! Programa atualizado. Planilha, configurações e login do WhatsApp foram mantidos.' -ForegroundColor Green
}
Write-Host ''
Start-Process -FilePath $exe -WorkingDirectory $destino
