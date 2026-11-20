@echo off
chcp 65001 >nul
title meteo-aermod - Seruans
cd /d "%~dp0"
echo.
echo  ==========================================================
echo   meteo-aermod  -  Meteorologia para AERMOD (Seruans)
echo  ==========================================================
echo.
docker info >nul 2>&1
if errorlevel 1 (
  echo  Docker Desktop no esta abierto. Abrelo, espera a que diga
  echo  "Engine running" y vuelve a dar doble clic en INICIAR.bat
  echo.
  pause
  exit /b 1
)
docker image inspect meteo-aermod:1.0 >nul 2>&1
if errorlevel 1 (
  echo  Primera vez: se va a instalar WRF, WPS, MMIF y AERMET.
  echo  Esto tarda entre 1 y 2 horas. No cierres esta ventana.
  echo.
)
docker compose up -d --build
if errorlevel 1 (
  echo  No se pudo iniciar. Revisa los mensajes de arriba.
  pause
  exit /b 1
)
echo  Abriendo la app en el navegador...
timeout /t 5 >nul
start "" http://localhost:8501
echo.
echo  La app queda corriendo aunque cierres esta ventana.
echo  Para apagarla usa DETENER.bat
timeout /t 10 >nul
