# "Bütçem Yok" İtirazı İçin Üç Alternatif Paket Simülasyonu

**Karşılaştırmalı karar matrisi, kârlılık koruma kalkanı ve saha replikleri**

Hazırlayan: Satış stratejisi / teklif yönetimi
Tarih: 28 Kasım 2026
Sürüm: 1.0

---

## 1. Bu doküman nasıl kullanılır

Bu doküman, bir müşteri "bütçem yok" dediğinde masaya konabilecek üç ticari yapıyı simüle eder:

1. **Paket A — Temel özellik indirimi** (de-contenting): Aynı üründen daha az kapsam, daha düşük fiyat.
2. **Paket B — Aşamalı ödeme planı**: Kapsam aynı kalır, ödeme takvimi esner (vade farkıyla veya farksız).
3. **Paket C — Kapsam daraltma**: Küçük ve kendi içinde tutarlı bir başlangıç (pilot / Faz 1), genişleme opsiyonuyla.

Dokümanın amacı "hangi paket daha ucuz" sorusunu cevaplamak değil; **hangi paketin hangi itiraz türünde, hangi marjla ve hangi geri dönüş koşuluyla** verilmesi gerektiğini göstermek.

> **Önemli:** Aşağıdaki rakamlar bir **örnek teklif modeli** üzerinden hesaplanmıştır. Kendi fiyat listenizi, maliyet yapınızı ve finansman oranınızı yerine koyduğunuzda formüller aynı sonucu verir. Rakamları olduğu gibi kopyalamayın; oranları ve mantığı kopyalayın.

### 1.1 Varsayılan teklif modeli (referans senaryo)

| Kalem | Değer |
|---|---|
| Liste fiyatı (12 ay, tam kapsam) | 600.000 TL |
| Değişken maliyet (COGS: lisans, altyapı, kurulum emeği) | 180.000 TL |
| Teslim/operasyon sabit maliyeti | 60.000 TL |
| Brüt kâr | 420.000 TL (**%70**) |
| Katkı payı (brüt kâr − teslim) | **360.000 TL (%60)** |
| Marj tabanı (walk-away) | Brüt marj ≥ **%55** → fiyat ≥ **400.000 TL** |
| Alternatif finansman maliyeti (aylık) | **%3** |

Marj tabanı %55 kabul edildiğinde **400.000 TL'nin altındaki her teklif, şirket politikası gereği onay gerektirir**; bu sayı pazarlıkta değil, pazarlık öncesinde belirlenir. Marj tabanınızı bilmeden itiraz karşılamak, fiyat vermek değil tahmin yürütmektir.

---

## 2. Önce teşhis: "Bütçem yok" aslında beş farklı cümle

"Müşteri bütçem yok dedi" bilgisi tek başına bir eylem üretmez; çünkü bu cümle en az beş farklı gerçeği gizler. Doğru paket, doğru teşhisten sonra seçilir.

| Müşterinin gerçek durumu | Sinyal | Doğru hamle | Yanlış hamle |
|---|---|---|---|
| **1. Gerçekten nakit yok** (bu yıl hiç para yok) | "Bu çeyrek ödeme yapamayız", nakit akışı baskısı | Paket C (küçük başlangıç) veya takvimi bütçe dönemine kilitleme | Derin indirim; nakit olmayan müşteriye indirim de satmaz |
| **2. Para var, bu kaleme ayrılmamış** | "Bütçe başka bir projeye gitti" | Paket B + iş gerekçesi (business case) ile bütçe sahibine gitme | Fiyatı düşürmek; sorun fiyat değil, öncelik |
| **3. Bütçe var, kapsam bütçeyi aşıyor** | "Bu kapsam bizim için fazla" | Paket A veya C | Kapsamı koruyup fiyatı kırmak |
| **4. Değer ikna etmiyor** ("bütçem yok" kibarlık) | Somut ROI sorusuna kaçamak cevap | Hiçbiri — önce değer ve maliyet-kaçınma konuşulur | Üç paketi de masaya dökmek, fiyatı çapa yapmak |
| **5. Yetkim yok** | "Ben karar verici değilim" | Şampiyonla birlikte karar vericiye sunum | Taviz vermek; yetkisiz kişiye verilen taviz geri dönmez |

Teşhis için kullanılacak tek cümle:

> "Netleştirmek için soruyorum: bu yıl hiç bütçe yok mu, yoksa bu iş için ayrılmış bir bütçe mi yok? İkisi çok farklı çözümler gerektiriyor."

Bu soru, itirazı "evet/hayır" dan "hangi kısıt" a çevirir. Literatürde de itirazın yüzeydeki hâline cevap vermek yerine gerçek endişeyi teşhis etmek, sonra o endişeye cevap vermek temel yaklaşım olarak öneriliyor ([RevSpire](https://www.revspire.io/resources/objections/price), [RevTech](https://revtech.ai/blog/sales-no-budget-objection-diagnosis)).

---

## 3. Paket A — Temel özellik indirimi

### 3.1 Tasarım

Aynı ürün, **daha dar kapsam**: analitik modülü, hazır entegrasyonlar ve öncelikli destek çıkarılır; kullanıcı sayısı 25'ten 10'a iner. Fiyat 600.000 TL → **420.000 TL (%30 indirim)**.

Kritik nokta: indirim **bedava değil**, karşılığında kapsam gidiyor. Bu yüzden buna "indirim" demek yerine "**Temel Paket**" demek gerekir. Aynı şeye indirim demek, müşteriye "pazarlık edince fiyat düşüyor" dersini verir.

| Kalem | Tam kapsam | Temel Paket (A) |
|---|---|---|
| Fiyat | 600.000 TL | 420.000 TL |
| COGS | 180.000 TL | 120.000 TL |
| Teslim maliyeti | 60.000 TL | 45.000 TL |
| Katkı payı | 360.000 TL | **255.000 TL** |
| Brüt marj | %70 | **%71,4** |

### 3.2 Maliyet–fayda dengesi

- **Fayda:** Marj oranı korunur (hatta %71,4'e çıkar), kâr oranı bozulmaz, kapanma olasılığı yüksektir, müşteri "bütçeme uygun bir şey buldular" hissiyle savunmaya geçmez.
- **Maliyet:** Mutlak kâr 105.000 TL azalır (%29 düşüş). Ürünün değer üreten parçaları (analitik, entegrasyon) çıktığı için müşteri beklenen sonucu alamayabilir — bu, memnuniyetsizlik ve yenilememe riski demektir.
- **Gizli maliyet:** Fiyat çapası 420.000 TL'ye yerleşir. Yenilemede ve yeni müşterilerde "600 bin çok" cümlesi kalıcı hâle gelir. Ayrıca rakip, sizin çıkardığınız modülleri tek tek sayarak karşılaştırma yapabilir.

### 3.3 İtirazı kırma mantığı

Mantık şudur: "Bütçeniz 420 bin civarıysa, size eksik bir ürün değil, **faz-1 kapsamı** verelim." Yani kapsam kaybını bir eksiklik değil, **bilinçli bir başlangıç** olarak çerçevelemek gerekir.

Zayıf çerçeve: "İsterseniz özellikleri çıkarıp indirim yapabiliriz." → Müşteri "yani asıl işe yarayan kısım yok" diye düşünür.
Güçlü çerçeve: "Bütçenizin içinde kalacak şekilde, **en hızlı sonuç üreten üç modülü** ayırdım."

### 3.4 Örnek replikler

**Geçiş:**
> "Bütçenizin 400–450 bin bandında olduğunu söylediniz. Size tam kapsamı indirimli satmak yerine, aynı bütçeyle **en hızlı sonucu veren çekirdeği** ayırmayı öneriyorum. Böylece hem bütçenizi aşmıyoruz hem de ürünün işe yaramayan bir sürümünü almıyorsunuz."

**Kapsamı savunma (müşteri "o zaman eksik olur" derse):**
> "Haklısınız, eksik olacak — ama doğru yerde eksik. Çıkardığımız üç şey bu ilk 6 ayda size sonuç üretmiyor; ürettiği yerde geri ekliyoruz. İlk 90 günde çözmek istediğiniz iki problem hangileriydi? Onları kapsamın içinde tuttuğumdan emin olayım."

**Fiyatı bir kez daha zorlarsa (savunma hattı):**
> "420 bin, bu kapsamın maliyetini karşılayan taban. Altına inersem ya desteği ya da kurulumu kısmam gerekir; ikisi de sizin 90 günlük hedefinizi riske atar. Bunun yerine ödemeyi üçe bölelim — kapsam aynı kalsın."

### 3.5 Kârlılığı koruma koşulları

- Kapsam çıkarma **maliyet tabanlı** olmalı: çıkarılan her modülün COGS'u hesaplanmalı, indirim ondan büyük olmamalı.
- Kapsam dışı bırakılan modüller yazılı olarak "**Faz 2, liste fiyatıyla**" not edilmeli. Aksi hâlde yenilemede geri eklemek imkânsızlaşır.
- İndirim yetkisi: %30'a kadar satış temsilcisi, %30–40 satış müdürü, %40 üzeri yönetim. Yetki matrisi olmadan her temsilci kendi tabanını icat eder.

---

## 4. Paket B — Aşamalı ödeme planı

### 4.1 Tasarım

Kapsam **tam**, liste fiyatı **600.000 TL**, ödeme 4 taksitle: imzada 150.000, 3., 6. ve 9. aylarda 150.000. İki varyant:

- **B1 — Vade farksız:** Toplam 600.000 TL.
- **B2 — Vade farklı:** Toplam 630.000 TL (aylık %1,25 civarı bir finansman bedeli), taksitler 157.500 TL.

### 4.2 Maliyet–fayda dengesi

Taksitli satışta fiyat değişmez ama **elinize geçen paranın bugünkü değeri** değişir. Aylık %3 iskonto oranıyla:

| Varyant | Nominal | Bugünkü değer | Değer kaybı | Katkı payı |
|---|---|---|---|---|
| Peşin | 600.000 | 600.000 | — | 360.000 |
| B1 (vade farksız) | 600.000 | **527.856** | 72.144 TL (**%12**) | 287.856 |
| B2 (vade farklı) | 630.000 | **554.249** | 45.751 TL (%7,3) | **314.249** |

Yani "vade farksız taksit" masum bir esneklik gibi görünse de, satıcı için **%12'lik bir gizli indirimdir**. Bu, en sık yapılan ve en az fark edilen kâr kaybıdır.

- **Fayda:** Kapsam ve fiyat bütünlüğü korunur, müşterinin nakit akışına uyar, yüksek kabul olasılığı, ürün tam değer üretir.
- **Maliyet:** Nakit akışı bozulur, tahsilat riski artar (özellikle 3. aydan sonraki taksitler), tahsilat takibi operasyonel yük getirir. Ayrıca müşteri ödemeyi geciktirmeyi öğrenirse bu davranış kalıcı olur.
- **Risk:** İlk taksitten sonra ürün teslim edilmişse, kalan taksitler artık bir "borç"tur; ödenmemesi durumunda ürünü geri alma kaldıracınız zayıftır.

### 4.3 İtirazı kırma mantığı

Müşterinin gerçek problemi "toplam maliyet" değil, "**bu çeyrek çıkacak nakit**" ise, doğru cevap fiyatı düşürmek değil **zamanlamayı değiştirmektir**. Bu, satıcı için en az hasarlı tavizdir: kapsam korunur, liste fiyatı korunur, yalnızca tahsilat takvimi esner.

Bu paketi sunarken **bir karşılık istenmelidir**: daha uzun sözleşme, daha erken imza, yıllık taahhüt, referans/vaka izni veya otomatik ödeme talimatı. Karşılıksız verilen her esneklik, sonraki görüşmelerde standart hâle gelir ([Red Bear](https://www.redbearnegotiation.com/blog/sales-concession-strategy-what-to-trade-before-you-discount)).

### 4.4 Örnek replikler

**Geçiş:**
> "Anladığım kadarıyla sorun toplam tutar değil, bu çeyrek çıkacak nakit. O zaman fiyatı değiştirmeyelim, **takvimi değiştirelim**. 600 bin lirayı 12 aya yayabiliriz: bugün 150, sonra üç ayda bir 150."

**Karşılık isteme:**
> "Bunu yapabilmem için iki şeye ihtiyacım var: 12 aylık taahhüdün imzalanması ve ödemelerin otomatik talimatla yapılması. Bu ikisi olursa, vade farkını da almayız."

**Vade farkı itirazı gelirse:**
> "Elbette faizsiz de olabilir; ama o zaman toplam 600 bin yerine 570 binlik bir kapsama inmemiz gerekir. Sizin için hangisi daha değerli: kapsamın tam olması mı, toplam tutarın 600 bin kalması mı?"

**Gecikme sinyali gelirse (savunma hattı):**
> "Ödeme planını esnetebilirim, ama teslim takvimini esnetemem. İkisini birlikte taahhüt edersek planı kurabilirim; aksi hâlde peşin ödeme seçeneğinde kalırız."

### 4.5 Kârlılığı koruma koşulları

- **Vade farkı kuralı:** 3 aydan uzun her taksit için finansman bedeli yansıtılır. "Vade farkı yok" istisnası yalnızca karşılığında imza tarihi öne çekildiğinde verilir.
- **Taksit sayısı tavanı:** 4 taksit üstü, yönetim onayı. Taksit sayısı arttıkça tahsilat riski doğrusal değil, katlanarak artar.
- **Teminat:** İlk taksit toplam bedelin en az %25'i; kalan için doğrudan borçlanma/otomatik ödeme.
- **Erken ödeme teşviki:** Peşin ödemeye %3–5 indirim, taksite vade farkı. Bu ikisi birlikte, müşteriyi peşine yönlendiren bir fiyat mimarisi kurar.

---

## 5. Paket C — Kapsam daraltma (pilot / Faz 1)

### 5.1 Tasarım

Tam kapsam yerine **kendi içinde tutarlı, tek bir iş sonucuna odaklı** 4 aylık başlangıç: tek süreç, iki modül, 10 kullanıcı. Fiyat **180.000 TL**, tek seferlik kurulum dahil.

| Kalem | Pilot (C) | Genişleme (12 ay, tam kapsam) |
|---|---|---|
| Fiyat | 180.000 TL | 620.000 TL |
| COGS | 60.000 TL | 108.000 TL |
| Teslim | 25.000 TL | 36.000 TL |
| Katkı payı | **95.000 TL (%52,8)** | **476.000 TL (%76,8)** |
| Toplam katkı | **571.000 TL** | |

Pilot marjı düşük görünür (%52,8) çünkü sabit kurulum maliyeti küçük bir tutara yayılıyor. Asıl kâr, **dönüşümdedir**: pilot → tam kapsam geçişi, tek seferlik büyük satıştan daha yüksek toplam katkı üretir (571.000 TL'ye karşı 360.000 TL).

### 5.2 Maliyet–fayda dengesi

- **Fayda:** En yüksek kabul olasılığı (karar verici için düşük risk), gerçek kullanım verisiyle genişleme satışı, referans ve vaka çalışması üretimi, fiyat bütünlüğü korunur (liste fiyatı hiç kırılmaz).
- **Maliyet:** Satış döngüsü ikiye katlanır (pilot satışı + genişleme satışı), operasyonel yük artar, pilotun küçük olması nedeniyle ürünün tam değeri görülmeyebilir.
- **En büyük risk — "pilot cehennemi":** Müşteri pilotta kalır, genişlemez. Bu riski yönetmenin tek yolu, **pilot sözleşmesine genişleme maddesi** koymaktır.

### 5.3 İtirazı kırma mantığı

"Madem bütçe yok, o zaman **karar vermeniz gereken tutarı küçültelim**." Bu, fiyatı değil kararın büyüklüğünü düşürür. Karar verici için "600 bin liralık risk" ile "180 bin liralık, 4 ayda sonucu görülecek bir deneme" arasındaki fark, ikna edilebilirlik açısından büyüktür.

Bu paket, aynı zamanda "değer ikna etmiyor" durumunun da en iyi cevabıdır: tartışmak yerine kanıtlamayı teklif edersiniz.

### 5.4 Örnek replikler

**Geçiş:**
> "Bütçe bu yıl için gerçekten yoksa, size 600 binlik bir teklifte ısrar etmem doğru olmaz. Ama problemi de bir yıl ertelemeye değer mi, onu da bilmiyorum. Şunu öneriyorum: 4 aylık, tek bir sürece odaklı, 180 binlik bir başlangıç. Sonucu birlikte ölçelim; işe yararsa gelecek yılın bütçesine tam kapsamı koyarız."

**"Pilot ücretsiz olmaz mı?" itirazı:**
> "Ücretsiz pilot, ikimiz için de kötü bir anlaşma olur: sizin tarafınızda ciddiye alınmaz, bizim tarafımızda kaynak ayrılmaz. 180 bin, ekibin gerçekten işin içine girmesini sağlayan tutar. Karşılığında genişleme fiyatını bugünden sabitliyorum."

**Genişleme taahhüdü alma (kritik):**
> "Pilotun sonunda iki metrikten birini tutturmazsak, genişlemeyi konuşmayalım — bu sizin hakkınız. Ama tutturursak, gelecek yılın ilk çeyreğinde tam kapsama geçişi bugünden imzalanmış olsun. Fiyatı da bugünden sabitleyelim ki enflasyon ikimizi de vurmasın."

### 5.5 Kârlılığı koruma koşulları

- **Pilot, indirimli tam ürün olmamalı.** Kendi tanımlı çıktısı, süresi ve kapanış raporu olmalı; aksi hâlde "küçük başladık" diye tam ürünü bedava kullandırırsınız.
- **Genişleme fiyatı bugünden yazılmalı**, endeks maddesiyle (yıllık TÜFE/ÜFE'ye endeksli).
- **Minimum pilot bedeli:** Pilotun sabit maliyetini karşılaması şart. 180.000 TL'nin altı, 95.000 TL katkının altına iner ve satış ekibinin zamanını finanse etmez.
- **Dönüşüm kriteri yazılı:** "Pilot başarılı sayılır" tanımı (iki metrik, eşik değer, ölçüm tarihi) sözleşmede yer almalı. Sözlü başarı, genişleme getirmez.

---

## 6. Karşılaştırmalı karar matrisi

### 6.1 Ağırlıklı puanlama (1–5)

| Kriter | Ağırlık | A: Özellik indirimi | B: Aşamalı ödeme | C: Kapsam daraltma |
|---|---|---|---|---|
| Müşteri kabul olasılığı | %25 | 4 | 3 | **4** |
| Brüt marj koruması | %20 | 4 | 4 | **5** |
| Nakit akışı etkisi | %15 | 4 | **1** | 4 |
| Tahsilat riski (yüksek puan = düşük risk) | %10 | **5** | 2 | **5** |
| Genişleme / upsell potansiyeli | %15 | 2 | 4 | **5** |
| Operasyonel yük (yüksek puan = az yük) | %5 | 4 | 3 | 2 |
| Fiyat bütünlüğü / referans fiyat erozyonu | %10 | 2 | 4 | **5** |
| **Ağırlıklı toplam** | **100%** | **3,60** | **3,05** | **4,45** |

### 6.2 Matrisin okunması

- **C (Kapsam daraltma) en yüksek skoru alır**, çünkü fiyatı hiç kırmadan hem riski hem karar büyüklüğünü düşürür ve genişleme kapısı bırakır. Bedeli operasyonel yüktür ve "pilot cehennemi" riskidir.
- **B (Aşamalı ödeme) en zayıf skoru alır** — ama bu, onun kötü olduğu anlamına gelmez. Tek bir kriterde (nakit akışı) dramatik biçimde zayıftır. Müşterinin sorunu gerçekten "bu çeyrek nakit" ise, **tek doğru cevap B'dir**. Matris ortalama performansı gösterir, uygunluğu değil.
- **A (Özellik indirimi) hızlı kapanış sağlar** ama fiyat bütünlüğünü ve genişleme potansiyelini en çok yıpratan seçenektir. Kısa vadeli nakit ihtiyacı yüksekken, uzun vadeli fiyat disiplinini feda eder.

### 6.3 Kâr etkisi karşılaştırması (referans senaryo)

| | A | B1 | B2 | C (pilottan genişleme) |
|---|---|---|---|---|
| İlk yıl katkı | 255.000 | 287.856 | 314.249 | 95.000 → 571.000 |
| Oran olarak | %60,7 | %54,5 | %56,6 | %52,8 → %76,8 |
| Fiyat çapası | 420.000'e düşer | 600.000 korunur | 600.000 korunur | 600.000 korunur |
| Yenileme riski | Yüksek | Orta | Düşük | Düşük (sözleşmeyle) |

---

## 7. Hangi durumda hangisi: karar ağacı

```
"Bütçem yok" dedi
│
├─► "Bu yıl hiç bütçe yok" ──────────────► C: 4 aylık pilot + genişleme maddesi
│                                          (alternatif: bütçe dönemine fiyat kilitleme)
│
├─► "Para var, bu işe ayrılmadı" ────────► B + karar vericiye iş gerekçesi sunumu
│                                          (fiyat değişmez, öncelik değişir)
│
├─► "Bütçe var ama bu kapsam fazla" ─────► A (küçük fark) veya C (büyük fark)
│                                          Fark < %25 ise A, > %40 ise C
│
├─► Değer ikna etmiyor ──────────────────► Hiçbiri. Önce maliyet-kaçınma ve ROI
│                                          (paket masaya dökülürse fiyat çapası düşer)
│
└─► Yetki yok ───────────────────────────► Şampiyon + karar verici sunumu
                                           (taviz vermeden önce doğru kişiye git)
```

**Pratik kural:** İlk 10 dakikada paket sunmayın. Önce teşhis, sonra tek paket. Aynı görüşmede üç paketi birden açmak, müşteriye "demek ki fiyat esnek" mesajını verir ve en düşük olanı çapa yapar.

---

## 8. Örnek diyalog: tek görüşmede teşhis ve üç dal

**Müşteri:** "Bakın, açık konuşayım, bu yıl bütçemiz yok."

**Satıcı:** "Açık olduğunuz için teşekkür ederim. Netleştirmek isterim: bu yıl hiç bütçe yok mu, yoksa bu iş için ayrılmış bir kalem mi yok?"

**Müşteri:** "Genel olarak sıkışığız, ama bu iş için ayrı bir bütçe de yok."

**Satıcı:** "Anladım. O zaman size 600 binlik bir teklifte ısrar etmek ikimizin de zamanını harcamak olur. Bir soru: bu problemi bir yıl daha ertelerseniz, size yıllık ne kadara mal oluyor? Elinizde kaba bir rakam var mı?"

**Müşteri:** "Sanırım ayda 40–50 bin civarı kayıp."

**Satıcı:** "Yani yılda 500 bin civarı. Bu, çözümün maliyetine yakın bir rakam — yani ertelemek bedava değil. Şunu öneriyorum: 4 aylık, tek sürece odaklı 180 binlik bir başlangıç yapalım. Dört ay sonunda kaybın ayda 40 binden 15 binin altına indiğini görürsek, gelecek yılın bütçesine tam kapsamı koymak için elimizde somut bir rakam olur. Görmessek, devam etmeyiz — bu sizin hakkınız."

**Müşteri:** "Peki 180 bini de şu an çıkaramazsak?"

**Satıcı:** "O zaman iki seçenek var. Birincisi: 180 bini üçe bölelim, 60'ar bin olarak. İkincisi: imzayı şimdi atalım, ödemeyi Ocak'taki bütçe açılışına koyalım — fiyatı bugünden sabitliyoruz, teslimata da Ocak'ta başlarız. Hangisi sizin için daha kolay?"

Bu diyalogda dikkat edilmesi gereken üç şey:
1. **Hiçbir indirim verilmedi.** Fiyat üç dalda da korundu.
2. **Her dal bir karşılık istedi** (pilot → genişleme taahhüdü, taksit → otomatik ödeme, erteleme → fiyat kilidi ve taahhüt).
3. **Müşteriye seçim sunuldu**, ikna edilmedi. "Hangisi sizin için daha kolay?" sorusu, itirazı müzakereye çevirir.

---

## 9. Kârlılık koruma kalkanı

### 9.1 Taviz merdiveni: en ucuzdan en pahalıya

Sıra önemlidir. Bir üst basamağa, alt basamak müşteri tarafından **açıkça reddedilmedikçe** çıkılmaz ([Fat Wallet Sales](https://fatwalletsales.com/insights/deploying-the-concession-ladder-trade-terms)).

| Basamak | Taviz | Satıcıya maliyeti | Karşılığında istenecek |
|---|---|---|---|
| 0 | Ödeme takvimi, faturalama tarihi, teslim sırası | Neredeyse sıfır | Taahhüt, imza tarihi |
| 1 | Eğitim/onboarding saati, raporlama özelleştirmesi | Düşük | Referans görüşmesi, vaka izni |
| 2 | Kapsam daraltma (modül çıkarma) | Orta | Faz 2 taahhüdü, liste fiyatına geri dönüş |
| 3 | Vade farkı muafiyeti | Orta-yüksek (%7–12) | 12 ay taahhüt, otomatik ödeme |
| 4 | Net fiyat indirimi | Yüksek | Yıllık peşin, çok yıllı sözleşme, ciro taahhüdü |

**Kural:** Aynı görüşmede iki basamak atlanmaz. "Hem kapsamı kısalım hem vade farkı almayalım hem de %10 indirim yapalım" cümlesi, kârı üç kez kesmek demektir.

### 9.2 İndirim yetki matrisi

| İndirim / taviz | Onaylayan | Şart |
|---|---|---|
| %0–10 | Satış temsilcisi | Karşılık yazılı olarak teklife işlenir |
| %10–20 | Satış müdürü | Marj tabanı üstünde kalma şartı |
| %20–30 | Bölge direktörü | Çok yıllı taahhüt veya peşin ödeme |
| %30+ | Genel müdür / CFO | Marj tabanı altı — yazılı gerekçe ve stratejik hesap onayı |

### 9.3 Yapısal koruma maddeleri

- **Fiyat kilidi:** Bugün imzalanan fiyat, teslimat gelecek yıla kalsa bile sabit kalır — karşılığında imza bugün atılır.
- **Endeks maddesi:** Çok yıllı sözleşmelerde yıllık artış, TÜFE/ÜFE'ye endeksli. Sabit fiyatlı üç yıllık sözleşme, satıcı için gizli bir indirimdir.
- **True-up maddesi:** Kullanıcı sayısı taahhüdü aşılırsa fark, liste fiyatından faturalanır. Kapsam daraltmasının "sınırsız kullanım" a dönüşmesini engeller.
- **Faz 2 fiyat listesi:** Kapsam dışı bırakılan her modül, teklife "Faz 2 — şu tarihten itibaren geçerli liste fiyatı" olarak yazılır.
- **Geri dönüş yasağı:** Verilen taviz, sözleşme süresi boyunca "yenilemede de geçerli" sayılmaz. Yıllık fiyat, her yenilemede yeniden liste fiyatından başlar.

### 9.4 Sonsuza kadar kaybedilen şey: fiyat çapası

En pahalı taviz, indirimli satılan ilk müşteridir. O müşteri, yenilemede 600.000 TL'yi "zam" olarak görür. Aynı sektördeki diğer alıcılar da kısa sürede o fiyatı öğrenir. Bu yüzden **indirim yerine kapsam, takvim ve ödeme yapısı** ile oynamak, uzun vadede her zaman daha kârlıdır. Literatürdeki ortak vurgu da budur: kapsam esnekliği, indirimden önce gelir ([Strkr](https://strkr.io/answers/handling-price-objections)).

---

## 10. Ölçüm: paketler işe yarıyor mu

| Metrik | Hedef | Neden önemli |
|---|---|---|
| Teklif kabul oranı (paket bazında) | A: %35, B: %30, C: %45 | Hangi yapı gerçekten kapanıyor |
| Ortalama brüt marj | ≥ %62 | Tüm paketlerin karışımı tabanı koruyor mu |
| Pilot → tam kapsam dönüşümü | ≥ %60 (12 ay içinde) | C paketinin asıl kâr kaynağı |
| Taksit tahsilat oranı (vade sonu) | ≥ %95 | B paketinin gizli maliyeti |
| İlk tekliften imzaya kadar geçen süre | Ortalama −15 gün | B ve C hız kazandırıyor mu |
| Taviz başına alınan karşılık oranı | ≥ %80 | "Trade, don't give" disiplini |
| Yenileme fiyatı / ilk yıl fiyatı | ≥ 1,0 | Fiyat çapası erozyonu |

**30 günlük uygulama planı:**
1. Hafta: Marj tabanını ve COGS'u netleştir; indirim yetki matrisini imzalat.
2. Hafta: Üç paketi kendi ürününüzün modülleriyle somutlaştır (hangi modül çıkıyor, hangi çıktı kalıyor).
3. Hafta: Replikleri iki kişilik rol oyunuyla çalış; teşhis sorusunu ezberle.
4. Hafta: Son 20 kaybedilen fırsatı "hangi teşhis, hangi paket" diye etiketle; gerçek dağılımı gör.

---

## 11. Saha kartı (tek sayfa özet)

| | A: Özellik indirimi | B: Aşamalı ödeme | C: Kapsam daraltma |
|---|---|---|---|
| **Ne zaman** | Bütçe var, kapsam fazla; fark < %25 | Nakit bu çeyrek sıkışık, kapsam doğru | Bütçe gerçekten yok; değer kanıtlanmalı |
| **Fiyat** | 420.000 (−%30) | 600.000 (4 taksit) | 180.000 (4 ay) |
| **Marj** | %71 korunur | %54–57 (vade farkına göre) | %53 → genişlemede %77 |
| **Karşılığı** | Faz 2 taahhüdü | Taahhüt + otomatik ödeme | Genişleme maddesi + vaka izni |
| **Ana risk** | Fiyat çapası düşer | Tahsilat riski, nakit | Pilotta kalma |
| **Tek cümlelik açılış** | "Aynı bütçeyle en hızlı sonucu veren çekirdeği ayırdım." | "Fiyatı değil takvimi değiştirelim." | "Kararın büyüklüğünü küçültelim." |

**Asla yapılmayacaklar:**
1. Teşhis sorusunu sormadan paket açmak.
2. Aynı görüşmede üç paketi birden sunmak.
3. Karşılıksız taviz vermek.
4. Marj tabanının altına, yazılı onay olmadan inmek.
5. "Bütçem yok" cümlesini "indirim istiyor" diye okumak.

---

### Kaynaklar

- RevSpire, "How to handle the price objection in sales": https://www.revspire.io/resources/objections/price
- RevTech, "When the buyer says there is no budget": https://revtech.ai/blog/sales-no-budget-objection-diagnosis
- Red Bear Negotiation, "Sales concession strategy: what to trade before you discount": https://www.redbearnegotiation.com/blog/sales-concession-strategy-what-to-trade-before-you-discount
- Fat Wallet Sales, "Deploying the concession ladder": https://fatwalletsales.com/insights/deploying-the-concession-ladder-trade-terms
- Strkr, "Handling price objections: the 5-response framework": https://strkr.io/answers/handling-price-objections
