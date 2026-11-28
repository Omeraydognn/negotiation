# Gerçek Sandbox Testi — Runbook

Bu sayfa gerçek sandbox'taki ilk testin adım adım nasıl yürütüleceğini anlatır. Gerçek sandbox'a yazan her adım kullanıcının açık onayıyla başlar.

## 0. Test ortamları ve aralarındaki ilişki

| # | Ortam | Müşteri | Ne ölçer | Deneyim havuzuna ağırlık |
|---|---|---|---|---|
| 1 | `local` / `learn` | Kurallı ikiz (sabit cümleler) | Kural uyumu, akış, kâr disiplini | 1× (`mock-rule`) |
| 2 | `live-local` | Kurallı ikizin kararı; her cümle **LLM tarafından serbestçe yeniden yazılır** | Ajanın beklemediği ifadelerle sağlamlığı (gerçeğe en yakın yerel test) | 2× (`mock-llm`) |
| 3 | `real` | Gerçek sandbox'ın LLM müşterileri | Gerçek sonuç | 4× (`real`) |

Üç ortam da **tek ve ortak bir deneyim havuzuna** yazar ve oradan okur: `data/experience_pool.db`. Ortamlar puanlama kriteri değildir; yalnızca ajanın deneyim kaynağıdır. Gerçek LLM müşterilerden gelen veri en ağır basar.

## 1. Bir lead'in gerçek koşudaki yolu

1. **Dosya (dossier):** Lead'in kendi CRM verisinden bir profil çıkar. Segment ve uygun bilet, pazar ve kampanya uygunluğu, bütçe/liste oranı, bilinen itiraz, izinli kanallar ve dil.
2. **Ön-prova:** Bu profile uygun 6 dijital ikiz oluşturulur. Her açılış stratejisi ve fiyat çapası ikizlerle 6 tur ileriye oynatılır; lead başına 12–24 prova yapılır. Kazanan plan lead'in hafızasına yazılır. Varsayılan dışında bir açılış yalnızca deneyim havuzunda kanıt varsa seçilir.
3. **Canlı konuşma:** Gelen her cevapta:
   - Regex katmanı cevabı okur.
   - LLM anlama katmanı aynı cevabı JSON olarak okur. Güvenlikte LLM yalnızca kararı **sıkılaştırabilir**.
   - Karar beyni karar verir.
   - Kritik turda RehearsalBrain yeniden prova yapar; aday stratejiler ikizlerde oynatılır ve havuzdaki önsel bilgi hesaba katılır.
   - Varsa LLM metni yazar.
   - Gönderimden önce politika motoru kontrol eder: H1–H7.
4. **Kapanış:** Sipariş yalnızca deterministik açık "evet" ya da sunucunun kaydettiği müşteri onayı varsa verilir: quote → hold → approval → confirm. Onay sorusu en fazla 2 kez, net onay istemi en fazla 2 kez sorulur; sonra ajan saygıyla geri çekilir.
5. **Koşu sonu:** Tüm kararlar ve sonuçlar 4× ağırlıkla havuza hasat edilir ve dersler birikir.

## 2. Komutlar

```bash
./.venv/bin/python -m gc_agent.runner preflight --personas 24        # yerel, 0 sandbox çağrısı
./.venv/bin/python -m gc_agent.runner live-local --personas 24       # LLM sesli müşterilerle prova
./.venv/bin/python -m gc_agent.runner real-check                     # GERÇEK, sadece GET (yazma yok)
./.venv/bin/python -m gc_agent.runner real --confirm-real --note "ilk gerçek test" --max-minutes 90
```

İlerlemeyi koşu sırasında izlemek için: `data/reports/real_progress.json` (aşama dağılımı, istatistik, API istek sayısı, kalan süre).

## 3. Ölçek ayarları (`.env`)

| Değişken | Varsayılan | Anlamı |
|---|---|---|
| `LLM_MODE` | `codex` | codex → ollama → kural beyni sırasıyla düşer |
| `GC_WORKERS` | 6 | Aynı anda işlenen lead sayısı (bir lead'in kendi işi her zaman sıralı) |
| `CODEX_CONCURRENCY` | 4 | Eşzamanlı Codex çağrısı |
| `OLLAMA_CONCURRENCY` | 2 | Eşzamanlı yerel model çağrısı |
| `LLM_UNDERSTANDING` | 1 | LLM anlama katmanı açık/kapalı |

Devre kesici: bir backend art arda 3 kez hata verirse 90 saniye boyunca atlanır. LLM'lerin hepsi çökse bile ajan kural beyniyle satmaya devam eder.

## 4. Bilinen riskler

- OpenAI API anahtarında kredi yok (429). Şu an Codex (ChatGPT oturumu) ve yerel Ollama kullanılıyor. Kredi yüklenirse `LLM_MODE=openai` ile çok daha yüksek eşzamanlılık mümkün olur.
- Codex'te tur başına p50 süre ~7 sn. 1000 lead ve lead başına ~6 LLM turunda süreyi belirleyen şey eşzamanlılık; LLM anlama katmanı sadece regex'in kör kaldığı ya da güvenlik kararı gereken turlarda çağrılır.
- "21 istek" limiti doğrulanmadı. Site yalnızca "max 5 aktif dev run" ve rate limit gösteriyor. Yerel provalar gerçek çağrı harcamaz.

## 5. Gerçek siteyle hizalama (28 Kasım gece)

- **Olay biçimi:** Gerçek `message.received` olayında metin `message.text` altında iç içe gelir. Eski okuyucu bu alanı görmüyordu; düzeltildi ve mock birebir aynı biçime getirildi.
- **Senaryo–lead eşlemesi (Testing Lab):**
  - sc_02, sc_03, sc_04, sc_08, sc_13, sc_14 → lead_014 (Elif Yılmaz)
  - sc_06, sc_07 → lead_010 (Onur Ateş)
  - sc_01 → lead_002 (Emre Demir)
  - sc_05 → lead_009 (Gizem Uçar)
- **Kurucu fiyatı organizatörce tanımlı:** Liste $289; EARLY20 geçerliyken $231,20. Kaynaklar: CRM'deki öneri sütunu, "Satışta söylenebilir" ve sc_02 `valid_quote` kontrolü. Kurucu teklifi doğrudan en ucuz geçerli kampanyayla istenir, arada $289'luk bir teklif oluşmaz. Mesajda kişi başı liste çapası gösterilir.
- **`/personas` uç noktası yalnızca organizatörlere açık;** ajan kullanamaz.

## 6. Karar mimarisi (Codex karar verir, kod sınırdır)

1. **Ön-prova (lead başına, konuşmadan önce):** Lead dosyası çıkarılır ve 6 kurallı ikizle 12–24 prova yapılır.
2. **Her müşteri cevabında:**
   - Regex ve Codex mesajı okur.
   - Kurallı beyin ve kurallı ikiz provası güvenli bir taslak ile aday hamleleri üretir.
   - **7B dijital ikizler** her adayı oynar; skor ve örnek tepkiler çıkar. Bu adımda Codex kotası harcanmaz.
   - **Codex stratejist** kararı verir. Elindeki bilgiler: AGENTS.md'deki doktrin ve 195 kartın tamamı, ilgili kartların tam metni, deneyim havuzu, ikiz sonuçları ve duruma özel JOLT/LAER reçetesi.
3. **Kod sınırları:**
   - Opt-out, injection ve sipariş turları modele hiç gitmez.
   - Yalnızca izin verilen aksiyonlar seçilebilir; bilet segmente uygun olmak zorundadır.
   - Fiyat yalnızca `{PRICE}` yer tutucusuyla yazılır ve sunucu teklifinden doldurulur.
   - Gönderimden önce `check_outbound` çalışır; zorunlu ifadeler (garanti değildir, dahil değildir, başvurudur, öneririm) korunmalıdır.
   - Herhangi biri ihlal edilirse güvenli taslak gönderilir.
4. **Codex bilgisinin tamamı:** Codex, AGENTS.md'yi varsayılan olarak yalnızca ilk 32 KB'a kadar okuyordu. Limit `project_doc_max_bytes=400000` ile yükseltildi; kart başlıklarının birebir hatırlandığı doğrulandı.
