@echo off
chcp 65001 >nul
cd /d "%~dp0"
python sii_resoluciones.py --monitor
echo.
echo (La app ha terminado. Pulsa una tecla para cerrar.)
pause >nul
