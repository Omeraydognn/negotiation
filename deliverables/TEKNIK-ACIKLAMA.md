# Teknik açıklama — Global Connect AI Sales Agent

**Ne yapar:** Diaspora Türk girişimcilerine Global Connect 2027 biletini satan otonom bir outbound satış ajanıdır. Organizatörün gerçek sandbox API'sinde AI↔AI sesli görüşme, WhatsApp ve e-posta kanallarını tek bir müşteri bağlamında yürütür. Satışı sandbox'ta doğrulanabilir bir siparişe kadar götürür: `quote → hold → kayıtlı onay → confirm`.
**Track'ler:** D (Evaluation-Driven Improvement) ve C (Reliable Booking & Recovery). A ve B açık senaryolarla karşılanıyor.
**Sonuç:** 10 açık senaryonun 10'u geçti. 1.000 lead'lik gerçek koşuda 236 sipariş alındı, çift sipariş olmadı.

## Mimari ve gerekçesi

**İlke: LLM önerir, kod karar verir.** Dil modeli hiçbir yan etkiye doğrudan bağlı değildir.

```
Sandbox API ◄─ SandboxAPI (Idempotency-Key, Retry-After, ETag)
                  ▲  tek çıkış kapısı
               Gateway + Policy Engine (H1–H7) + SQLite audit
                  ▲
Olaylar ─► Understanding ─► LeadMemory ─► Brain / Strategist ─► Aksiyon ─► CRM
          (kural + LLM;                  (kurallı beyin + Codex stratejist,
           LLM yalnızca sıkılaştırır)     Prova Motoru, bilgi kartları, deneyim havuzu)
```

- **Fiyat:** Mesajdaki her rakam, sunucu teklifleri, liste fiyatları ve politika yüzdeleriyle karşılaştırılır. Eşleşmeyen rakam varsa mesaj gönderilmez. Kampanya kodunu ajan seçer, sunucu doğrular.
- **Vaatler:** Garanti, yatırımcı görüşmesi, vize veya "dahil" iddiası ve baskı dili kodla engellenir. Matchmaking yalnızca başvurudur.
- **İzin:** Opt-out kapsamı belirsizse tüm kanallar kapatılır. `403` cevabı asla tekrar denenmez.
- **Sipariş:** Deterministik `Idempotency-Key` ve `event_id` tekilleştirme kullanılır. Veritabanı da lead başına tek siparişi zorunlu kılar. Ajan timeout, `TIER_SOLD_OUT`, `HOLD_EXPIRED` ve bayat ETag durumlarından toparlanır. Sipariş kesin değilse "onaylandı" denmez.
- **Kanal sürekliliği:** `LeadMemory` ve store tüm kanallarda ortaktır. Bütçe, rol ve hedef yeniden sorulmaz. Dil kilidi var, müşteriye kendi dilinde cevap verilir.
- **Öğrenme:** Prova Motoru kritik turda ikiz personalar üzerinde `K × M × D` simülasyonu çalıştırır. Gerçek, LLM'li yerel ve kurallı ortamlar tek ve ağırlıklı bir deneyim havuzunu besler. Codex her gerçek konuşmadan bir ders çıkarır.
- **Ölçek:** Sınırlı eşzamanlılık ve `poll_after_ms` uyumu var. `429` / `TEAM_BUSY` cevabında `Retry-After` ile geri basılır. Müşterinin yerel saati şehir ve ülkeden çözülür, bilinmiyorsa temas kurulmaz. Envanter canlı yenilenir.

## Teknoloji, maliyet, gecikme

- **Yığın:** Python 3.12, FastAPI, httpx, SQLite. Panel Next.js ile yazıldı, Vercel'de çalışıyor.
- **LLM:** Codex CLI birincil model. Yedek yerel Ollama `qwen2.5:7b` (`gc-sales-7b`). Router devre kesici, eşzamanlılık sınırı ve önbellek içerir.
- **Maliyet:** Token başına ücretli API kullanılmıyor. Codex ChatGPT oturumuyla, Ollama yerelde çalışıyor.
- **Gecikme:** Sesli turlar sandbox'ın yaklaşık 60 sn'lik tur sınırının içinde kalacak şekilde sınırlandı. Codex meşgulse deterministik şablona düşülür.
- **Yeniden kurulum:** `pip install -r requirements.txt` → `.env` → `pytest -q` → `python -m gc_agent.runner live-local`. Ayrıntılar kök README'de.

## Bilinen sınırlamalar

1. **Codex darboğazı.** Yoğun koşularda Codex kuyruğu doluyor ("codex busy"). Ajan o turda kurallı şablona düşüyor. Güvenli ama daha az kişisel cevaplar çıkıyor.
2. **Onay kaydının yeri.** OpenAPI şeması `approval_id` alanının yerini kesin vermiyor. Adaptör tur cevabını, olay akışını ve timeline'ı tarıyor.
3. **Muhafazakâr niyet okuma.** Şüphede opt-out sayılıyor, belirsiz "evet"te açık teyit isteniyor. Bu bazı satışları geciktiriyor, karşılığında ihlal sayısı sıfırda kalıyor.
4. **Tek makine.** Worker kullanıcının Mac'inde çalışıyor. Hızlı tünel adresi yeniden başlatmada değişiyor. Üretim için named tunnel ya da bulut worker gerekir.
5. **İnsan devri.** Sandbox'ta operatör yok. İnsan talepleri `/activities` üzerinde `follow_up_task` olarak kaydediliyor.
6. **Kapsam.** Gerçek kişilere ulaşmak için ayrı izin, yargı yetkisi ve telemarketing uyumu tasarımı gerekir. Bu proje hiçbir gerçek iletişim içermez.
