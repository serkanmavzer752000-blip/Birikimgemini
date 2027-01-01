# TV Kutu

HDMI ile TV'ye bağlı Windows 10 laptopu TV kutusuna çevirir. TV'de ana ekran açılır, iPhone kumanda olur.

## Kurulum
1. Zip'i laptopta kalıcı bir klasöre çıkar, örneğin `Belgeler\tvkutu`. Zip'in içinden çalıştırma.
2. Laptop TV'ye bağlı ve Wi-Fi açıkken `KUR.bat` dosyasını aç. İzin sorusuna **Evet** de.
3. iPhone kamerasını TV'deki koda tut, açılan sayfada Paylaş > **Ana Ekrana Ekle** de.
4. Ses laptoptan geliyorsa Windows'ta ses simgesinden TV'yi seç.
5. Kumandada menü > **uBlock Origin Lite** ile reklam engelleyiciyi kur.
6. `Win+R` > `netplwiz` ile Windows'un şifresiz açılmasını ayarla. Yoksa güncellemeden sonra laptop şifre ekranında kalır.

`KUR.bat` şunları yapar: Python yoksa kurar, TV Kutu'yu başlangıca ekler, yalnızca ev ağından bağlantıya izin verir ve "TV Kutu" adlı ayrı bir güç planı açar. Bu planda kapak kapanınca laptop çalışır, uyanınca şifre sormaz. Bir de ağ kartının telefondan uyandırmayı destekleyip desteklemediğine bakar.

## Ne zaman açık, ne zaman uykuda?
- **Hazır saatlerde (18:00-00:00):** Saatinde kendisi uyanır ve açık bekler. TV'yi açman yeter.
- **Bu saatlerin dışında:** TV kapanınca 3 dakika, video durunca 30 dakika sonra uyur. Oynayan film bitmeden uyumaz.
- **İstediğin an:** Menü > **Uyut**.

Saatler kumandadaki menüden değişir. Laptop prizde ve uykuda olmalı, **Kapat** dersen saatinde açılmaz. Bazı TV'ler kapalıyken de bağlı görünür, o zaman yalnızca 30 dakika kuralı çalışır.

## Sorun çıkarsa
- **Telefon bağlanmıyor:** İkisi aynı Wi-Fi'de olmalı, misafir ağı olmaz. Kumanda bir gün durduysa TV'de "Telefon bağla" kutusundaki kodu yeniden okut, laptopun adresi değişmiş olabilir.
- **Laptopun kendi ekranı karanlık:** Görüntü yalnızca TV'ye gidiyor. `Win+P` > **Yalnızca PC ekranı** seç ya da HDMI kablosunu çıkar.
- **YouTube TV görünümü açılmıyor:** YouTube kutusunu kaldırıp `youtube.com` adresini site olarak ekle.
- **Başka bir hata:** `%LOCALAPPDATA%\TVKutu\kayit.txt` dosyasında ayrıntısı yazar.
- **Güncelleme:** Yeni dosyaları aynı klasörün üstüne yaz, `KUR.bat` dosyasını yeniden aç. Siteler ve kumanda bağlantısı korunur.
- **Kaldırma:** `KALDIR.bat` dosyasını aç. Eski güç planına döner.

## Güvenlik
Kodu okutan herkes laptopu yönetebilir. Kumanda bağlantısı ev ağında şifresizdir, bu yüzden parolaları kumandadan değil laptopun klavyesinden yaz. Modemde 8765 kapısını internete açma. Yarım kalan filmlerin adı ve adresi yalnızca laptopta saklanır, menüden silinebilir.

## Geliştirme
`python -m unittest` testleri çalıştırır. `tvkutu.py` sunucu ve uyku kuralları, `tarayici.py` tarayıcı ve video, `cdp.py` tarayıcı bağlantısı, `pc.py` Windows işleri, `kurulum.py` ile `ayar.ps1` kurulumdur.
