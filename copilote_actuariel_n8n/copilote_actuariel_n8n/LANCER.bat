@echo off
title Copilote Actuariel

echo ============================================
echo   Copilote Actuariel - Demarrage
echo ============================================
echo.

REM Verifier que le venv existe
if not exist "..\venv\Scripts\python.exe" (
    echo ERREUR : venv introuvable.
    echo Chemin attendu : copilote_actuariel_n8n\venv\Scripts\python.exe
    pause
    exit /b 1
)

echo [1/2] Lancement de l'API FastAPI sur le port 8000...
start "API Copilote (port 8000)" cmd /k "..\venv\Scripts\python.exe -m uvicorn 1_api\api_agents:app --host 0.0.0.0 --port 8000"

echo Attente demarrage API (5 secondes)...
timeout /t 5 /nobreak >nul

echo [2/2] Lancement de n8n sur le port 5678...
start "n8n (port 5678)" cmd /k "npx n8n"

echo.
echo ============================================
echo   Tout est lance !
echo.
echo   API    : http://localhost:8000/docs
echo   Sante  : http://localhost:8000/orchestrer/sante
echo   n8n    : http://localhost:5678
echo ============================================
echo.
echo Attente que n8n soit pret (15 secondes)...
timeout /t 15 /nobreak >nul

start "" "http://localhost:5678"
start "" "http://localhost:8000/docs"
