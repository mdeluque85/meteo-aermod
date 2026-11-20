#!/bin/bash
# Lanzador para Linux o macOS (equivalente a INICIAR.bat)
cd "$(dirname "$0")"
docker info >/dev/null 2>&1 || { echo "Docker no está corriendo."; exit 1; }
docker compose up -d --build && sleep 5
( xdg-open http://localhost:8501 || open http://localhost:8501 ) >/dev/null 2>&1 &
echo "App en http://localhost:8501"
