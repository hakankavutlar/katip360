@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    py -m venv .venv
    if errorlevel 1 goto fail
)
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto fail
.venv\Scripts\python.exe configure.py
if errorlevel 1 goto fail
.venv\Scripts\python.exe manage.py migrate
if errorlevel 1 goto fail
.venv\Scripts\python.exe manage.py ilk_kurulum
if errorlevel 1 goto fail
echo Kurulum tamamlandi. baslat.bat dosyasini acin.
pause
exit /b 0
:fail
echo Kurulum tamamlanamadi. Ustteki hatayi kontrol edin.
pause
exit /b 1
