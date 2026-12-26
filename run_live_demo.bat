@echo off
title V.I.S.O.R. Live Tactical Command Center
cd /d %~dp0
echo ========================================================
echo   Starting V.I.S.O.R. Live Tactical Command Center...
echo   Dual-Camera Edge AI Demo (120 Front + 160 Rear)
echo   Local URL: http://localhost:8080
echo ========================================================
timeout /t 1 >nul
start "" "http://localhost:8080"
python live_demo/server.py 8080
pause

