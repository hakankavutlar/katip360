@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe goto fail
if not exist local_config.json goto fail
.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
pause
exit /b
:fail
echo Once kurulum.bat dosyasini calistirin.
pause
exit /b 1
