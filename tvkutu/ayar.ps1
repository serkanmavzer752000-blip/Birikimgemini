# TV Kutu'nun yönetici izni isteyen Windows ayarları. KUR.bat ve KALDIR.bat çağırır.
param([string]$Pythonw, [string]$Veri, [int]$Kapi, [switch]$Kaldir)

$plan = 'b7e6f2a4-5c1d-4e8b-9a37-2f6d10c8e5b1'
$eski = Join-Path $Veri 'eski-guc-plani.txt'
$hata = 0

function Adim($ad, [scriptblock]$is) {
    try { & $is; Write-Host "  Tamam   $ad" }
    catch { $script:hata = 1; Write-Host "  Olmadı  $ad ($($_.Exception.Message))" }
}
function Guc {
    $c = powercfg @args 2>&1
    if ($LASTEXITCODE) { throw "powercfg $($args[0]): $c" }
    $c
}

if ($Kaldir) {
    Write-Host "TV Kutu ayarları geri alınıyor"
    Adim 'Güvenlik duvarı izni' { Get-NetFirewallRule -DisplayName 'TV Kutu' -ErrorAction SilentlyContinue | Remove-NetFirewallRule }
    Adim 'Güç planı' {
        if (Test-Path $eski) { Guc /setactive (Get-Content $eski).Trim() | Out-Null }
        if ((powercfg /list) -match $plan) { Guc /delete $plan | Out-Null }
    }
    Start-Sleep 3
    exit $hata
}

Write-Host "TV Kutu için Windows ayarlanıyor"

Adim 'Telefon bağlanabilsin (yalnızca ev ağından)' {
    Get-NetFirewallRule -DisplayName 'TV Kutu' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    New-NetFirewallRule -DisplayName 'TV Kutu' -Direction Inbound -Action Allow -Protocol TCP `
        -LocalPort $Kapi -Program $Pythonw -RemoteAddress LocalSubnet -Profile Any -ErrorAction Stop | Out-Null
}

# Kendi güç planını kullanır, böylece eski planın hiç değişmez
Adim 'Kapak kapalı çalışsın, saatinde uyanabilsin, uyanınca şifre sormasın' {
    $simdi = [regex]::Match((Guc /getactivescheme), '[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}').Value
    if ($simdi -ne $plan) { Set-Content $eski $simdi }
    if (-not ((powercfg /list) -match $plan)) { Guc /duplicatescheme $simdi $plan | Out-Null }
    Guc /changename $plan 'TV Kutu' | Out-Null
    $ayarlar = @(
        @('SUB_BUTTONS', 'LIDACTION', 0),        # kapak: hiçbir şey yapma
        @('SUB_SLEEP', 'STANDBYIDLE', 0),        # uykuya TV Kutu karar verir
        @('SUB_SLEEP', 'HIBERNATEIDLE', 0),      # hazırda beklemeden saatinde uyanamaz
        @('SUB_SLEEP', 'RTCWAKE', 1),            # uyandırma zamanlayıcıları açık
        @('SUB_NONE', 'CONSOLELOCK', 0)          # uyanınca şifre sorma
    )
    foreach ($a in $ayarlar) {
        # Bazı laptoplarda bir ayar bulunmayabilir, diğerlerini engellemesin
        try { Guc /setacvalueindex $plan $a[0] $a[1] $a[2] | Out-Null }
        catch { Write-Host "          atlandı: $($a[1])" }
    }
    Guc /setactive $plan | Out-Null
}

Adim 'Telefondan uyandırma denetimi' {
    $sonuc = @{ ok = $false; mac = ''; tur = '' }
    $kart = Get-NetAdapter -Physical | Where-Object Status -eq 'Up' |
        Sort-Object { $_.PhysicalMediaType -ne '802.3' } | Select-Object -First 1
    if ($kart) {
        $sonuc.mac = $kart.MacAddress -replace '-', ':'
        $sonuc.tur = if ($kart.PhysicalMediaType -eq '802.3') { 'kablo' } else { 'wifi' }
        try {
            $g = Get-NetAdapterPowerManagement -Name $kart.Name -ErrorAction Stop
            if ("$($g.WakeOnMagicPacket)" -ne 'Unsupported') {
                Set-NetAdapterPowerManagement -Name $kart.Name -WakeOnMagicPacket Enabled -ErrorAction Stop
                if ("$($g.WakeOnPattern)" -eq 'Enabled') {
                    Set-NetAdapterPowerManagement -Name $kart.Name -WakeOnPattern Disabled -ErrorAction SilentlyContinue
                }
                powercfg /deviceenablewake "$($kart.InterfaceDescription)" 2>&1 | Out-Null
                $sonuc.ok = @(powercfg /devicequery wake_armed) -contains $kart.InterfaceDescription
            }
        } catch { Write-Host "          kart yanıtı: $($_.Exception.Message)" }
    }
    $sonuc | ConvertTo-Json | Set-Content (Join-Path $Veri 'uyandirma.json') -Encoding UTF8
    Write-Host $(if ($sonuc.ok) { '          Bu laptop telefondan uyandırılabilir.' } else { '          Bu kart telefondan uyandırmayı desteklemiyor.' })
}

Start-Sleep 4
exit $hata
