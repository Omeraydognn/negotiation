# Müzakere Oyun Kitabı: İndirim Taleplerini Marjı Koruyarak Yönetmek

**Sürüm:** 1.0 · **Kapsam:** B2B sözleşmeli satış (yazılım, hizmet, abonelik) · **Hedef kitle:** Satış temsilcileri, satış yöneticileri, teklif/finans ekipleri

---

## Nasıl Kullanılır

Bu kitap üç katmandan oluşur:

1. **İlkeler ve sayılar** — indirimin gerçek maliyetini görünür kılar.
2. **Eşdeğer teklif kataloğu ve değişim tablosu** — "indirim yerine ne veririm, karşılığında ne isterim" sorusunu standartlaştırır.
3. **Karar matrisi ve yetki sınırları** — kimin hangi tavizi verebileceğini ve hangi durumda hangi hamlenin doğru olduğunu belirler.

**Varsayılan parametreler** (kendi yapınıza göre güncelleyin):

| Parametre | Varsayılan | Not |
|---|---|---|
| Brüt marj (liste fiyatında) | %70 | Hizmet ağırlıklı işlerde %45-55 kullanın |
| Sözleşme yapısı | 12 ay, yıllık faturalı | Aylık faturalıda vade etkisi büyür |
| Sermaye/finansman maliyeti | TL %35, USD/EUR %7 (yıllık) | Vade tavizinin maliyetini hesaplamak için |
| İndirim birimi | Liste fiyatı üzerinden % | Kapsam daraltmada liste fiyatı referans kalır |

> Kural: **Liste fiyatı hiçbir zaman "pazarlık başlangıcı" değildir.** Müşteriye gösterilen tek fiyat liste fiyatıdır; her taviz, karşılığında alınan bir şeyle eşleşir.

---

## 1. Beş Temel İlke

1. **Tek taraflı indirim yok.** Her indirim bir karşılık (commitment, süre, kapsam, nakit, referans) ile paketlenir. Karşılıksız indirim, sonraki tüm yenilemelerin taban fiyatını düşürür.
2. **Önce teşhis, sonra teklif.** "İndirim istiyorum" cümlesi bir talep değil, bir semptomdur. Altındaki gerçek neden (bütçe, nakit akışı, rakip kıyası, onay süreci) belirlenmeden teklif verilmez.
3. **Yüzde değil, mutlak sayı konuşun.** "%10 indirim" müşteri için soyut; "yılda 120.000 TL" somut. Karşı taraf yüzdeyle konuşurken siz tutarla konuşun.
4. **Tavizleri küçük ve azalan adımlarla verin.** İlk taviz en küçük olsun; sonraki her adım yarıya insin (%5 → %2,5 → %1). Büyük ilk adım, "daha var" sinyali verir.
5. **Geri dönüşü olmayan taviz en son verilir.** Fiyat kalıcıdır, süre ve kapsam geri alınabilir. Bu yüzden önce süre/kapsam/ödeme planı, en son fiyat masaya gelir.

---

## 2. İndirimin Gerçek Maliyeti

### 2.1 Marj erozyonu ve gereken hacim

%70 brüt marjla çalışan bir işte indirim, kârı satıştan çok daha hızlı eritir:

| İndirim | Kalan brüt marj | Kâr kaybı | Aynı kârı korumak için gereken hacim artışı |
|---|---|---|---|
| %5 | %68,4 | −%7,1 | +%7,7 |
| %10 | %66,7 | −%14,3 | +%16,7 |
| %15 | %64,7 | −%21,4 | +%27,3 |
| %20 | %62,5 | −%28,6 | +%40,0 |
| %25 | %60,0 | −%35,7 | +%55,6 |
| %30 | %57,1 | −%42,9 | +%75,0 |

**Formüller** (m = brüt marj oranı, d = indirim oranı):

- Kâr kaybı oranı = d / m
- Gereken hacim artışı = d / (m − d)
- İndirim sonrası marj = (m − d) / (1 − d)

Pratik okuma: **%10 indirim, %14 kâr kaybı demektir; bunu kapatmak için %17 daha fazla hacim gerekir.** Müşteri %10 isterken aslında sizden kârınızın altıda birini istiyordur.

### 2.2 Ödeme vadesinin indirim eşdeğeri

Vade uzatmak, gizli bir indirimdir. 30 gün ek vade, alacağı finanse etmek demektir:

| Ek vade | TL (%35 maliyet) | USD/EUR (%7 maliyet) |
|---|---|---|
| +30 gün | %2,9 | %0,6 |
| +60 gün | %5,8 | %1,2 |
| +90 gün | %8,6 | %1,7 |

Hesaplama: `vade maliyeti = yıllık finansman oranı × gün / 365`

Örnek: 90 gün vade talebi, TL'de yaklaşık **%8,6 fiyat indirimi** kadar maliyetlidir. Müşteri "fiyat indirimi" istemiyor, "vade" istiyor olabilir — ama ikisinin maliyeti birbirine çok yakındır. Bu yüzden vade, fiyatla takas edilebilir bir tavizdir.

**Peşin ödeme iskontosu (skonto):** `2/10 net 45` gibi bir yapıda, 35 gün erken tahsilat için verilen %2, yıllıklandırıldığında çok yüksek bir maliyete denk gelir (yaklaşık %21,3). Skonto oranını belirlerken bu yıllık eşdeğeri mutlaka hesaplayın; aksi halde farkında olmadan en pahalı indirimi verirsiniz.

### 2.3 "Bedava ay" tuzağı

12 aylık sözleşmede verilen her bedava ay, indirim olarak şu anlama gelir:

| Bedava süre | İndirim eşdeğeri | 1.000.000 TL ACV'de kayıp |
|---|---|---|
| 1 ay | %8,3 | 83.000 TL |
| 1,5 ay | %12,5 | 125.000 TL |
| 2 ay | %16,7 | 167.000 TL |
| 3 ay | %25,0 | 250.000 TL |

"İki ay bedava" kulağa cömert gelir, aslında **%16,7 indirimden daha pahalıdır** çünkü bedava ayların maliyeti (COGS) da tam olarak ödenir, üstelik sözleşme yenileme tarihini kaydırır.

---

## 3. Eşdeğer Teklif Kataloğu

Amaç: **müşteriye yüksek değer, size düşük maliyet** tavizleri öne çıkarmak. Aşağıdaki tablo, indirim talebine verilecek alternatifleri "bize maliyeti" ve "müşteriye algılanan değeri" ekseninde sıralar.

| # | Taviz | Müşteriye değeri | Bize maliyeti | Ne zaman kullanılır |
|---|---|---|---|---|
| 1 | **Kademeli fiyat (ramp)** — 1. yıl indirimli, 2-3. yıl liste | Yüksek | Düşük (yalnızca 1. yıl) | Nakit kısıtı olan, hızlı büyüyen müşteri |
| 2 | **Ödeme planı esnetme** — aylık/üç aylık taksit | Yüksek | Düşük-orta (finansman maliyeti) | Bütçe dönemi ve nakit akışı sorunu |
| 3 | **Kapsam daraltma** — modül/kullanıcı/lokasyon azaltma | Orta-yüksek | Düşük (COGS de düşer) | "Bütçem yetmiyor", gerçek fiyat hassasiyeti |
| 4 | **Ücretsiz uygulama/eğitim/onboarding paketi** | Yüksek | Düşük | Fiyat değil değer algısı zayıf olduğunda |
| 5 | **Fiyat kilidi / artış tavanı** — 3 yıl TÜFE üst sınırı | Yüksek | Düşük (bugünkü nakit) | Uzun vadeli bütçe öngörülebilirliği isteyen kurumsal |
| 6 | **Süre uzatma** — 24/36 ay taahhüt | Orta | Düşük (yenileme riski azalır) | Kısa vadeli indirim isteyen müşteri |
| 7 | **Hacim taahhüdü** — minimum kullanım/adet | Orta | Sıfır (hacimle telafi) | Ölçek gerekçesi olan müşteri |
| 8 | **Referans/vaka/logo izni, webinar, analist görüşmesi** | Düşük-orta | Sıfır nakit | Marka değeri yüksek, bilinirlik ihtiyacı olan müşteri |
| 9 | **SLA seviyesi veya destek paketi kademesi düşürme** | Düşük | Düşük | Maliyet baskısı, düşük kritiklik |
| 10 | **Fazla kullanım (overage) esnekliği / kredi** | Orta | Orta (koşullu) | Kullanım belirsizliği yüksek müşteri |
| 11 | **Ön ödemeli kredi / prepaid commit** | Orta | Negatif (nakit avantajı) | Nakit akışı iyi, indirim isteyen müşteri |
| 12 | **Fiyat indirimi** | Yüksek | **Yüksek ve kalıcı** | En son çare; yetki matrisine tabi |

**Kural:** 1-11 arasındaki herhangi bir kombinasyon, 12'ye geçmeden önce tüketilmelidir. İlk üç taviz neredeyse her anlaşmada masaya konabilir ve toplam maliyeti bir puanlık indirimden düşüktür.

---

## 4. Değişim Tablosu

"Şu kadar istiyorsa, şunu isterim" mantığı. Bu tablo satış temsilcisinin elinde hazır durmalıdır.

| Müşterinin talebi | Karşılığında istenen (en az biri) | Not |
|---|---|---|
| %5 indirim | 12 ay peşin ödeme (veya 24 ay taahhüt) | Nakit veya süre; ikisi de bedava değil |
| %8 indirim | 36 ay taahhüt + yıllık peşin + vaka çalışması izni | Kilit + nakit + referans |
| %10 indirim | %20 kapsam daraltma **veya** 36 ay + peşin + referans | Kapsam daraltmada marj korunur |
| %15 indirim | Kapsam daraltma + 36 ay + 2 yıl fiyat kilidi + logo izni | Yalnızca stratejik hesap; direktör onayı |
| %20+ indirim | Hacim taahhüdü (min. 2× kullanım), 36 ay, peşin, referans, vaka | Yalnızca CFO/GM onayı; istisna kaydı zorunlu |
| Fiyat sabitleme (çok yıllı) | 24-36 ay taahhüt, yıllık peşin | Artış tavanı TÜFE + X puan ile sınırlı |
| Vade uzatma (+30/60/90 gün) | Fiyatta vade maliyeti kadar azaltma yapılmaz; karşılığında süre/hacim | Vade = gizli indirim, ayrı sayaçta izlenir |
| Erken çıkış / esneklik | Daha yüksek birim fiyat veya kısa süreli taahhüt | Esneklik primlidir, indirim değil |
| Bedava ay talebi | Aylık tutarın sabit kalması + süre uzatma | Bedava ay yerine ramp tercih edin |

**Pazarlık disiplini:** Karşı taraf bir taviz istediğinde cevap şu sırayla kurulur:
1. Onayla ve değer çerçevesi kur: "Bütçe baskısını anlıyorum, birlikte bir yol bulalım."
2. Koşullu dil kullan: "**Eğer** 36 aylık taahhüt verirseniz, **o zaman** ilk yıl için %8 uygulayabilirim."
3. Karşılığı yazıya dök: teklif mektubunda taviz ve karşılığı yan yana yer alır.

---

## 5. Karar Matrisi

### 5.1 Talep tipi × doğru hamle

| Talep tipi | Teşhis sinyali | İlk hamle | Önerilen eşdeğer teklif | Tavan | Asla yapılmayacak |
|---|---|---|---|---|---|
| **Gerçek bütçe kısıtı** | "Bütçemiz X, sizin fiyat X+%20" | Bütçe kaleminin kapsamını sor | Kapsam daraltma + ramp | Kapsamla orantılı indirim | Bütçeye uymak için kapsamsız indirim |
| **Rakip fiyat baskısı** | "Rakip %20 daha ucuz" | Karşılaştırmanın kapsamını iste | TCO karşılaştırması, SLA/geçiş maliyeti, değer sunumu | %5-8, yalnızca kapsam farkı varsa | Rakip fiyatına inme yarışı |
| **Hacim/ölçek gerekçesi** | "Çok kullanıcı alıyoruz" | Kullanım tahminini ve büyüme planını al | Hacim kademesi + taahhüt | Kademe tablosunda tanımlı | Taahhütsüz hacim indirimi |
| **Nakit akışı sorunu** | "Ödemeyi 90 günde yaparız" | Tahsilat geçmişini kontrol et | Vade + fiyat takası, taksit | Vade maliyeti kadar fiyat esnetme | Süresiz vade + indirim birlikte |
| **Yıl sonu / kampanya beklentisi** | "Aralıkta imzalarsak ne olur?" | Takvimi netleştir | Erken imza + ön ödeme karşılığı ramp | %5, 1. yıl için | Takvim baskısıyla kalıcı indirim |
| **Uzun vadeli ortaklık vaadi** | "3 yıl çalışacağız" | Taahhüdü sözleşmeye bağla | Çok yıllı sözleşme + fiyat kilidi | Yıllık %3-5, süre karşılığı | Sözlü niyet mektubuna indirim |
| **Referans/logo değeri** | "Sektörde görünürlüğünüz artar" | Referans kapsamını tanımla | Vaka + logo + webinar paketi | Nakit yerine hizmet değeri | "Belki referans oluruz" ile indirim |
| **Bütçe dönemi baskısı** | "Bütçeyi yıl sonuna kadar kullanmalıyız" | Karar tarihini ve onay sahibini öğren | Kademeli başlangıç + prepaid kredi | %5, prepaid karşılığı | Süre başlatmadan faturalama |
| **Politika/ihale zorunluluğu** | "Kurumsal kural, indirim şart" | İhale şartnamesini iste | Kapsam revizyonu, hizmet paketi farkı | Yetki matrisi | Şartname dışına çıkmadan indirim |

### 5.2 Segment × azami indirim

| Segment | Tanım | Azami indirim | Zorunlu karşılık |
|---|---|---|---|
| **Stratejik** | Referans değeri yüksek, 3+ yıl potansiyeli | %20 | 36 ay + peşin + vaka + fiyat kilidi; GM/CFO onayı |
| **Kurumsal** | 250+ çalışan, çok lokasyon | %12 | 24 ay veya peşin + referans |
| **Orta ölçek** | 50-250 çalışan | %8 | 12 ay peşin veya 24 ay |
| **KOBİ** | < 50 çalışan | %5 | Peşin ödeme veya yıllık taahhüt |
| **Kanal/partner** | Reseller, OEM | Ayrı partner fiyat listesi | Yıllık hacim taahhüdü |

Bu tavanlar **liste fiyatına** göredir ve üst üste eklenemez. Kapsam daraltmadan doğan fiyat düşüşü indirim sayılmaz; ayrı sayaçta izlenir.

### 5.3 Yetki matrisi

| Rol | Onaylayabileceği azami indirim | Ek yetki |
|---|---|---|
| Satış temsilcisi | %5 | Kapsam daraltma, ramp (1. yıl), ödeme planı |
| Satış müdürü | %10 | 24 ay taahhüt, 60 gün vade |
| Satış direktörü | %15 | 36 ay, fiyat kilidi, 90 gün vade |
| CFO / GM | %20 | Stratejik hesap istisnası, ön ödemeli kredi yapısı |
| Yönetim kurulu / fiyat komitesi | %20 üzeri | Yalnızca yazılı gerekçe ve 12 aylık performans taahhüdü ile |

**Kural:** Yetki devri, indirim talebinin otomatik onayı değildir. Her kademe, bir üst kademeye **karşılığı yazılmış teklif** ile gelir.

### 5.4 Kırmızı çizgiler

- Liste fiyatının altında, karşılıksız ve süresiz indirim.
- Aynı müşteri segmentinde farklı fiyatların gerekçesiz uygulanması (fiyat tutarlılığı ihlali).
- Sözlü taahhütlere dayalı indirim; karşılığın sözleşmede yer almaması.
- Yenilemede indirimin otomatik devam etmesi — her yenileme liste fiyatından başlar.
- Vade ve indirimin aynı anda, ikisi de taviz olarak verilmesi.
- Kapsam daraltmadan yapılan indirimlerde COGS'un yeniden hesaplanmaması.

---

## 6. Müzakere Akışı

| Adım | Süre | Ne yapılır | Çıktı |
|---|---|---|---|
| 1. Çerçeveleme | 3 dk | Talebi onayla, değer bağlamını hatırlat, bütçe aralığını öğren | Gerçek kısıt: para mı, nakit mi, onay mı? |
| 2. Teşhis | 7 dk | 5 soru: Bütçe kalemi? Karar tarihi? Rakip teklifi? Kullanım senaryosu? Başarısızlık maliyeti? | Talebin gerçek nedeni |
| 3. Alternatif üretme | 5 dk | Katalogdan 2-3 eşdeğer teklif seç, maliyetlerini karşılaştır | Aynı bütçeye oturan, marjı koruyan paket |
| 4. Koşullu teklif | 5 dk | "Eğer ... ise ..." formunda sun | Karşılığı olan yazılı teklif |
| 5. Taviz disiplini | 10 dk | Küçük ve azalan adımlar; her tavizde karşılık iste | Taviz günlüğü |
| 6. Kapatma | 5 dk | Karşılıkları sözleşmeye yaz, yenileme fiyatını teyit et | İmzalı, tavizleri kayıtlı sözleşme |

**Beş teşhis sorusu** (ezberlenmeli):

1. "Bütçe hangi kalemden çıkıyor ve bu yıl için ne kadar ayrıldı?"
2. "Kararı kim, hangi tarihte veriyor?"
3. "Karşılaştırdığınız teklifin kapsamı bizimkiyle aynı mı?"
4. "Bu çözüm olmazsa süreç nasıl ilerliyor?"
5. "Ödeme takviminizi nasıl planlıyorsunuz?"

---

## 7. Senaryolar

### Senaryo A — "%15 indirim istiyoruz" (1.200.000 TL ACV, %70 marj)

- **Talep maliyeti:** 180.000 TL gelir kaybı; kâr 840.000 → 660.000 TL (−%21,4). Aynı kârı korumak için %27 daha fazla hacim gerekir.
- **Karşı teklif:** %8 indirim (96.000 TL) + 36 ay taahhüt + yıllık peşin + vaka çalışması + 2 yıl fiyat kilidi.
- **Sonuç:** Kâr 744.000 TL (−%11,4), ancak 3 yıllık gelir kilitlenir, tahsilat hızlanır, referans kazanılır.
- **Neden işe yarar:** Müşteri bütçesinde gördüğü tasarrufun büyük kısmını alır; siz kalıcı fiyat erozyonu yerine süre ve nakit kazanırsınız.

### Senaryo B — Bütçe kısıtı (kapsam oyunu)

- Müşteri 900.000 TL bütçe ayırmış, teklif 1.000.000 TL. "%10 indirim" isteği geliyor.
- **Hamle:** Kapsamı %15 daralt (ikinci lokasyon ve premium destek çıkar), fiyatı 880.000 TL'ye indir.
- **Etki:** COGS de düştüğü için marj korunur; müşteri bütçesine girer; ileride kapsam geri eklendiğinde fiyat liste fiyatından artar.

### Senaryo C — Vade talebi (90 gün)

- Müşteri 90 gün vade istiyor. TL'de bunun maliyeti yaklaşık %8,6.
- **Teklif:** 60 gün vade (maliyet ~%5,8) + fiyatta %3 esnetme; veya 90 gün vade karşılığında 24 ay taahhüt.
- **Asla:** 90 gün vade + %10 indirim birlikte.

### Senaryo D — Rakip %20 daha ucuz

- **Hamle:** Kapsam karşılaştırma tablosu, TCO (geçiş, eğitim, entegrasyon, kesinti maliyeti), SLA farkı.
- **Teklif:** Fiyatta değil kapsamda yarış — eşdeğer kapsamı rakip fiyatına getirin, farkı görünür kılın. Gerekirse %5 indirim + ücretsiz geçiş desteği.
- **Asla:** Rakibin fiyatına doğrudan eşitlenmek; sonraki ihalede taban fiyat oraya yerleşir.

### Senaryo E — Peşin ödeme iskontosu

- Müşteri peşin ödemeye sıcak. **Teklif:** %2 indirim (yıllık eşdeğeri yüksek olduğu için dikkat) veya %1,5 indirim + ön ödemeli kredi.
- **Kontrol:** Skontonun yıllık eşdeğeri finansman maliyetinin altında kalmalı.

---

## 8. İtiraz Yanıtları

Kısa, kullanıma hazır cümleler:

- **"Çok pahalı."** → "Hangi kısmı bütçenizi zorluyor: toplam tutar mı, ödeme zamanı mı? İkisine de farklı çözümümüz var."
- **"%20 indirim olmadan imzalayamayız."** → "%20'yi tek başına veremem çünkü bu, hizmet seviyesini düşürür. Ama bütçenize oturan bir yapı kurabilirim: kapsamı birlikte belirleyip, ilk yıl için kademeli fiyat uygulayalım."
- **"Rakip daha ucuz."** → "Muhtemelen. Kapsamları yan yana koyalım; eşdeğer kapsamda fark kalıyorsa onu konuşalım."
- **"Bütçemiz yok."** → "Anlıyorum. Bu yıl küçük başlayıp, gelecek yıl bütçe açıldığında genişletmek işinize yarar mı?"
- **"Yıllık ödeyemeyiz, aylık olur mu?"** → "Olur; aylık ödeme planında yıllık peşine göre küçük bir fark olur, onu da size açıkça göstereyim."
- **"Referans oluruz, ona sayın."** → "Referansı memnuniyetle kapsama alalım; karşılığında sözleşmede vaka çalışması ve logo iznini netleştirelim."
- **"Bize özel fiyat istiyoruz."** → "Segmentinizde uyguladığımız bir çerçeve var; ona sadık kalarak size en uygun paketi kurabilirim."

---

## 9. Anti-Pattern'ler

| Anti-pattern | Neden zararlı | Yerine |
|---|---|---|
| İlk teklifte indirim vermek | Liste fiyatının pazarlık payı olduğu sinyalini verir | Liste fiyatı + değer sunumu |
| "Patronuma sorayım" ile taviz kazanmak | Yetki algısını zayıflatır, süreci uzatır | Önceden tanımlı yetki matrisi |
| Yuvarlak indirimler (%10, %20) | Pazarlık olduğunu gösterir | Kapsam ve süreye bağlı, hesaplanmış oranlar |
| Tüm tavizleri tek pakette vermek | Karşı taraf paketi böler | Tavizleri sıralı ve koşullu ver |
| İndirimi sözleşme dışında bırakmak | Yenilemede tartışma çıkar | Taviz ve karşılığı sözleşmede |
| Yenilemede indirimi sürdürmek | Kalıcı fiyat erozyonu | Yenileme liste fiyatından başlar |
| Vadeyi "bedava esneklik" saymak | Gizli finansman maliyeti | Vade maliyeti ayrı hesaplanır |

---

## 10. Ölçüm ve Yönetişim

**Aylık izlenecek metrikler:**

| Metrik | Tanım | Hedef |
|---|---|---|
| Ortalama indirim oranı | Kapanan anlaşmalarda liste fiyatına göre | <%8 |
| Karşılıklı taviz oranı | Karşılığı sözleşmede olan tavizlerin payı | %100 |
| Taviz getirisi | Alınan karşılığın (süre/nakit/hacim) tahmini değeri ÷ verilen indirim | >1,0 |
| Marj erozyonu | Liste marjı ile kapanan marj arasındaki fark | <3 puan |
| Vade dağılımı | 30/60/90+ gün ağırlıkları | 90+ gün <%15 |
| Yenileme fiyat artışı | Yenilemede liste fiyatına dönüş oranı | >%90 |
| DSO | Ortalama tahsilat süresi | Sektör ortalamasının altında |

**Yönetişim ritmi:**

- **Haftalık:** İndirimli teklif kuyruğu; yetki matrisi üstü talepler.
- **Aylık:** İndirim ve vade raporu; segment bazında ortalama indirim.
- **Çeyreklik:** Fiyat istisnalarının gözden geçirilmesi; katalog güncellemesi; kazanılan/kaybedilen anlaşmalarda indirimin etkisi.
- **Yıllık:** Fiyat listesi revizyonu ve kademe yapısının yeniden kalibrasyonu.

**İstisna kaydı (zorunlu):** Yetki matrisi üstündeki her indirim için tek satırlık kayıt: müşteri, talep, verilen taviz, alınan karşılık, onaylayan, gerekçe. Bu kayıt, gelecek yılki fiyat kararlarının tek gerçek veri kaynağıdır.

---

## Ek: Hızlı Referans Kartı

Müzakere masasında tek bakışta kullanılacak özet:

1. **Teşhis et:** para mı, nakit mi, onay mı, rakip mi?
2. **Sırayla dene:** ramp → ödeme planı → kapsam → hizmet paketi → süre → fiyat kilidi → hacim → referans → **fiyat**.
3. **Her tavizde sor:** "Bunun karşılığında ne alıyorum?"
4. **Sayıyı çevir:** %10 indirim = %14 kâr kaybı = %17 ek hacim.
5. **Yetkiye bak:** %5 temsilci, %10 müdür, %15 direktör, %20 CFO.
6. **Yaz:** taviz ve karşılığı aynı paragrafta, sözleşmede.
