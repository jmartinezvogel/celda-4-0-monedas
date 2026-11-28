@echo off
REM Arranca el gateway con las mediciones REALES de la Cognex (lote A)
cd /d %~dp0
python gateway.py config.json
pause
