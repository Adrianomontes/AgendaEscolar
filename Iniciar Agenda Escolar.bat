@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo.
echo  Agenda Escolar — iniciando...
echo.

if not exist ".venv\Scripts\python.exe" (
  echo  Criando ambiente virtual pela primeira vez...
  python -m venv .venv
  call ".venv\Scripts\activate.bat"
  pip install -r requirements.txt
) else (
  call ".venv\Scripts\activate.bat"
)

start "" "http://127.0.0.1:5001"
python run.py

pause
