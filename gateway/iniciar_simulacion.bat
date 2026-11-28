@echo off
REM Prueba de estres de la IA: Cognex VIRTUAL con deriva (lote B). Abre 2 ventanas.
cd /d %~dp0
start "Cognex virtual" python simulador_cognex.py --puerto-telnet 2323 --puerto-gw 3000
timeout /t 2 >nul
python gateway.py config_simulacion.json
pause
