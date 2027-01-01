"""KUR.bat ve KALDIR.bat'ın yaptığı işler (yalnızca Windows)."""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SHORTCUT = ("$p=Join-Path ([Environment]::GetFolderPath('Startup')) 'TV Kutu.lnk';"
            "if($env:KUTU_KALDIR){Remove-Item $p -ErrorAction SilentlyContinue}else{"
            "$l=(New-Object -ComObject WScript.Shell).CreateShortcut($p);"
            "$l.TargetPath=$env:KUTU_PY;$l.Arguments='\"'+$env:KUTU_APP+'\"';"
            "$l.WorkingDirectory=$env:KUTU_DIR;$l.Save()}")
# Kapıyı hâlâ tutan eski sürümü durdurur; başka bir programsa dokunmaz
STOP_OLD = ("Get-NetTCPConnection -LocalPort $env:KUTU_PORT -State Listen -ErrorAction SilentlyContinue|"
            "ForEach-Object{Get-CimInstance Win32_Process -Filter \"ProcessId=$($_.OwningProcess)\"}|"
            "Where-Object{$_.CommandLine -like '*tvkutu.py*'}|ForEach-Object{Stop-Process -Id $_.ProcessId -Force}")
ADMIN = ("$a='-NoProfile -ExecutionPolicy Bypass -File \"{0}\" -Pythonw \"{1}\" -Veri \"{2}\" -Kapi {3}' "
         "-f $env:KUTU_PS,$env:KUTU_PY,$env:KUTU_VERI,$env:KUTU_PORT;"
         "if($env:KUTU_KALDIR){$a+=' -Kaldir'};"
         "$p=Start-Process powershell -Verb RunAs -ArgumentList $a -Wait -PassThru;exit $p.ExitCode")


def run(remove, data, quit_running, port):
    os.makedirs(data, exist_ok=True)
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    env = dict(os.environ, KUTU_PY=pythonw, KUTU_APP=os.path.join(HERE, "tvkutu.py"), KUTU_DIR=HERE,
               KUTU_PS=os.path.join(HERE, "ayar.ps1"), KUTU_VERI=data, KUTU_PORT=str(port),
               KUTU_KALDIR="1" if remove else "")

    def ps(code):
        return subprocess.run(["powershell", "-NoProfile", "-Command", code], env=env).returncode

    if quit_running():
        time.sleep(6)
    ps(STOP_OLD)
    if ps(SHORTCUT):
        print("Windows başlangıcı ayarlanamadı.")
        return 1
    print("Windows şimdi izin isteyecek. Ayarların yapılması için Evet de.")
    if ps(ADMIN):
        print("Windows ayarları tamamlanmadı. Program yine çalışır; README'deki elle ayarlara bak.")
    if remove:
        print("Kaldırıldı. Siteler ve oturumlar şurada duruyor, istersen sil:\n" + data)
    else:
        subprocess.Popen([pythonw, env["KUTU_APP"]], cwd=HERE, close_fds=True)
        print("Hazır. TV'de ana ekran açılıyor.")
    return 0
