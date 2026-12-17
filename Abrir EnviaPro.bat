@echo off
rem Abre EnviaPro desde el codigo fuente (sin compilar). Para el instalador: build_windows.ps1
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Falta el entorno .venv: siga los pasos de README.md, apartado Desarrollo.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "src\main.py"
