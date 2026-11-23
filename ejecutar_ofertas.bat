@echo off
cd /d "C:\Users\jlcue\Desktop\Gestor\gestor-solicitudes"
if not exist logs mkdir logs
"C:\Users\jlcue\Desktop\Gestor\gestor-solicitudes\venv\Scripts\python.exe" manage.py procesar_ofertas >> logs\procesar_ofertas.log 2>&1
