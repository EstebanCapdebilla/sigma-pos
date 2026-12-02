@echo off
rem Pasa las ventas, el inventario, las mermas y las compras de Odoo a la base analitica,
rem y luego recalcula las proyecciones y sugerencias de compra.
rem Uso: doble clic en este archivo, o .\correr_pipeline.bat en PowerShell
rem LA PRIMERA VEZ, prueba antes sin guardar nada:  venv\Scripts\python.exe scripts\etl_sincronizador.py --simular
rem y respalda la base analitica (pg_dump en la carpeta bases\).
cd /d "%~dp0"

echo === 1 de 2: Datos desde Odoo ===
venv\Scripts\python.exe scripts\etl_sincronizador.py
if errorlevel 1 goto error

echo.
echo === 2 de 2: Proyecciones ===
venv\Scripts\python.exe scripts\proyeccion_bd.py --rapido
if errorlevel 1 goto error

echo.
echo Pipeline terminado. Ver resultados en http://127.0.0.1:8000/
pause
exit /b 0

:error
echo.
echo El pipeline se detuvo por un error. Revisa el mensaje de arriba.
pause
exit /b 1
