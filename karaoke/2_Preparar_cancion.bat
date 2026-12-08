@echo off
setlocal
cd /d "%~dp0"
title Preparar cancion para el Karaoke
if "%~1"=="" goto :ayuda
if not exist "entorno\Scripts\python.exe" goto :noinst

echo.
echo Cancion: %~nx1
set "IDIOMA="
set /p IDIOMA=Idioma de la cancion (es, en, ca, fr...) [es]: 
if "%IDIOMA%"=="" set "IDIOMA=es"
echo.
"entorno\Scripts\python.exe" preparar_cancion.py "%~1" --idioma %IDIOMA%
echo.
echo Cuando ponga Listo, el archivo .voz esta junto al mp3.
echo En la app: Karaoke, Anadir cancion.
pause
exit /b 0

:ayuda
echo.
echo Arrastra un mp3 encima de este archivo, no lo abras con doble clic.
pause
exit /b 1

:noinst
echo.
echo Falta instalar. Abre primero 1_Instalar_Karaoke.
pause
exit /b 1
