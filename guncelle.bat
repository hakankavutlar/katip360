@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe goto fail
if not exist local_config.json goto fail
.venv\Scripts\python.exe manage.py check
if errorlevel 1 goto fail
.venv\Scripts\python.exe manage.py migrate
if errorlevel 1 goto fail
echo Guncelleme tamamlandi. baslat.bat dosyasini calistirin.
pause
exit /b 0
:fail
echo Guncelleme basarisiz. Yukaridaki hata mesajini kontrol edin.
pause
exit /b 1
