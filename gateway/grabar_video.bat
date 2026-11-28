@echo off
REM Video: corre el gateway con las 30 monedas en un lote nuevo llamado video_MMDD_HHMM
REM (cada take queda separado y no se mezcla con el lote oficial quarters_reales del reporte)
cd /d %~dp0
python gateway.py config.json --video
pause
