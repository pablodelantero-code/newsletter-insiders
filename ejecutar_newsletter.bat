@echo off
cd /d "%~dp0"
if not defined PYTHON_EXE set "PYTHON_EXE=python"
echo. >> log_ejecuciones.txt
echo ===== Ejecucion: %date% %time% ===== >> log_ejecuciones.txt
"%PYTHON_EXE%" generar_newsletter_semanal.py >> log_ejecuciones.txt 2>&1
