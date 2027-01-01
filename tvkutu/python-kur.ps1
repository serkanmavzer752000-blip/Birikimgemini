# winget olmayan Windows 10'da Python'u resmi siteden kurar. KUR.bat çağırır.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # ilerleme çubuğu indirmeyi çok yavaşlatır
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$tur = if ([Environment]::Is64BitOperatingSystem) { '-amd64' } else { '' }
$dosya = Join-Path $env:TEMP 'tvkutu-python.exe'
try {
    Invoke-WebRequest "https://www.python.org/ftp/python/3.13.1/python-3.13.1$tur.exe" -OutFile $dosya -UseBasicParsing
    $imza = Get-AuthenticodeSignature $dosya
    if ($imza.Status -ne 'Valid' -or $imza.SignerCertificate.Subject -notlike '*Python Software Foundation*') {
        throw 'İndirilen dosyanın imzası doğrulanamadı'
    }
    $p = Start-Process $dosya -ArgumentList '/passive InstallAllUsers=0 Include_launcher=0 Include_test=0' -Wait -PassThru
    exit $p.ExitCode
} catch {
    Write-Host "Python indirilemedi: $($_.Exception.Message)"
    exit 1
} finally {
    Remove-Item $dosya -ErrorAction SilentlyContinue
}
