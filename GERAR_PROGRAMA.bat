@echo off
title Gerar FY Entrevista
cd /d "%~dp0"
echo.
echo  Antes de continuar, FECHE o FY Entrevista.
echo.
pause
if not exist ".venv\Scripts\activate.bat" (
  echo  Criando o ambiente Python pela primeira vez...
  python -m venv .venv || goto erro
  call ".venv\Scripts\activate.bat"
  python -m pip install -r requirements.txt pyinstaller || goto erro
) else (
  call ".venv\Scripts\activate.bat"
)
echo  Gerando o FY Entrevista... (1 a 3 minutos)
pyinstaller --clean --noconfirm --onefile --windowed --hidden-import pystray._win32 --collect-all selenium --name "FY Entrevista" main.py > "dist_log.txt" 2>&1
if errorlevel 1 goto erro
if exist "FY Entrevista.exe" (
  if not exist "exes_antigos" mkdir "exes_antigos"
  move /Y "FY Entrevista.exe" "exes_antigos\FY Entrevista (anterior).exe" >nul
)
copy /Y "dist\FY Entrevista.exe" "FY Entrevista.exe" >nul || goto erro
del "dist_log.txt" >nul 2>&1
echo.
echo  PRONTO! Abra o "FY Entrevista.exe".
pause
exit /b 0
:erro
echo.
echo  Deu erro. Detalhes em dist_log.txt nesta pasta.
pause
exit /b 1
