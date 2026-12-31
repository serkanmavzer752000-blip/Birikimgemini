@echo off
setlocal
cd /d "%~dp0"
title TV Kutu kurulumu
call :find
if not defined PY (
  echo Python bulunamadi, kuruluyor. Bu birkac dakika surebilir...
  winget install -e --id Python.Python.3.13 --scope user --accept-package-agreements --accept-source-agreements
  call :find
)
if not defined PY (
  echo.
  echo Python kurulamadi. python.org adresinden kurup bu dosyayi yeniden ac.
  pause
  exit /b 1
)
"%PY%" tvkutu.py --kur
if errorlevel 1 (
  echo Baslangica eklenemedi. Yukaridaki hataya bak.
  pause
  exit /b 1
)
for %%I in ("%PY%") do start "" "%%~dpIpythonw.exe" "%~dp0tvkutu.py"
echo.
echo Hazir. Guvenlik duvari sorarsa "Ozel aglar" icin izin ver.
pause
exit /b 0

:find
set "PY="
for /f "delims=" %%P in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%P"
if defined PY exit /b 0
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%D\pythonw.exe" set "PY=%%D\python.exe"
exit /b 0
