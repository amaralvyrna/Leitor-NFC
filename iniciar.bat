@echo off
setlocal
cd /d "%~dp0"
title Racha Nota

where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3) else (set PY=python)

%PY% --version >nul 2>nul
if errorlevel 1 (
  echo Python nao encontrado. Instale em https://www.python.org/downloads/ ^(marque "Add Python to PATH"^).
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Preparando o ambiente pela primeira vez...
  %PY% -m venv .venv
  if errorlevel 1 ( echo Falha ao criar o ambiente. & pause & exit /b 1 )
)

echo Verificando dependencias...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 ( echo Falha ao instalar dependencias. Verifique a internet. & pause & exit /b 1 )

rem HTTPS=1 e necessario para a camera funcionar no celular. Para desligar, troque 1 por 0.
set HTTPS=1
set PORT=8000

echo.
echo ================================================================
echo  Racha Nota rodando. NAO feche esta janela enquanto usar o app.
echo.
echo  No computador:  https://localhost:%PORT%
echo  No celular (mesmo Wi-Fi), use o endereco IPv4 abaixo:
echo      https://ENDERECO-IPV4:%PORT%
echo.
ipconfig | findstr /i "IPv4"
echo.
echo  O navegador vai avisar "conexao nao segura" (certificado proprio).
echo  Toque em Avancado e depois em Continuar. E normal.
echo ================================================================
echo.

".venv\Scripts\python.exe" app.py
pause
