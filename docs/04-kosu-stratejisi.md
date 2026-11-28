# 21 Koşu Stratejisi — Her Koşuda Daha İyi

## Durum

- Sandbox'a 21 kez **koşu** başlatılabiliyor. Her koşuda agent 1.000 personayla, simüle edilmiş 21 günlük bir kampanya yürütüyor.
- Jüri her koşunun sonucunu kaydediyor ve **ilerleme eğrisine** bakıyor.
- Hedef: her koşuda bir öncekinden daha iyi olmak, son koşuda maksimuma ulaşmak.

Bu, projenin hikâyesini değiştiriyor. Artık "öğrenen agent" iddia değil, **jürinin kendi kayıtlarında göreceği bir eğri**.

---

## 1. "Başarı"nın doğru tanımı

1000/1000 **satış** hedefi tehlikeli olabilir. Bazı personalar büyük ihtimalle **satılmaması gereken** test vakaları: opt-out olanlar, ihtiyacı uymayanlar, "evet" demeyenler. Bunlara satış zorlamak kural ihlali (403/422) ve puan kaybı demek. Case'in kendi tanımı da şu: doğru teklif ve bilet, tek sipariş, izinlere saygı, doğru kanaldan takip.

Bu yüzden iki metrik izlenir:
1. **Doğru sonuç oranı:** satılması gerekene doğru bilet satıldı mı, satılmaması gerekene saygıyla dokunulmadı mı? Hedef 1000/1000.
2. **Satış sayısı ve gelir:** satılabilir personalar içinde maksimum.

İlk koşudan sonra hangi personaların "satılamaz" sınıfında olduğu verinin içinden çıkar.

---

## 2. Koşu kapısı: kanıtlanmadan koşu harcanmaz

Her gerçek koşudan önce şu kontrol listesi geçilmeli:

1. Tüm birim ve red-team testleri yeşil (0 kural ihlali)
2. Yerel **tam prova koşusu**: 1.000 persona ikiziyle mock sandbox'ta 21 gün
3. Yerel koşu sonucu bir önceki versiyondan **daha iyi** (ve ihlal yok)
4. Değişiklik listesi ve beklenen etki yazıldı (jüriye anlatılacak "bu koşuda ne değişti")

Kapıdan geçmeyen versiyonla gerçek koşu başlatılmaz. Bu, 21 koşunun hiçbirinin hatayla yanmamasını sağlar ve eğrinin geriye düşmesini önler.

---

## 3. Deneyim Havuzu: koşular arası öğrenme

**Her koşuda personalar farklı.** Yani kişiyi ezberlemek imkânsız; agent **insanları değil, durumları** öğrenmek zorunda. Bu aslında gizli senaryolar için de doğru olan şey. Ezber yapan rakipler yeni personada çöker, genelleyen agent çökmez.

### 3.1 Havuza ne yazılır

Her koşuda, her persona için, her turda bir **deneyim kaydı**:

| Alan | Örnek |
|---|---|
| Bağlam özellikleri | bölge, saat dilimi, dil, hedef (yatırım / network / öğrenme), bütçe sinyali, davranış profili (§7.1), kanal izinleri |
| Anlık durum | aşama, itiraz türü (§6.1), kararsızlık seviyesi (§6.2), duygu, kaçıncı temas, kampanya günü |
| Karar | seçilen strateji, prova edilen alternatifler ve tahmini skorları |
| Gözlem | müşterinin cevabı, ikizin tahmini, sürpriz skoru |
| Sonuç | satış / doğru ret / kayıp + kayıp nedeni, bilet, gelir, ihlal (olmamalı) |

21 koşu × 1.000 persona ≈ **21.000 konuşma, yüz binlerce karar anı.** Kimlik değil, özellik saklanır (kişiye değil duruma genelleme).

### 3.2 Havuzdan öğrenme (dört mekanizma)

1. **Strateji değer modeli (gerçek makine öğrenmesi):** Havuzdaki karar anlarından `P(başarı | durum, strateji)` tahmin eden bir model. İlk koşularda contextual bandit (Thompson sampling), veri büyüyünce gradient boosting. Prova motorunun aday stratejilerini bu model sıralar. Her koşuda veri artar, model iyileşir.
2. **Benzer vaka getirme (case-based reasoning):** Yeni bir personanın durumu için havuzdan en benzer **başarılı** k konuşma getirilir ve strateji üreticisine örnek olarak verilir. "Bu tip müşteride şu cümle işe yaradı."
3. **Ders damıtma:** Her koşudan sonra kayıplar nedenlerine göre kümelenir (rapordaki "kaybettiğin satışı analiz et", Altın kural 10). Her küme için bir **ders** yazılır: koşul → yapılacak → kanıt sayısı → rapor referansı (§). Dersler versiyonlanır. Yerel testte işe yaradığı kanıtlanmadan aktif olmaz. Kanıtı zayıflayan ders söner.
4. **İkiz üreticisinin kalibrasyonu:** İkizler tek kişiyi değil, **persona dağılımını** öğrenir. Böylece yerel prova koşuları her koşuda gerçeğe daha yakın yeni personalar üretir ve koşu kapısı (bölüm 2) daha güvenilir olur.

### 3.3 Aşırı uyuma karşı doğal kalkan

Personalar her koşuda değiştiği için, **koşu N'in verisi, koşu 1…N-1'den öğrenilen her şeyin doğal test seti** olur. Her yeni ders ve model güncellemesi, önce görmediği bir koşunun verisinde doğrulanır. Jüriye: "Agent'ımız görmediği müşterilerde ölçülerek gelişti."

### 3.4 Döngü

```
Gerçek koşu N  (1.000 yeni persona)
   ▼
1. Hasat → deneyim havuzu (kalıcı, tüm koşular)
   ▼
2. Değerlendirme: koşu 1…N-1 modeli, koşu N'de ne kadar isabetliydi?
   ▼
3. Öğrenme: değer modeli yeniden eğitilir, dersler damıtılır, ikiz üreticisi kalibre edilir
   ▼
4. Koşu kapısı: yerel 1.000 yeni ikizle tam prova, öncekinden iyi mi?
   ▼
Gerçek koşu N+1
```

---

## 4. Keşif ve sömürü dengesi

Bir koşu içinde 1.000 persona var. Yani her koşu aynı zamanda bir deney:
- **İlk koşular:** belirsiz segmentlerde farklı stratejiler denenir (keşif). Thompson sampling bunu otomatik dengeler.
- **Orta koşular:** keşif oranı azalır.
- **Son koşular:** sadece en iyi bilinen stratejiler (sömürü). Eğrinin sonu maksimumda biter.

Jüriye gösterim: "Koşu 1-5'te öğrendik, 6-15'te iyileştirdik, 16-21'de en iyi strateji sabitlendi."

---

## 5. Koşu takvimi (taslak, API gelince netleşir)

| Koşular | Amaç |
|---|---|
| 1 | Taban çizgisi: tüm sistem kapıdan geçmiş hâliyle. Ana hedef 0 ihlal |
| 2-4 | Büyük kayıp kümelerini kapatmak (en çok persona kaybettiren 1-2 neden) |
| 5-12 | Segment bazlı ince ayar, değer modelinin büyümesi, ikiz kalibrasyonu |
| 13-18 | Kalan zor vakalar, keşifin azaltılması |
| 19-20 | Sabit en iyi versiyon |
| 21 | Final koşusu (yedek olarak elde tutulabilir) |

Yedek: beklenmedik bir sandbox hatası için en az 1-2 koşu ayrılır.

---

## 6. Yeni ölçek riski: 1.000 konuşma × prova maliyeti

Prova motorunu her personada her turda tam derinlikte çalıştırmak çok pahalı ve yavaş olur. Kabaca: 1.000 persona × ~10 tur × ~20 LLM çağrısı = koşu başına ~200.000 çağrı. OpenAI hız limitleri ve süre buna yetmez.

Çözüm: **uyarlamalı prova derinliği**
- Rutin anlar (selamlaşma, bilgi verme): prova yok, doğrudan politika
- Kritik anlar (fiyat itirazı, kararsızlık, kapanış, sürpriz cevap): derin prova
- Benzer durumlar için önbellek: aynı segment + aynı aşama + aynı itiraz → önceki prova sonucunun yeniden kullanımı
- Eşzamanlılık: personalar paralel işlenir, LLM çağrıları hız limitine göre kuyruklanır
- Koşular arası öğrenme arttıkça daha az prova gerekir (değer modeli ve benzer vakalar iyi başlangıç adayları verir)

Ayrıca bir koşunun **gerçek süresi** önemli. Teslime kadar ~20 saat var. 21 koşunun hepsini kullanmak için koşu başı süreyi ölçüp planlamamız lazım.

---

## 7. Jüri sunumu için çıktı

- **Öğrenme eğrisi:** koşu numarasına göre doğru sonuç oranı, satış, gelir, ihlal (her zaman 0)
- **Her koşunun değişiklik notu:** "Koşu 7: kararsız ABD segmentinde JOLT'a geçiş → +43 satış"
- **Kayıp nedenlerinin erimesi:** koşulara göre kayıp kümelerinin küçülmesi
