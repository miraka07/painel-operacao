@echo off
cd /d "%~dp0"
python painel.py abrir %*
if errorlevel 1 pause
