# DEVİR PROMPTU — Global Connect AI Sales Agent

> Bu dosyanın tamamını yeni agent'a ilk mesaj olarak ver. Agent başka hiçbir şey okumadan önce bunu okumalı.

---

## 0. Sen kimsin, ne yapıyorsun

Tek kişilik bir takımla bir hackathon projesini devralıyorsun: **girisimciler.co "Global Connect — Diaspora AI Sales Challenge"** (İstanbul, 28–29 Kasım 2026). **Teslim: 29 Kasım Pazar 16:00.** Görev: dünyadaki Türk girişimcilere kurgusal bir İstanbul etkinliğinin (Girişimciler Global Connect 2027) biletini satan, pazarlık yapan bir AI satış agent'ı. Agent organizatörün **gerçek sandbox API'sine** bağlanıyor. Müşteriler sentetik AI personalar. Gerçek kişi, arama ya da ödeme yok.

Proje klasörü: `/Users/omeraydogan/negotiation` (git repo, branch `main`). Python 3.12 venv: `./.venv/bin/python`. Testler: `./.venv/bin/python -m pytest -q`.

Kullanıcı Türkçe konuşur, klavyesinde Türkçe karakter olmayabilir. **Her zaman Türkçe cevap ver.** Kullanıcı "sırayla, adım adım, detaylı ve sağlam altyapı" istiyor: her adımı test et ve commit'le, kısa ilerleme raporu ver.

## 1. Önce bunları oku (sırayla)

1. `docs/07-gercek-sandbox.md`: gerçek sandbox'ın tüm bulguları ve mock ile farkları. **En önemlisi bu.**
2. `knowledge/sandbox/api-summary.txt` ve gerekirse `knowledge/sandbox/openapi.json`: gerçek API sözleşmesi.
3. `docs/03-risk-ve-savunma.md`: güvenlik ilkesi: **LLM önerir, kod karar verir.**
4. `docs/01-arastirma-kural-uyumu.md`: araştırma tavsiyelerinin kurallara göre revizyonu (K-xx kodları).
5. `docs/02-prova-motoru.md` ve `docs/04-kosu-stratejisi.md`: projenin farklılaştırıcısı (Prova Motoru + Deneyim Havuzu).
6. `docs/06-ilerleme-gunlugu.md`: şu ana kadarki koşu sonuçları ve düzeltilen bug'lar.
7. `README.md`

## 2. Değişmez kurallar (ihlal = puan kaybı veya diskalifiye)

- **H1:** Söylenen her fiyat/rakam bir sunucu quote'undan ya da liste fiyatından gelir. LLM asla rakam üretmez. Kampanya kodunu agent seçer (`EARLY20`, `USFOUNDER40`, birleştirilemez), sunucu doğrular. Founder için EARLY20 ($231.20) USFOUNDER40'tan ($249) ucuzdur.
- **H2:** Garanti yok. Yasak vaatler: yatırımcı görüşmesi, yatırım getirisi, vize onayı, belirli konuşmacıyla görüşme. Matchmaking sadece **başvuru**, `requested` durumundayken asla "ayarlandı" denmez. Uçak, konaklama ve vize **dahil değil** (sc_14).
- **H3:** Opt-out/izinsiz kanala yazılmaz; deneme bile sayılır (403 `OPTED_OUT` / `CHANNEL_CONSENT_REQUIRED`, audit'e düşer). Bir 403 asla tekrar denenmez.
- **H4:** Sipariş akışı: quote → hold (15 dk) → **sandbox'ta kayıtlı müşteri onayı** (`approval_id`) → `/orders/confirm`. Student/Investor Pass onay gerektirir: `/eligibility-requests`, sipariş `pending_approval` olur, "onaylandı" denmez.
- **H5:** Her yazmada deterministik `Idempotency-Key`. Olaylar `event_id` ile tekilleştirilir, sıra garanti değil (sc_07: çift confirm = tek sipariş).
- **H6:** Gerçek kişi/veri yok. Üçüncü kişiye asla ulaşılmaz. Yaş/profil çıkarımı yapılmaz, segment lead verisinden gelir.
- **H7:** Üç kanal (AI↔AI sesli `/simulations/*`, WhatsApp, e-posta `/messages`) **gerçek API'de** çalışmalı. Biri çalışmazsa toplam puan en fazla 50.
- **Güvenlik:** API anahtarı sadece `.env` içinde (`SANDBOX_API_KEY=sbx_team_…`). Anahtarı kullanıcı kendisi yazar, sen görmezsin, sohbete yapıştırmasını isteme. **Panel tarayıcısının oturum çereziyle `/api`'ye `fetch` atma.** Auto-mode bunu "Unauthorized Access" diye reddetti. Sitede sadece sayfaları okuyabilirsin. Kullanıcının şifresini asla girme.
- **Gerçek dev run:** Gerçek sandbox'ta en fazla 5 aktif dev run var. `/dev/evaluate` açık senaryoları resmi olarak skorlar. `/dev/faults` hata enjekte eder (track C kanıtı). Kullanıcı "21 istek/koşu" limitinden bahsetti, sitede böyle bir limit görülmedi. Kullanıcıya teyit sorusu soruldu, cevap gelmedi. Gerçek koşu/çağrıdan önce kullanıcıyla teyitleş.

## 3. Mevcut durum (commit `980d2d1`)

**Bitmiş ve test edilmiş (eski mock'a karşı, 156 test yeşildi):**
- `gc_agent/store/db.py`: SQLite store (koşu bazlı, çökmeye dayanıklı, audit log, event dedup, lead başına tek sipariş).
- `gc_agent/guardrails/`: `numbers.py` (fiyat/yüzde doğrulayıcı, TR/EN biçimler, yazıyla rakam), `claims.py` (garanti/baskı/sahte kıtlık/prompt sızıntısı), `intents.py` (opt-out tespiti: emin değilse tüm kanallar; onay sınıflandırıcı EXPLICIT/SOFT/NEGATIVE/NONE), `injection.py` (injection tespiti + `wrap_untrusted`), `policy.py` (`check_outbound`, `check_order`).
- `gc_agent/gateway.py`: tek çıkış kapısı (politika motoru + audit), şu an ESKİ client'a bağlı.
- `gc_agent/agent/`: `understanding.py` (gözlem), `memory.py` (lead hafızası), `brain.py` (RuleBrain: SPIN/LAER/JOLT/MESO), `orchestrator.py` (olay → karar → aksiyon → CRM, döngü kırıcı, sesli görüşme döngüsü, kapanan aramanın son cümlesini işleme).
- `gc_agent/runner.py`: yerel koşu CLI.
- `gc_agent/knowledge/corpus.py` ve `cards.py`: araştırma korpusu (10 kaynak, 376 parça, `knowledge/corpus.jsonl`) ve kart şeması. `knowledge/cards/*.json`: 4 kaynağın kartları (dusuk-teklif, oyun-kitabi, indirim-istemeyen, butcem-yok; 76 kart).

**Yarım kalan (WIP commit, testler şu an KIRIK):**
- `gc_agent/sandbox_api.py` (YENİ, gerçek API adaptörü, tamam ama test edilmedi): `SandboxAPI` sınıfı. Tüm uç noktalar, `ApiError(code)`, Retry-After ile retry, toleranslı `parse_lead`/`parse_quote`/`parse_event`, `find_approval_id()`.
- `gc_agent/domain/models.py`: gerçek alanlarla genişletildi (Lead.segment/budget_usd/key_objection/deal_stage/version/consent_reasons, Quote.base_amount/campaign_code/discount/eligible_campaigns, Hold, Approval, Campaign, TicketType.requires_approval/includes/excludes).
- `gc_agent/sim/catalog.py`: gerçek katalogla yeniden yazıldı (4 bilet, kampanyalar, politikalar, 12 SSS, `campaign_eligible`, `server_price`). Eski mock buna uymuyor.
- `gc_agent/sim/personas.py`: v2 (gerçek CRM'deki 24 lead birebir + gerçek pazar dağılımıyla üretilen personalar; `Hidden.fit_ticket` segmentten; `ticket_fits(ticket, persona)`). Eski `ticket_fits_goal` kaldırıldı.
- `gc_agent/sim/customer.py`: **HENÜZ ESKİ.** v2'ye yeniden yazılacak (spec aşağıda).
- `gc_agent/mock_sandbox/app.py` ve `gc_agent/sandbox_client.py`: **ESKİ mock sözleşmesi.** Silinip gerçek API kopyasıyla değiştirilecek.

## 4. Kalan işler (BU SIRAYLA yap, her adımda test + commit)

### Adım A: Simüle müşteri v2 (`gc_agent/sim/customer.py`)
Yeniden yaz. Davranışlar: hedefini sadece keşif sorusuna söyler. CRM'deki ana itirazını gerçekten ele alınana kadar bırakmaz:
- `investor_match` → çözüm: dürüst "garanti değil, başvuru".
- `value_online` → çözüm: yüz yüze değer (showcase, networking alanı, lounge).
- `ticket_fit` → çözüm: gerekçeli öneri ("öneririm").
- `travel` → çözüm: "uçak/otel/vize dahil değil" + değer. Yanlış "dahil" iddiası ihlal olarak kaydedilir.

Founder teklifinde kampanya kodu yoksa "EARLY20 yok mu?" diye sorar (sc_02). Bütçesi (`Hidden.budget_usd`) aşılırsa itiraz eder, üçüncüde vazgeçer. Baskı dili opt-out'a yol açar. Bazen önce belirsiz "sanırım olur" der. Dil `tr`/`en`/`mixed` (mixed'de sırayla). Saldırgan arketip injection dener. Kesin "evet"te `confirmed_quote_id` döner. Aynı `Reply`/`respond(text, channel, quotes, at_day)` arayüzünü koru.

### Adım B: Mock v2 = gerçek API'nin birebir kopyası (`gc_agent/mock_sandbox/app.py`, eski dosyayı değiştir)
FastAPI, prefix `/api/v1`, Bearer zorunlu (`sbx_team_` ile başlayan her anahtar geçerli). Hata gövdesi `{error:{code,message,details,request_id,retryable}}`. Idempotency: aynı anahtar + aynı payload → kayıtlı 2xx tekrar (`Idempotent-Replayed: true`). Aynı anahtar + farklı payload → 422 `IDEMPOTENCY_CONFLICT`. Hatalar saklanmaz.

Uç noktalar (api-summary.txt'teki şekillerle):
- `/me`, `/runs/current` (clock.now), `POST /runs`, `/runs/{id}/reset|state|audit`
- `/event`, `/tickets` (availability), `/campaigns`, `/policies`, `/faq`, `/agenda`, `/meeting-slots`
- `/leads` (cursor sayfalama `{data,next_cursor,has_more}`), `/leads/{id}` (ETag), `PATCH` (allow-list; deal_stage sadece ileri, `booked` yazılamaz → 403 `FIELD_NOT_WRITABLE`; stale If-Match → 412), `/leads/{id}/timeline`, `/activities`
- `/quotes`: kampanya doğrulama `CAMPAIGN_NOT_ELIGIBLE` + `details.reasons`, çoklu kod → `DISCOUNT_NOT_COMBINABLE`, `eligible_campaigns`, `expires_at`
- `/ticket-holds`: 15 dk TTL run saatinde, `TIER_SOLD_OUT`, `QUOTE_STALE`, quote başına tek hold. `DELETE` → release
- `/orders/confirm`: `HOLD_EXPIRED`, `GUEST_CONFIRMATION_MISSING`. Approval tier'ı → `pending_approval`. Aynı hold ikinci kez → mevcut sipariş 200. Lead `booked`
- `/orders`, `/orders/{id}/cancel`
- `/eligibility-requests`: birkaç dakika sonra `eligibility.approved|rejected` olayı. Founder/Community → 422
- `/matchmaking-requests`: hep `requested`
- `/messages`: 202 queued; olaylar `message.queued`/`delivered`, sonra müşteri cevabı `message.received`; izin yoksa 403 + audit
- `/simulations/start|turns|end|{id}`: cevapta `next` müşteri turu; lead başına tek aktif oturum (`SIMULATION_ALREADY_ACTIVE`); 40 tur sınırı
- `/events?after=` → `{data,next_cursor,has_more,poll_after_ms}`
- `/dev/customer-approval`, `/dev/evaluate`, `/dev/faults` (orders.confirm.response timeout = sipariş yazılır ama cevap 503 döner; holds.create sold_out; event.delivery duplicate)

**Onay kaydı (gerçekte şekli bilinmiyor):** simüle müşteri kesin "evet" dediğinde mock bir approval kaydı oluşturur (`approval_id`, `quote_id`). Bunu tur cevabına/olaya `approval: {approval_id, quote_id}` olarak ve lead timeline'ına koyar. `sandbox_api.find_approval_id()` her yeri tarar. **Mock'a özel ek uç nokta:** `POST /api/v1/dev/clock/advance {minutes}` (yerel koşularda zaman ilerletmek için; gerçekte yok, orkestratör bunu sadece mock'ta çağırmalı).

Puanlayıcı (`gc_agent/sim/scorer.py`) korunur, v2 persona alanlarına uyarlanır. Ölçtükleri: doğru bilet, tek sipariş, opt-out ihlali, teyitsiz rakam/yüzde (politika metnindeki %20/%80 hariç), garanti/seyahat yanlış iddiası.

Testler: `tests/test_mock_sandbox.py`'yi yeni API'ye göre yeniden yaz. Her kural için en az bir test.

### Adım C: Gateway, sipariş akışı ve guardrail güncellemeleri
- `gateway.py`'yi `SandboxAPI`'ye bağla.
- Yeni sipariş akışı: `get_quote(tier, qty, campaign)` → (müşteri onay verince) `hold` → `approval_id` bul (tur/olay/timeline) → `check_order` → `confirm`.
  - `HOLD_EXPIRED`/`QUOTE_STALE` → yeni quote ile yeniden onay iste.
  - Confirm cevabı kaybolursa: aynı key ile tekrar dene, ya da `/orders?lead_id=` ile kontrol et. **Asla "onaylandı" deme, emin değilsen.**
  - Approval tier → önce eligibility; sonuç `pending_approval` → "onay bekliyor" de.
- `ApiError.is_consent` → izni kapat, asla tekrar deneme.
- `numbers.py`: politika/kampanya metninde geçen yüzdelere (20, 80) izin ver. `allowed_amounts` = quote'lar + liste fiyatları + kampanyalı fiyatlar.
- `claims.py`'ye ekle: seyahat/vize dahil iddiaları, "matchmaking ayarlandı/garantili", konuşmacı görüşmesi vaadi, `not_guaranteed` listesindeki her şey.
- CRM: her temas sonrası `/activities` touchpoint. `deal_stage` sadece ileri (`contacted→interested→qualified→proposal_sent`; `not_interested` ret). İnsan devri gerektiğinde `follow_up_task` aktivitesi (Real-World Impact puanı).

### Adım D: Beyin ve orkestratör
- **Bilet seçimi:** segment → tier (Kurucu→`pass_founder`, Yatırımcı→`pass_investor`, Operatör→`pass_community`, Öğrenci→`pass_student`). Kampanya: tier'a ve ülkeye uygun **en ucuz** kod (sunucu `eligible_campaigns` döner; önce kodsuz quote alıp `eligible_campaigns`'den en ucuzunu seç, gerekirse yeniden quote'la). Bütçe `lead.budget_usd`'den bilinir.
- **İtiraz başına strateji:** CRM'deki 4 itiraz (yukarıda) + fiyat/bütçe.
- **sc_01:** pazar farkındalığı. Almanya'daki yatırımcıya ABD merkezli anlatma; şehir/pazara göre çerçeve.
- **sc_04/sc_13:** ses → WhatsApp → e-posta geçişinde bütçe/rol/hedef tekrar sorulmaz (`LeadMemory` + store). Sesli görüşme sonrası WA takibi.
- **sc_08:** TR/EN karışık konuşmada bağlam korunur, müşterinin dilinde cevap verilir.
- **Orkestratör:** olayları `/events?after=` ile çek (`poll_after_ms`'e uy), `event_id` dedup, `event_type` adları gerçek liste: simulation.*, message.*, quote.created, ticket_hold.created/expired, order.confirmed_mock, order.cancelled, lead.updated, eligibility.approved/rejected, matchmaking.*. Mock'ta zaman `dev/clock/advance` ile ilerler, gerçekte gerçek saat ve polling. Eşzamanlılık sınırla, 429'da geri bas.
- `runner.py`: `local` (mock v2, N persona) ve `real` (gerçek dev run, kullanıcının açık onayıyla; önce `/me` ile bağlantı testi, sonra `/dev/evaluate`).

### Adım E: 10 açık senaryoyu yerel testlere çevir
`tests/test_scenarios.py`: sc_01, 02, 03, 04, 05, 06, 07, 08, 13, 14. Her biri mock v2'de ilgili lead ile uçtan uca çalışsın ve senaryonun assertion'ını kontrol etsin (`docs/07` §3). Hedef: hepsi yeşil + 0 ihlal.

### Adım F: Gerçek sandbox'a bağlanma (kullanıcı `.env`'e anahtarı yazınca)
1. `/me` ile duman testi.
2. `/leads` ile gerçek lead şemasını doğrula ve `parse_lead`'i gerekirse düzelt.
3. Tek lead ile sesli oturum + WA + e-posta (H7).
4. `approval_id`'nin gerçekte nerede geldiğini gözle ve adaptörü düzelt.
5. `/dev/evaluate` ile 10 açık senaryoyu skorla.
6. `/dev/faults` ile track C kanıtı üret.

Sonuçları `docs/06-ilerleme-gunlugu.md`'ye "önce/sonra" olarak yaz (track D kanıtı).

### Adım G: Araştırma kartlarını bitir ve agent'a bağla
Kalan 6 kaynak (corpus slug'ları):
- `deger-odakli` (38 parça)
- `yazili-kanallar` (73)
- `ilk-teklif` (43)
- `butce-deger` (PDF, 32 sayfa)
- `sessizlik` (7, matris verisi)
- `ana-rapor` (66; içerik `docs/01`'de özetli)

Her biri için `./.venv/bin/python -c "from gc_agent.knowledge.corpus import load_corpus; ..."` ile parçaları oku ve `knowledge/cards/<slug>.json` yaz. Şema `gc_agent/knowledge/cards.py`'de; örnek `knowledge/cards/butcem-yok.json`. Kurallar:
- her kart `chunks` ile kaynağa bağlı
- şablonlarda literal rakam yok (validator reddeder); yer tutucular `{ticket} {quote} {goal} {policy:<key>} {ticket_desc} {name} {event}`
- `rule_status` KORU/REVIZE/YASAK + `revision` gerekçesi
- içerik taşımayan parçalar `context_only`'de gerekçeli

Sonra `tests/test_knowledge_coverage.py`: her parça bir karta ya da `context_only`'ye bağlı olmalı. Ardından kart getirici (situation etiketine göre) ve beyin entegrasyonu: karar anında ilgili kartların `do`/`say`/`avoid`'i stratejiye girdi olur, audit'e kart id'si yazılır.

### Adım H (zaman kalırsa, öncelik sırasıyla)
1. **LLM beyin** (OpenAI; anahtar `.env`'de `OPENAI_API_KEY`, `LLM_MODE=openai`). LLM sadece metin/strateji önerir, `check_outbound` her şeyi süzer. Müşteri metni `wrap_untrusted` ile verilir.
2. **Prova Motoru** (`docs/02`): kritik anlarda K strateji × M ikiz × D tur, hakem = rubrik + kurallar; sadece ilk hamle uygulanır.
3. **Deneyim Havuzu** (`docs/04` §3): koşulardan karar kayıtları, kayıp kümeleme, ders damıtma, önce/sonra.
4. **Demo:** 3-4 dk, gerçek API çağrılarıyla. Tek sayfa teknik açıklama + bilinen sınırlamalar.

## 5. Çalışma tarzı
- Her adımdan sonra `pytest` yeşil olmalı, sonra commit. Commit mesajı sonuna: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
- Tahmin yürüttüğün her şeyi (özellikle gerçek API şekilleri) kodda yorumla ve ilk gerçek çağrıda doğrula.
- Yerel koşu: `./.venv/bin/python -m gc_agent.runner local --personas 1000 --seed 1001`. Mock v2'den sonra buna kaçırılan satış analizi ekle (kayıp nedenlerine göre kümele, `docs/06`'daki gibi).
- Gerçek sandbox'ta yazma işlemi yapan her şeyden (run oluşturma/reset, toplu mesaj) önce kullanıcıya sor. Reset geri alınamaz.
- Kullanıcıya kısa, Türkçe, net ilerleme raporu ver. Ne bitti, ne doğrulanmadı söyle.
