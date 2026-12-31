# TV Kutu

HDMI ile TV'ye bağlı Windows 10 laptopu TV kutusuna çevirir. TV'de ana ekran açılır, iPhone kumanda olur.

## Kurulum
1. Bu klasörü laptopta kalıcı bir yere koy, örneğin `Belgeler\tvkutu`.
2. `KUR.bat` dosyasını aç. Python yoksa kurar ve programı Windows başlangıcına ekler.
3. Güvenlik duvarı sorarsa **Özel ağlar** için izin ver.
4. iPhone kamerasını TV'deki koda tut, açılan sayfada Paylaş > **Ana Ekrana Ekle** de.
5. Kumandada menü > **uBlock Origin Lite** ile reklam engelleyiciyi kur.

## Kendiliğinden uyanma
Kumandada menü > **Her gün kendiliğinden uyansın** bölümünden saat seç. Laptop prize takılı ve **uykuda** olmalı, tamamen kapalıyken uyanmaz. Uyanınca 4 saat bekler. Kullanılıp ana ekranda bırakılırsa 30 dakikada, film açık kalırsa 4 saatte kendisi uyur.

## Sorun çıkarsa
- **Uyanınca şifre soruyor:** Ayarlar > Hesaplar > Oturum açma seçenekleri > Oturum açmayı gerektir: Hiçbir zaman.
- **Telefon bağlanmıyor:** İkisi aynı Wi-Fi'de olmalı. Windows'ta ağ profili "Özel" olmalı.
- **Kumanda bir gün çalışmadı:** Laptopun adresi değişmiş olabilir. "Telefon bağla" kutusundaki kodu yeniden okut ya da modemde laptopa sabit IP ver.
- **YouTube TV görünümü açılmıyor:** YouTube kutusunu kaldırıp `youtube.com` adresini site olarak ekle.
- **Kaldırmak için:** `Win+R` > `shell:startup` içindeki "TV Kutu" kısayolunu ve bu klasörü sil. Ayarlar `%LOCALAPPDATA%\TVKutu` içindedir.

## Güvenlik
Kodu okutan herkes laptopu yönetebilir. Bağlantı ev ağında şifresizdir, bu yüzden kumandadan parola yazma. Modemde 8765 kapısını internete açma.
