# İndirim Talep Etmeyen Müşteride Müzakere Rehberi
### Karar Ağacı, Proaktif Soru Kalıpları, Değer Vurgulama ve Marj Koruma

---

## 1. Temel Fikir: Sessizlik Fiyat Değil, Belirsizliktir

İndirim talep etmeyen müşteri "kolay müşteri" değildir. İki farklı şey olabilir:

| Görünen | Gerçekte olan | Sonuç |
|---|---|---|
| Fiyata itiraz etmiyor | Değeri henüz içselleştirmedi | Sonradan "bir düşünelim" |
| Fiyata itiraz etmiyor | Alternatif maliyeti zaten hesapladı | Hızlı kapanış, indirim gerekmez |
| Fiyata itiraz etmiyor | Karar verici değil, sadece bilgi topluyor | Uzayan döngü |
| Fiyata itiraz etmiyor | İtirazını satın alma sürecine saklıyor | Son dakika fiyat baskısı |

Bu yüzden rehberin amacı **fiyatı savunmak değil**, üç şeyi müzakere masasında netleştirmektir:

1. **Değer teyidi** — Müşteri hangi sonucu satın aldığını kendi cümlesiyle söyledi mi?
2. **Karar haritası** — Kim, neyi, hangi kritere göre onaylayacak?
3. **Karşılıklılık** — Her esneklik bir karşılıkla eşleşti mi?

> **Altın kural:** İndirim gündeme gelmeden indirim konuşulmaz, indirim gündeme gelirse kapsam ya da taahhüt konuşulur. Rehberin tamamı bu kuralın uygulamasıdır.

---

## 2. Karar Ağacı

### 2.1 Görsel akış

```mermaid
flowchart TD
    A[Görüşme açıldı: indirim talebi YOK] --> B{Hazırlık tamam mı?<br/>Değer dosyası · Taban çizgi<br/>Taviz bütçesi · Walk-away}
    B -- Hayır --> B1[Hazırlığı tamamla,<br/>görüşmeyi başlatma]
    B -- Evet --> C{İlk 10 dakikada<br/>hangi sinyal geldi?}

    C -- Teknik/operasyonel sorular,<br/>fiyat hiç açılmadı --> D1[DEĞER KEŞFİ]
    C -- Fiyat uygun / bütçeye uyuyor<br/>dendi --> D2[KAPANIŞA GEÇ]
    C -- Rakip veya alternatif<br/>ima edildi --> D3[KONUMLANDIRMA]
    C -- Bütçe onayı, satın alma,<br/>CFO devrede --> D4[SÜREÇ YÖNETİMİ]
    C -- Sessizlik / yavaşlama /<br/>hayalet --> D5[YENİDEN TEMAS]

    D1 --> E1[Bölüm 3: Değer keşif soruları<br/>Bölüm 4: ROI sayısallaştırma]
    D2 --> E2[Bölüm 4: Değer özeti<br/>Bölüm 6: Kapanış cümlesi]
    D3 --> E3[Bölüm 4: Alternatif maliyet çapası<br/>Bölüm 5: Kapsam-esneklik]
    D4 --> E4[Bölüm 5: Taviz bütçesi ve onay eşiği<br/>Bölüm 7: Senaryo 6-8]
    D5 --> E5[Bölüm 7: Senaryo 4<br/>Bölüm 6: Yeniden temas]

    E1 --> F{Müşteri değeri<br/>kendi cümlesiyle<br/>tekrarladı mı?}
    E2 --> G[Fiyatı sabit tut,<br/>taahhüt al]
    E3 --> H{İndirim<br/>gündeme geldi mi?}
    E4 --> H
    E5 --> H

    F -- Evet --> G
    F -- Hayır --> F1[Değeri geri yansıt:<br/>'Sizin söylediğiniz gibi...'] --> F

    H -- Evet --> I{Hangi tür talep?}
    H -- Hayır --> J[Sessizliği koru,<br/>kapanış sorusunu sor]

    I -- Doğrudan fiyat --> K[Kapsamı ayır:<br/>fiyat sabit, kapsam esnek]
    I -- Dolaylı ima --> L[Dolaylı talebi açık talebe çevir,<br/>sonra karşılık iste]
    I -- Rakip kıyası --> M[Toplam sahip olma maliyeti<br/>ve risk farkını göster]

    K --> N{Karşılık alındı mı?<br/>süre · hacim · ön ödeme<br/>referans · kapsam daraltma}
    L --> N
    M --> N

    N -- Evet --> O[Marj korunur:<br/>taviz kaydı + sözleşmeye işle]
    N -- Hayır --> P[Marj tabanına in:<br/>walk-away veya erteleme]

    O --> Q[Kapanış: sonraki adım + tarih]
    P --> Q
```

### 2.2 Adım adım metin hâli

**Adım 0 — Hazırlık (görüşme öncesi)**

| Hazırlık kalemi | Ne olmalı | Yoksa |
|---|---|---|
| Değer dosyası | 3 sayısal sonuç, 1 vaka, 1 risk karşılığı | Görüşmeye girme |
| Müşterinin taban çizgisi | Mevcut süreç maliyeti / hacim / süre | Keşif sorusuyla aç |
| Taviz bütçesi | Yüzde ve mutlak tutar üst sınırı | Belirle, yoksa taviz verme |
| Karşılık listesi | Bu müşteriden alınabilecek 4 şey | Boş masaya oturma |
| Walk-away | Minimum kabul edilebilir marj | Pazarlık edilemez |

**Adım 1 — Sinyal oku.** Görüşmenin ilk 10 dakikasında müşterinin hangi kategoride olduğunu belirle: değer keşfi, kapanış, konumlandırma, süreç yönetimi, yeniden temas. Kategori belirsizse varsayılan **değer keşfi**dir; çünkü erken fiyat konuşması marjı düşürür.

**Adım 2 — Soru sor, sunum yapma.** Keşif aşamasında konuşma süresinin en az %60'ı müşteride olmalı. Her cevaptan sonra "bunu biraz açar mısınız?" ile bir katman daha in.

**Adım 3 — Değeri sayısallaştır.** Müşterinin verdiği rakamları kullanarak yıllık etkiyi hesapla ve yüksek sesle kur: "Yani ayda 40 saat × 6 kişi × saat maliyeti ≈ yıllık X. Bizim maliyetimiz bunun şu kadarı."

**Adım 4 — Değeri geri yansıt.** Müşterinin kendi kelimeleriyle: "Sizin söylediğiniz gibi, asıl sorun raporlama gecikmesi ve bunun müşteri kaybına etkisi. Doğru mu anladım?"

**Adım 5 — Fiyatı çerçevele, sonra sor.** Fiyatı tek başına söyleme; "şu kapsam, şu sonuç, şu süre" üçlüsüyle birlikte ver. Ardından sessiz kal.

**Adım 6 — İtiraz gelirse sınıflandır.** Doğrudan fiyat / dolaylı ima / rakip kıyası. Her birinin cevabı farklıdır (Bölüm 5).

**Adım 7 — Her esnekliği karşılıkla eşleştir.** Karşılık yoksa esneklik yok. Karşılık varsa taviz kaydına yaz ve sözleşmeye işle.

**Adım 8 — Kapanışı netleştir.** Tarih, imza sahibi, sonraki adım. "Fiyat dışında netleşmesi gereken ne kaldı?"

---

## 3. Proaktif Soru Kalıpları

Sorular müşteriyi köşeye sıkıştırmak için değil, **değeri müşterinin ağzından duymak** için. Her kalıp, hedeflediği cevap türüyle birlikte verilmiştir.

### 3.1 Maliyet-of-inaction (yapmama maliyeti)

| Soru | Ne açığa çıkarır |
|---|---|
| "Bu sorun 12 ay daha aynı şekilde devam ederse, sizin için ne değişir?" | Aciliyet ve kayıp büyüklüğü |
| "Geçen yıl bu süreç size kaç saat kaybettirdi, tahmini?" | Ölçülebilir taban çizgisi |
| "Bu işi bugün manuel yapan ekibiniz başka ne yapabilirdi?" | Fırsat maliyeti |
| "Bu konu yönetim toplantılarında kaç kez gündeme geldi?" | Örgütsel öncelik |

### 3.2 Başarı ve karar kriteri

| Soru | Ne açığa çıkarır |
|---|---|
| "Sizin için iyi bir sonuç nasıl görünür — hangi sayı değişirse başarılı sayarsınız?" | Değer metriği |
| "Bu yatırımın kendini kaç ayda ödemesi sizin için makul?" | Geri ödeme beklentisi |
| "Karar verirken fiyat dışında hangi iki kritere bakacaksınız?" | Karar ağırlıkları |
| "Bu proje başarısız olsa, en olası neden ne olurdu?" | Risk haritası |

### 3.3 Kapsam ve netleştirme

| Soru | Ne açığa çıkarır |
|---|---|
| "Mutlaka dahil olması gereken üç şey ne?" | Zorunlu kapsam |
| "Neyi ilk fazda erteleyebiliriz?" | Kapsam esnekliği (marj alanı) |
| "Bugün hangi işi bizden alıyorsunuz, hangisini kendiniz yapmaya devam edeceksiniz?" | Sınır ve beklenti |
| "Bunu kaç lokasyon / kaç kullanıcı ile başlatmayı düşünüyorsunuz?" | Hacim ve büyüme potansiyeli |

### 3.4 Bütçe ve süreç (fiyat sormadan)

| Soru | Ne açığa çıkarır |
|---|---|
| "Bu yıl için ayırdığınız bütçe kalemi hangi başlık altında?" | Bütçe sahibi |
| "Onay süreci sizde mi bitiyor, yoksa finans tarafı da bakıyor mu?" | Karar haritası |
| "Geçen yıl benzer bir yatırımı hangi gerekçeyle onayladınız?" | Onay dili (aynı dili kullan) |
| "Bütçeyi iki yıla yaymak işinizi kolaylaştırır mı?" | Ödeme yapısı esnekliği |

### 3.5 Taahhüt ve genişleme

| Soru | Ne açığa çıkarır |
|---|---|
| "Bunu 12 aylık bir yol haritası olarak düşünürsek, ikinci yıl nereye varmak istersiniz?" | Uzun vadeli değer, yenileme |
| "İlk 90 günde hangi sonucu görürseniz ekibe yaymayı düşünürsünüz?" | Genişleme tetikleyicisi |
| "Sizin gibi bir ekipte bu sonucu gören başka kim var?" | Referans ve yayılma |
| "Pilot sonrası tam kapsama geçiş için hangi koşul gerekiyor?" | Koşullu taahhüt |

### 3.6 Fiyatı konuşurken kullanılan üç soru

1. **Çapa sorusu:** "Bütçe aralığınızı paylaşırsanız, kapsamı ona göre optimize edebiliriz — hangi aralık sizin için gerçekçi?" *(yalnızca kapsam tanımlandıktan sonra)*
2. **Karşılık sorusu:** "Bu rakamı sizin için çalışır hâle getirebilirim; karşılığında 24 aylık taahhüt ya da peşin ödeme mümkün mü?"
3. **Kapatma sorusu:** "Fiyat dışında netleşmesi gereken bir şey var mı? Yoksa sözleşmeyi bu hafta hazırlayabilir miyim?"

---

## 4. Değer Önerisini Vurgulama Yöntemleri

### 4.1 Değer denklemi

Müşteri fiyatı değil, **net değeri** satın alır:

\[
\text{Net Değer} = (\text{Kazanç} \times \text{Gerçekleşme Olasılığı}) - (\text{Fiyat} + \text{Geçiş Maliyeti} + \text{Risk Primi})
\]

Marjı korumanın yolu fiyatı düşürmek değil, sağ taraftaki iki kalemi küçültmek ya da soldaki kazancı büyütmektir:
- Geçiş maliyeti → onboarding desteği, hazır entegrasyon, eğitim (fiyat değil, hizmet ver)
- Risk primi → SLA, pilot çıkış koşulu, garanti (fiyat değil, güvence ver)
- Kazanç → ölçüm, vaka, referans (fiyat değil, kanıt ver)

### 4.2 Üç katmanlı değer anlatısı

| Katman | Müşteri sorusu | Cevap malzemesi |
|---|---|---|
| Operasyonel | "Günüm nasıl değişir?" | Saat, adım, hata oranı |
| Finansal | "Ne kadar kazandırır?" | ROI, geri ödeme süresi, birim maliyet |
| Stratejik | "Bana ne kazandırır?" | Risk azaltma, uyum, itibar, ölçeklenebilirlik |

Aynı görüşmede üçünü de sırayla kullan. Karar verici genellikle üçüncü katmanda, satın alma ise ikincide ikna olur.

### 4.3 Yedi somut teknik

1. **Sayısallaştırma.** "Ayda 40 saat" deme, "yılda 480 saat ≈ 1,2 tam zamanlı kişi" de.
2. **Birim ekonomi.** Toplam fiyat yerine "kullanıcı başına günlük X" gibi ölçekle; karşılaştırma zeminini değiştir.
3. **Alternatif maliyet çapası.** Rakibin fiyatıyla değil, müşterinin alternatifiyle kıyasla: bir işe alım, bir yıllık manuel süreç, bir kesinti.
4. **Kayıp çerçevesi (ölçülü).** Kazancı anlat, sonra aynı şeyi kayıp olarak tekrarla: "Bu 6 ay gecikirse, kaçan X kadar." Abartma; bir kez kullan.
5. **Müşterinin cümlesini geri yansıtma.** Değeri sen söyleme, onun söylediğini onaylat: "Yani asıl mesele hız değil, hata maliyeti."
6. **Kanıt eşleştirme.** "Sizinle aynı büyüklükteki bir müşteride şu sonuç çıktı" — sektör, ölçek ve problem eşleşmeli.
7. **Üç seçenekli çerçeve.** Temel / önerilen / geniş. Önerilen paketi ortaya koy; çapa üstte kalsın. İndirim gündeme gelirse seçenek değiştir, fiyat değil.

### 4.4 Değer özeti (kapanış öncesi 30 saniye)

> "Konuştuklarımızı toparlayayım: bugün ayda 40 saat kaybediyorsunuz, hata maliyeti yılda yaklaşık X, ve ikinci çeyrekte denetim var. Bizim çözüm bu üçünü aynı anda kapatıyor; maliyeti bunun şu kadarı ve 4 ayda geri dönüyor. Sizin için kritik olan denetim tarihi, doğru mu?"

Bu cümleden sonra fiyat savunması gerekmez; müşteri kendi gerekçesini duyar.

---

## 5. Marj Koruma Taktikleri

### 5.1 Taviz yerine takas

Her esneklik bir **karşılık** ister. Karşılık yoksa esneklik yok.

| Verilen | İstenen karşılık | Marj etkisi |
|---|---|---|
| %5 fiyat esnekliği | 24 ay taahhüt | Sabit maliyet yayılımı, CAC düşer |
| %5 fiyat esnekliği | Peşin ödeme / 15 gün vade | Finansman maliyeti düşer |
| Kapsam daraltma | Sonraki faz taahhüdü | Marj oranı korunur |
| Ek hizmet (eğitim, entegrasyon) | Vaka çalışması + 2 referans | Pazarlama maliyeti düşer |
| Fiyat sabit + ücretsiz pilot | 90 günde tam kapsama kararı | Satış döngüsü kısalır |
| Esneklik yok | Hızlı imza, yıl sonu kapanışı | Marj tam korunur |

### 5.2 Sekiz koruma kuralı

1. **İlk hamleyi yapma.** İndirimden ilk bahseden taraf olma. Müşteri fiyatı sorgulamadıysa fiyatı savunmaya geçme.
2. **Fiyatı kapsama bağla.** "Şu fiyat, şu kapsam" — asla çıplak rakam verme. Kapsam değişirse fiyat da değişir; fiyat değişirse kapsam da.
3. **Sessizliği kullan.** Fiyatı söyledikten sonra 5 saniye sus. İlk konuşan genellikle indirim veren olur.
4. **Yüzde değil, mutlak tutar konuş.** "%10" soyuttur; "yılda 12.000" somuttur ve taviz bütçesini kontrol eder.
5. **Tek seferde tek taviz.** Paket hâlinde taviz verme; her tavizi ayrı bir karşılıkla eşleştir.
6. **Merdiveni baştan tanımla.** Hangi sırayla ne verebileceğini önceden yaz. Doğaçlama yapan satıcı marj kaybeder.
7. **Onay eşiği koy.** Yüzde X'in üzerindeki her esneklik yönetici onayına gider. Bu, "ben yetkili değilim" demenin profesyonel hâlidir.
8. **Walk-away'i koru.** Minimum marjın altına inen anlaşma, sonraki tüm yenilemelerin çıpası olur. Kaybetmek, yanlış fiyatla kazanmaktan ucuzdur.

### 5.3 Dolaylı talebi açığa çıkarma

Müşteri çoğu zaman "indirim istiyorum" demez; şöyle der: *"Bütçemiz biraz sıkışık"*, *"Bir düşünelim"*, *"Rakip de bakıyoruz"*, *"Biraz daha iyi bir rakam olsaydı"*.

Cevap kalıbı — üç adım:

1. **Yansıt:** "Bütçe tarafında bir sıkışma olduğunu duyuyorum."
2. **Aç:** "Bu, toplam tutarla mı ilgili, yoksa bu yılki nakit çıkışıyla mı?"
3. **Karşılıkla bağla:** "Toplam tutarsa kapsamı birlikte ayarlayalım; nakit çıkışıysa ödeme planını yıllara yayalım. Hangisi sizin için daha kolay?"

Böylece indirim yerine **yapı** satarsın; marj oranı korunur.

### 5.4 Söylenmemesi gerekenler

- "Sizin için bir şeyler yapabilirim." (davetsiz indirim)
- "Normalde şu kadar ama..." (çıpa düşürme)
- "Patronuma sorayım." (yetki kaybı; yerine "bu kapsam için onay eşiğim şu")
- "Rakip ne veriyor?" (fiyat yarışına giriş)
- "Bu ay kotayı doldurmam lazım." (pazarlık gücünü sıfırlar)

---

## 6. Kapanış Kalıpları

| Durum | Cümle |
|---|---|
| Değer teyit edildi, itiraz yok | "Fiyat dışında netleşmesi gereken bir şey var mı? Yoksa sözleşmeyi bu hafta hazırlayayım." |
| Müşteri düşünüyor | "Hangi bilgiyi netleştirirsek karar kolaylaşır — fiyat mı, kapsam mı, risk mi?" |
| Onay süreci devrede | "Finansın soracağı üç soruyu birlikte cevaplayalım; iş gerekçesini ben yazayım." |
| Sessizlik | "Sizin için en büyük belirsizlik ne?" |
| İndirim ima edildi | "Rakamı çalışır hâle getirebilirim; karşılığında taahhüt süresini konuşabilir miyiz?" |
| Erteleme | "Bugün imzalamazsak, altı ay sonra hangi maliyet birikecek?" |

---

## 7. Senaryo Rehberi

Her senaryo: durum → risk → ilk cümle → sorular → değer vurgusu → marj taktiği → kaçınılacak → kapanış.

### Senaryo 1 — Fiyatı hiç açmıyor, sadece özellik soruyor

- **Durum:** Teknik detaylarda derinleşiyor, fiyat sayfasını geçiyor.
- **Risk:** Fiyatı duyunca şok olup döngüyü uzatması; sonradan sert itiraz.
- **İlk cümle:** "Bu üç özelliği sordunuz; bunlar genelde hangi problemi çözmek için isteniyor, sizde nasıl bir ihtiyaç var?"
- **Sorular:** "Bu özellik olmadan bugün ne yapıyorsunuz?" / "Hangi sonucu görürseniz işe yaradığını düşünürsünüz?"
- **Değer:** Özellik listesi değil, sonuç cümlesi. Her özelliği bir saat/hata/risk rakamına bağla.
- **Marj taktiği:** Fiyatı erken söyleme; kapsam netleşince üç seçenekli yapıyla sun.
- **Kaçınılacak:** "Fiyatımız şu" diye erken çıpa vermek.
- **Kapanış:** "Bu kapsamla ilerlersek ilk 90 günde hangi metriği görmek istersiniz?"

### Senaryo 2 — "Fiyat makul / bütçemize uyuyor" diyor

- **Durum:** En değerli an; kapanışa geçilmediği sürece risk artar.
- **Risk:** Fazla konuşup yeni itiraz yaratmak; ya da kendiliğinden indirim vererek marj yakmak.
- **İlk cümle:** "Bunu duymak iyi. O hâlde kapsamı son kez teyit edip takvimi konuşalım."
- **Sorular:** "Onay sizde mi tamamlanıyor?" / "Başlangıç için hangi tarih sizin için kritik?"
- **Değer:** Kısa özet + tek kanıt. Uzatma, kanıtı çoğaltma.
- **Marj taktiği:** İndirim yok. Fiyat sabit; hız ve uygulama desteği ile değer ekle.
- **Kaçınılacak:** "Sizin için %5 yapabilirim" refleksi.
- **Kapanış:** "Cuma imza, pazartesi kick-off — uygun mu?"

### Senaryo 3 — "Rakip daha ucuz" diyor, indirim istemiyor

- **Durum:** Kıyas yapıyor, henüz talep yok. Talebe dönüşme riski yüksek.
- **Risk:** Fiyat yarışına girip marjı eritmek ya da savunmaya geçip güven kaybetmek.
- **İlk cümle:** "Anladım. Rakip teklifin hangi kapsamı içerdiğini birlikte kıyaslayabilir miyiz?"
- **Sorular:** "Ucuz olan teklifte hangi üç şey eksik?" / "Geçiş ve eğitim maliyeti hesaba girdi mi?"
- **Değer:** Toplam sahip olma maliyeti + risk farkı. Parça fiyat değil, 3 yıllık maliyet.
- **Marj taktiği:** Fiyatı düşürme; farkı **kapsam** ve **risk** üzerinden tanımla. Gerekirse kapsam daraltarak fiyat seçeneği sun.
- **Kaçınılacak:** Rakibi kötülemek; "onlar da şunu yapamıyor" demek.
- **Kapanış:** "Fiyat farkı kapanmıyorsa kapsamı birlikte sadeleştirelim; hangi üç şey sizin için vazgeçilmez?"

### Senaryo 4 — Sessizlik / yanıt gecikmesi

- **Durum:** Görüşme iyi geçti, sonra 10 gün sessizlik.
- **Risk:** Kontrolü kaybetmek, döngünün ölmesi.
- **İlk cümle (e-posta):** "Geçen görüşmede öne çıkan üç başlığı özetledim; yanlış anladığım bir şey varsa düzeltmek isterim."
- **Sorular:** "Karar tarafında yeni bir bilgi mi oluştu?" / "Süreçte hangi adımda takıldık?"
- **Değer:** Yeni bilgi değil, hatırlatma. Özet + tek somut sonuç.
- **Marj taktiği:** Sessizlikte indirim teklif etme; zamanı değil kapsamı kaldıraç yap.
- **Kaçınılacak:** "Hatırlatmak istedim, indirim yapabiliriz" mesajı.
- **Kapanış:** "Salı 15:00 kısa bir kontrol görüşmesi koyalım mı? 15 dakika yeter."

### Senaryo 5 — Dolaylı indirim iması ("biraz daha iyi bir rakam")

- **Durum:** Açık talep yok, ama kapı aralık.
- **Risk:** İlk rakamı vermek; sonra her turda tekrar istenmesi.
- **İlk cümle:** "Rakamı sizin için çalışır hâle getirmek isterim. Hangisi daha kritik: toplam tutar mı, bu yılki nakit çıkışı mı?"
- **Sorular:** "Bütçe kalemi sabit mi, esnek mi?" / "Ödeme planı esnekliği işinizi görür mü?"
- **Değer:** Aynı değeri daha uygun yapıda sun; değeri yeniden anlatma.
- **Marj taktiği:** Yapı sat, oran satma: 24 ay taahhüt, peşin ödeme, faz bölme.
- **Kaçınılacak:** Soruyu cevapsız bırakıp doğrudan indirim vermek.
- **Kapanış:** "Bu yapıyla marjı koruyup size de alan açabiliyorum; onaylayalım mı?"

### Senaryo 6 — Bütçe onayı / satın alma / CFO devrede

- **Durum:** Kullanıcı ikna, ama karar başka birinde.
- **Risk:** İş gerekçesi senin yerine onlar tarafından yazılır; fiyat tek başına tartışılır.
- **İlk cümle:** "Finansın bakacağı üç soruyu tahmin edeyim, birlikte cevaplayalım."
- **Sorular:** "Onay için hangi formatta doküman gerekiyor?" / "Geçen yıl hangi gerekçe işe yaradı?"
- **Değer:** Tek sayfalık iş gerekçesi: problem, ölçüm, ROI, risk, geri ödeme süresi.
- **Marj taktiği:** Fiyatı kapsamla ve ROI ile birlikte sun; çıplak fiyat satın almaya gitmesin.
- **Kaçınılacak:** "Finans anlamaz" tavrı; indirimle sorunu kapatma.
- **Kapanış:** "Gerekçeyi ben yazayım, siz gözden geçirin; perşembe gönderelim mi?"

### Senaryo 7 — Mevcut müşteri yenilemesi ve fiyat artışı

- **Durum:** İndirim istemiyor, ama artışa da hazır değil.
- **Risk:** Artışı savunurken değeri hatırlatmayı atlamak.
- **İlk cümle:** "Bu yıl birlikte hangi sonuçları aldık, önce onu toparlayalım."
- **Sorular:** "Geçen yıl hangi beklenti karşılandı, hangisi karşılanmadı?" / "Bu yıl hangi ek kapsamı istiyorsunuz?"
- **Değer:** Teslim edilen sonuç + yeni kapsam. Artış, yeni değerle eşleşmeli.
- **Marj taktiği:** Artışı kapsam artışıyla paketle; esneklik istiyorsa süre uzat.
- **Kaçınılacak:** Artışı özür diler gibi sunmak; eski fiyatı "kampanya" diye uzatmak.
- **Kapanış:** "Yeni kapsamla 24 ay devam edelim; fiyatı bu dönem için sabitleyelim."

### Senaryo 8 — Kapsam/hacim artışı talebi

- **Durum:** İndirim değil, "bunu da ekleyelim" talebi. Marj için en riskli sessiz erozyon.
- **Risk:** Ücretsiz kapsam genişlemesi; sonraki tüm taleplerin çıpası.
- **İlk cümle:** "Ekleyebiliriz. Bunun kapsam ve fiyat etkisini birlikte hesaplayalım."
- **Sorular:** "Bu ek, hangi sonucu hızlandırıyor?" / "Bunun yerine neyi erteleyebiliriz?"
- **Değer:** Ek kapsamın kendi ROI'si; mevcut pakete yapıştırma değil.
- **Marj taktiği:** Takas: ek kapsam → süre uzatma veya hacim taahhüdü. Ücretsiz ek yok.
- **Kaçınılacak:** "Bu seferlik hallederiz" demek.
- **Kapanış:** "Ekleme şu farkla gelir; 12 ay yerine 24 ay olursa farkı absorbe edebilirim."

---

## 8. Hızlı Referans Kartı

| Müşteri sinyali | İlk hamle | Marj kuralı |
|---|---|---|
| Sadece özellik soruyor | Değer keşfi sorusu | Fiyatı erken söyleme |
| "Fiyat uygun" | Kapanışa geç | İndirim yok |
| "Rakip ucuz" | Kapsam kıyası | TCO ve risk farkı |
| Sessizlik | Özet + kısa toplantı | İndirimle geri dönme |
| "Biraz daha iyi rakam" | Yapı sorusu | Taahhüt/nakit karşılığı |
| Onay süreci | İş gerekçesi | Çıplak fiyat gönderme |
| Yenileme | Sonuç özeti | Artışı kapsamla paketle |
| Kapsam artışı | Etki hesabı | Ücretsiz ek yok |

---

## 9. Uygulama ve Ölçüm

**İlk 30 gün**
1. Hafta: 5 kişilik ekiple karar ağacını tek sayfaya indir; taviz bütçesi ve onay eşiklerini yazılı hâle getir.
2. Hafta: Son 20 kaybedilen/kazanılan anlaşmayı "hangi sinyal, hangi hamle" diye etiketle.
3. Hafta: Soru bankasını CRM'e alan olarak ekle; her görüşmede en az 4 keşif sorusu zorunlu.
4. Hafta: İlk sonuçları ölç ve taviz kaydını gözden geçir.

**Ölçülecek metrikler**

| Metrik | Tanım | Hedef |
|---|---|---|
| Davetsiz indirim oranı | Müşteri istemeden verilen taviz / toplam anlaşma | %0 |
| Taviz karşılık oranı | Karşılık alınan taviz / toplam taviz | ≥ %80 |
| Ortalama sözleşme değeri | Dönem içi ACV | +%5–10 |
| Brüt marj | Anlaşma bazında | Taban çizgisinin altına inmemeli |
| Değer teyidi oranı | Değeri müşteri kendi cümlesiyle tekrarladığı görüşme oranı | ≥ %70 |
| Döngü süresi | İlk temastan imzaya | Kısalma |

**Takım ritüeli:** Her hafta 20 dakika "taviz gözden geçirmesi". Sorulan tek soru: *Bu hafta ne verdik, karşılığında ne aldık?*

---

## 10. Tek Sayfalık Özet

1. İndirim talebi yoksa, sorun fiyat değil belirsizliktir — belirsizliği soruyla kapat.
2. Konuşmanın %60'ı müşteride olsun; her cevapta bir katman daha in.
3. Değeri müşterinin rakamlarıyla hesapla, onun cümlesiyle geri yansıt.
4. Fiyatı kapsam, sonuç ve süre üçlüsüyle ver; çıplak rakam verme.
5. İlk tavizi sen teklif etme; sessizliği araç olarak kullan.
6. Her esneklik bir karşılık ister: süre, hacim, nakit, referans, kapsam.
7. Yapı sat, oran satma.
8. Walk-away çizgisini koru; yanlış fiyatla kazanmak, kaybetmekten pahalıdır.
