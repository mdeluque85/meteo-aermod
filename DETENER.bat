@echo off
cd /d "%~dp0"
echo Deteniendo meteo-aermod (si hay un proyecto corriendo, se retoma al volver a iniciar)...
docker compose stop
timeout /t 5 >nul
