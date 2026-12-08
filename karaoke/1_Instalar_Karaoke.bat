@echo off
setlocal
cd /d "%~dp0"
title Instalar Karaoke de Voz Furiosa
echo.
echo === Instalacion del Karaoke de Voz Furiosa ===
echo Se hace una sola vez. Tarda un buen rato y descarga varios GB.
echo No cierres esta ventana hasta que ponga Listo.
echo.

if exist "entorno\Scripts\python.exe" goto :libs

set "PYEXE="
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PYEXE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if defined PYEXE goto :venv
py -3.12 --version >nul 2>nul
if not errorlevel 1 goto :venv_py

echo [1/4] Instalando Python 3.12...
winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PYEXE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if defined PYEXE goto :venv
echo.
echo No he podido instalar Python solo.
echo Instalalo a mano desde python.org, version 3.12, marcando Add Python to PATH.
echo Luego vuelve a abrir este archivo.
pause
exit /b 1

:venv
echo [2/4] Creando el entorno...
"%PYEXE%" -m venv entorno
goto :chk

:venv_py
echo [2/4] Creando el entorno...
py -3.12 -m venv entorno

:chk
if exist "entorno\Scripts\python.exe" goto :libs
echo No se pudo crear el entorno. Copia el texto de arriba y envialo.
pause
exit /b 1

:libs
echo [3/4] Comprobando ffmpeg...
where ffmpeg >nul 2>nul
if errorlevel 1 winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements

echo [4/4] Instalando las librerias, paciencia...
"entorno\Scripts\python.exe" -m pip install --upgrade pip
"entorno\Scripts\python.exe" -m pip install demucs librosa soundfile faster-whisper
if errorlevel 1 goto :fallo

echo.
"entorno\Scripts\python.exe" preparar_cancion.py --comprobar
echo.
echo Si arriba dice que falta ffmpeg, es normal en esta ventana: se acaba de instalar.
echo Cierrala y listo.
echo.
echo LISTO. A partir de ahora arrastra un mp3 sobre 2_Preparar_cancion.
pause
exit /b 0

:fallo
echo.
echo Algo fallo al instalar. Copia el texto de arriba y envialo.
pause
exit /b 1
