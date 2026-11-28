@echo off
REM Video: corre el gateway con las 30 monedas y guarda las piezas en el lote A_video
REM (asi no se mezclan con el lote oficial A_quarters_reales del reporte)
cd /d %~dp0
python gateway.py config.json --lote A_video
pause
