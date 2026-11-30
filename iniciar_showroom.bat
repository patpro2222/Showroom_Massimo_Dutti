@echo off
REM -------------------------------------------------------------
REM  Doble clic para abrir el showroom en el navegador.
REM  Inicia un servidor local en http://localhost:8000 y mantiene
REM  renders.json sincronizado con la carpeta Renders.
REM  Cierra esta ventana (o Ctrl+C) para detenerlo.
REM -------------------------------------------------------------
cd /d "%~dp0"
python sync_renders.py --serve --open
pause
