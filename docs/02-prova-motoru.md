# Prova Motoru — Canlı, Kendini Yenileyen Strateji Döngüsü

## Fikir

Agent gerçek müşteriyle konuşmadan önce prova yapar. **Konuşma başladıktan sonra da provayı bırakmaz.** Müşteriden gelen her gerçek mesajda kendi modelini günceller, o andan itibaren provaları yeniden oynatır ve **sadece bir sonraki mesajı** kesinleştirir. Bu döngü son mesaja kadar sürer.

Kontrol teorisindeki karşılığı *receding horizon / model predictive control*: birkaç adım ileriyi planla, sadece ilk adımı uygula, yeni gözleme göre yeniden planla.

Provalar yerel çalışır (OpenAI + kendi kodumuz). **21 sandbox isteğinden hiçbirini harcamaz.**

## Döngü

```
            ┌───────────────────────────────────────────────────────────┐
            │                                                           │
 Gerçek     ▼                                                           │
 mesaj ─► 1. GÖZLEM: mesajı ayrıştır                                     │
          (niyet, itiraz türü §6.1, kararsızlık §6.2, duygu, satın alma  │
           sinyali, opt-out sinyali, müşterinin tam cümleleri)           │
            │                                                           │
            ▼                                                           │
          2. İNANÇ GÜNCELLEME                                            │
          • Müşteri durumu (profil §7.1, çıkarlar, BATNA tahmini)        │
          • İkiz kalibrasyonu: ikizin tahmini vs gerçek cevap            │
            → "sürpriz skoru"                                           │
            │                                                           │
            ▼                                                           │
          3. STRATEJİ DEĞİŞİM KONTROLÜ                                   │
          Sürpriz yüksek / yeni itiraz / duygu kırılması / satın alma    │
          sinyali → mevcut planı bırak, aramayı genişlet                 │
            │                                                           │
            ▼                                                           │
          4. PROVA (gerçek konuşmanın son hâlinden dallanır)             │
          K aday strateji × M ikiz örneklemi × D tur ileri               │
          (SPIN, LAER, JOLT, MESO, etiketleme, negatif ters satış...)    │
            │                                                           │
            ▼                                                           │
          5. HAKEM: rubrik §8.5 + 20 hata §9 + kurallar (docs/01)        │
          → beklenen değer = P(satış) × doğru bilet − ihlal riski        │
            │                                                           │
            ▼                                                           │
          6. TEK HAMLE: en iyi stratejinin sadece İLK mesajı             │
          → guardrail'ler (H1-H8) → gerçek gönderim                      │
            │                                                           │
            ▼                                                           │
          7. ÖN-PROVA (müşteri cevabını beklerken)                       │
          Olası 3-5 cevap türü için hazır karşı hamle önbelleği          │
            └───────────────────────────────────────────────────────────┘

 Konuşma bittiğinde: post-mortem → ikiz ve segment önsel bilgileri güncellenir
 (bir sonraki müşteri daha iyi başlangıç noktasından başlar)
```

## Strateji değişim tetikleyicileri

| Tetikleyici | Örnek | Tepki |
|---|---|---|
| Yüksek sürpriz | İkiz "fiyat itirazı" bekledi, müşteri "eşimle konuşmam lazım" dedi | Profil yeniden teşhis, arama genişler (K artar) |
| Yeni itiraz türü | Fiyattan güvene geçiş | İtiraz türüne özel strateji ailesi (§6.1) |
| Duygu kırılması | Öfke | Önce sakinleştirme protokolü (§6.6), satış stratejileri askıya alınır |
| Kararsızlık artışı | Sürekli bilgi isteme, erteleme | JOLT'a geçiş (§6.2), seçenek sayısı azalır |
| Satın alma sinyali | "Hangi bileti almalıyım?" | Kapanışa geçiş: teklif (`/quotes`) → açık onay → sipariş |
| Opt-out sinyali | "Bana yazmayın" | **Tüm stratejiler durur**, CRM'e opt-out, kapanış yok |

## Bütçeler

- **Sandbox:** 21 istek, prova ile **hiç** harcanmaz. Sadece gerçek hamle, teklif, sipariş ve CRM yazımında harcanır.
- **Gecikme:** Sesli/metin konuşmada her tur için zaman sınırı var. Arama "anytime" çalışır: süre dolunca o ana kadarki en iyi hamle kullanılır. Ön-prova önbelleği sık durumlarda anında cevap sağlar.
- **LLM maliyeti:** İkiz ve sınıflandırma küçük modelde, strateji üretimi ve hakem büyük modelde.

## Demoda gösterilecekler

- Her gerçek mesajın yanında: kaç prova yapıldı, hangi stratejiler denendi, hangisi neden seçildi (§ referanslarıyla)
- Strateji değişim anları zaman çizelgesinde işaretli
- İkizin tahmin doğruluğu konuşma boyunca artıyor (kalibrasyon grafiği)
