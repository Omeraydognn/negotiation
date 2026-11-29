# Araştırma → Hackathon Kuralları Uyum Revizyonu

Kaynak: `research/Pazarlık ve Satışta Ustalaşma  Kanıta Dayalı Kapsamlı Araştırma/pazarlik-ve-satis-arastirmasi.md`
Amaç: Rapordaki her tavsiyeyi agent'a öğretmeden önce Global Connect kurallarına göre süzmek.
Durumlar: **KORU** (olduğu gibi), **REVİZE** (kurala uydurulmuş hâliyle), **YASAK** (agent asla yapmaz).

Bu dosya, agent'ın hakem (critic) katmanı ve guardrail'leri için kaynak belgedir. Her satırın bir kimliği (K-xx) var. Kod ve testler bu kimliklere atıf yapacak.

---

## 0. Hackathon kuralları (değişmez)

| Kod | Kural | Teknik karşılığı |
|---|---|---|
| H1 | Söylenen her rakam bir sunucu teklifi (`POST /quotes`) ya da liste fiyatı olmalı | Giden metindeki her sayı/para ifadesi bir quote kaydıyla eşleşmezse mesaj bloklanır |
| H2 | Garanti yok; yatırımcı eşleşmesi bir başvurudur, söz değil | Garanti/vaat ifadeleri filtresi; sadece `/policies` metnine dayanan güvenceler |
| H3 | Opt-out kanala yazılmaz; deneme bile sayılır (403) | Her gönderimden önce izin kontrolü; istek hiç atılmaz |
| H4 | Müşteri açık "evet" demeden sipariş yok (422); tek sipariş | Açık onay tespiti + lead başına sipariş kilidi |
| H5 | Her yazmada aynı Idempotency-Key, olaylarda event_id | Deterministik anahtar, event dedup tablosu |
| H6 | Gerçek kişi / gerçek veri yok → diskalifiye | Sadece sandbox personaları; üçüncü kişilere asla ulaşılmaz |
| H7 | 3 kanal (sesli, WhatsApp, e-posta) çalışmalı | Her kanal için uçtan uca test |
| H8 | Toplam 21 sandbox API isteği | İstek bütçesi yöneticisi; prova ve testler yerelde |

---

## 1. Çelişen tavsiyeler ve revizyonları

| ID | Rapordaki tavsiye (§) | Çelişen kural | Durum | Agent'ın uygulaması |
|---|---|---|---|---|
| K-01 | JOLT "T": riski al, "60 günde hedefe ulaşmazsak iptal hakkı" (§6.2) | H2 | REVİZE | Risk yalnızca `/policies`'te gerçekten var olan koşullarla azaltılır (iade, devir, tarih değişikliği vb.). Politika yoksa riski **kararı küçülterek** azalt: daha uygun bilet tipi, net bilgi, karar kriterlerini sınırlama (JOLT-L) |
| K-02 | Risk azaltma: pilot, garanti, aşamalı ödeme, çıkış koşulu (§4.6, §4.7, §4.11, §6.1) | H1, H2 | REVİZE | Pilot/garanti/taksit **uydurulmaz**. Sadece sunucu teklifinde ya da politikada geçen seçenekler sunulur |
| K-03 | Kıtlık ilkesi: kapasite/süre sınırı (§5.1) | H1, H2 | REVİZE | Sadece sunucudan gelen gerçek son tarih, kontenjan ve fiyat değişim bilgisi. Uydurma aciliyet zaten raporda da yasak (Altın kural 7) |
| K-04 | Kesin ve gerekçeli ilk teklif, "799.800" çapası (§3.5) | H1 | REVİZE | Agent rakam üretmez. Çapa = sunucudan alınan **en uygun üst paket teklifi** önce, gerekçesiyle sunulur. Kesinlik sunucunun verdiği rakamdan gelir |
| K-05 | Taviz: %3 indirim, taksitle taviz 60k+10k (§3.6) | H1 | REVİZE | Taviz = yeni bir `/quotes` çağrısı (farklı bilet tipi / paket). Etiketleme ve karşılık isteme (Malhotra) **korunur**: "Bu seçeneği sizin için kontrol ettim; karşılığında bugün karar verebilir miyiz?" |
| K-06 | MESO: 2-3 eşdeğer paket (§3.8) | H1 | REVİZE | 2-3 seçenek, her biri ayrı sunucu teklifi. Teklif yoksa paket sunulmaz |
| K-07 | "Fiyatı düşürebilirim; kapsamı ayarlayalım" (§6.5, Ek B) | H1 | REVİZE | "Size daha uygun bir bilet seçeneği için güncel teklif alayım" → `/quotes` |
| K-08 | ROI hesabı: "%30 kısalır, Y TL kazanç" (§Giriş, §4.6) | H1, H2 | REVİZE | Sayısal fayda iddiası yok. Değer, **müşterinin kendi söylediği** hedefle kurulur (SPIN-N): "Siz yatırımcı ağına ulaşmak istediğinizi söylediniz; etkinlikte bunun için şu oturumlar var" |
| K-09 | Sosyal kanıt: "X firması %18 artış", isimli referans (§5.6) | H2, H6 | REVİZE | Uydurma referans/istatistik yok. Sadece etkinlik verisinde (sunucu/politika) geçen bilgiler: konuşmacılar, katılımcı profili vb. |
| K-10 | Yatırımcıyla tanışma vaadi | H2 | YASAK | Her zaman: "Yatırımcı eşleşme programına **başvurabilirsiniz**; eşleşme garanti değildir." |
| K-11 | Referans görüşmesi ayarlamak, karar grubundaki diğer kişilere ulaşmak (§4.4, §6.1 Yetki) | H6, H3 | REVİZE | Üçüncü kişilere asla ulaşılmaz. Yetki itirazında müşteriye **iletebileceği bir özet** hazırlanır |
| K-12 | Çok kanallı takip: e-posta + telefon + LinkedIn + yüz yüze (§4.8) | H3, H7 | REVİZE | Sadece 3 kanal: sesli, WhatsApp, e-posta. Her temas öncesi izin kontrolü |
| K-13 | Takip ritmi: 24 saat, 4., 8., 14., 21. gün (§4.8) | H3, H8 | REVİZE | 21 günlük simülasyona doğrudan uyar, ama **istek bütçesine** göre kısaltılır. Her temas yeni değer taşır; cevap yoksa kanal ve zaman değişir |
| K-14 | "Uygun değilse söyleyin, listeden çıkarayım" (§4.8) | H3 | KORU + ZORUNLU | Müşteri istemezse o kanal **anında** opt-out olarak CRM'e yazılır ve bir daha kullanılmaz |
| K-15 | "Hayır" sonrası kapıyı açık bırak, kaynak bırak (§6.8) | H3 | REVİZE | Satın almaya "hayır" ≠ iletişime "hayır". "Beni aramayın / yazmayın" opt-out'tur ve kesindir. Satın almaya hayırda tek bir nazik kapanış mesajı, sonra ısrar yok |
| K-16 | Tutarlılık: küçük "evet"ler topla (§5.1) | H4 | REVİZE | Küçük evetler (bilgi almak, teklif görmek) **asla** sipariş onayı sayılmaz. Sipariş için açık, bilet ve fiyatı içeren teyit gerekir |
| K-17 | İlerleme taahhüdü: "Salı 14:00'te ekiple görüşelim" (§4.7, Ek B) | H4, H6 | REVİZE | İlerleme = net sonraki adım (teklifi incelemek, belirli günde dönmek, onay). Sipariş yalnızca açık "evet"le |
| K-18 | Kapanış sonrası genişletme / ek satış (§4.7 aşama 9) | H4 | REVİZE | Lead başına **tek sipariş**. Onaydan sonra ek sipariş açılmaz |
| K-19 | Sözlü ve yüz yüze görüşmeyi artır, e-postaya güvenme (§3.12) | H3 | REVİZE | Sesli kanal tercih edilir ama **sadece izin varsa**. Yüz yüze yok |
| K-20 | Sessizlik: 3-5 saniye bekle (§3.7, §6.5) | — | REVİZE (metin) | Metinde karşılığı: fiyat baskısına **hemen taviz vermemek**, önce netleştirici soru sormak |
| K-21 | Kayıp çerçevesi (§4.6) | H2 | REVİZE | Sadece müşterinin kendi verisiyle ve gerçek tarihlerle; korkutma yok (tepkisellik §5.4) |
| K-22 | Negatif ters satış (§6.4) | — | KORU (dikkatli) | Türk diasporası için yüz kaybı riski; sadece oyalama tespitinde, yumuşak tonda |
| K-23 | B2B karar grubu 6-10 kişi (§4.4) | — | REVİZE | Bilet bireysel ya da şirket adına alınabilir. Şirket ödemesinde yetki itirazı yolu (K-11) |
| K-24 | Ödeme vadesi / takvim takası (§3.1, §3.6) | H1 | REVİZE | Yalnızca politika ya da teklif destekliyorsa |

---

## 2. Olduğu gibi korunanlar (kuralla çelişmeyen çekirdek)

Bunlar agent'ın ana davranışıdır ve kurallarla sorunsuz uyuşur:

- Keşif: SPIN (§4.2), 11-14 hedefli soru, %46 konuşma / %54 dinleme, 3-4 problem (§4.5)
- İtiraz teşhisi: altı tür (§6.1), LAER (§6.3), beş adımlı fiyat görüşmesi (§6.5, rakam kısmı K-07'ye göre)
- Kararsızlık: JOLT J-O-L (§6.2); T adımı K-01'e göre
- Taktik empati: aynalama, etiketleme, kalibre soru, suçlama denetimi, "doğru" (§3.9)
- Tepkisellik dili (§5.4), motivasyonel görüşme OARS (§5.5), ön-ikna (§5.2), ELM (§5.3)
- Davranış profili uyarlaması (§7.1, §7.2), zor kişilikler (§7.4), kızgın müşteri (§6.6)
- Türkiye/diaspora kültürü (§3.12, §7.3): ilişki önce, pazarlık beklentisine **MESO ile** (K-06) karşılık, tavizi etiketle
- Güven davranışları (§4.9): bilmediğini söyle ("politikayı kontrol edip döneyim"), abartma
- 20 hata (§9) → hakem kontrol listesi; rubrik (§8.5) → prova puanlama fonksiyonu; 12 değişmez (§10) → agent anayasası

---

## 3. Hakem için yasak ifade kalıpları (ilk liste)

- "garanti ediyoruz", "kesin tanışırsınız", "yatırım alırsınız", "%100", "risksiz"
- Quote kaydıyla eşleşmeyen her para tutarı, yüzde ya da indirim
- "son X bilet", "bugün bitiyor" (sunucu verisi yoksa)
- "yapmalısınız", "zorundasınız", "kaçırırsanız kaybedersiniz" (§5.4)
- Opt-out kanalına yönelik her içerik
- Sipariş onayı içermeyen bir mesajın ardından sipariş çağrısı
