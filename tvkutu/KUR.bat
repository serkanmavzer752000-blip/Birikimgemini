@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
title TV Kutu kurulumu
if not exist tvkutu.py (
  echo Once zip dosyasini bir klasore cikar, sonra oradaki KUR.bat dosyasini ac.
  pause
  exit /b 1
)
call :find
if not defined PY (
  echo Python bulunamadi, kuruluyor. Bu birkac dakika surebilir...
  winget install -e --id Python.Python.3.13 --source winget --scope user --accept-package-agreements --accept-source-agreements
  call :find
)
if not defined PY (
  echo python.org deneniyor...
  powershell -NoProfile -ExecutionPolicy Bypass -File python-kur.ps1
  call :find
)
if not defined PY (
  echo.
  echo Python kurulamadi. python.org adresinden kurup bu dosyayi yeniden ac.
  pause
  exit /b 1
)
"%PY%" tvkutu.py --kur
echo.
pause
exit /b 0

:find
set "PY="
for /f "delims=" %%P in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do call :try "%%P"
if defined PY exit /b 0
for /f "delims=" %%D in ('dir /b /ad "%LOCALAPPDATA%\Programs\Python\Python3*" 2^>nul') do call :try "%LOCALAPPDATA%\Programs\Python\%%D\python.exe"
exit /b 0

:try
if not exist "%~dp1pythonw.exe" exit /b 0
"%~1" -c "import sys;sys.exit(sys.version_info[:2] in [(3,i) for i in range(9)])" && set "PY=%~1"
exit /b 0
