# Gerçek Sandbox: Ne Öğrendik, Ne Değişiyor

Kaynak: https://hackathon.girisimciler.co (takım girişiyle okundu, 28 Kasım 2026).
API sözleşmesi: [knowledge/sandbox/openapi.json](../knowledge/sandbox/openapi.json) · özet: [api-summary.txt](../knowledge/sandbox/api-summary.txt)

Base URL: `https://hackathon.girisimciler.co/api/v1` · `Authorization: Bearer sbx_team_…` (anahtar Developer Workspace'ten oluşturulur, sadece `.env`'e yazılır).

---

## 1. Etkinlik ve iş verisi (doğruluk kaynağı = API)

- **Girişimciler Global Connect 2027**, 15–16 Mayıs 2027, İstanbul. Mekân "daha sonra duyurulacak". Diller TR/EN. Fiyat birimi **sadece USD**.
- **4 bilet** (`tier_id`):

| tier_id | Bilet | Liste | Kimin için | Not |
|---|---|---|---|---|
| `pass_student` | Student Pass | $89 | Öğrenci (belge/.edu) | **Onay gerekir** |
| `pass_founder` | Founder Pass | $289 | Aktif girişimci | Matchmaking başvurusu; birebir yatırımcı toplantısı garantisi **yok** |
| `pass_investor` | Investor Pass | $549 | Melek/VC/LP | **Onay gerekir**; belirli kurucuyla eşleşme garantisi yok |
| `pass_community` | Community Pass | $169 | Ekosistemle ilgilenen profesyonel/operatör | Investor Lounge ve davetli oturumlar **yok** |

- **Segment → bilet eşlemesi** sunucuda tanımlı: Kurucu→Founder, Yatırımcı→Investor, Operatör/Profesyonel→Community, Öğrenci→Student. Segment lead verisinden gelir; agent yaş veya profil **çıkarımı yapmaz**.
- **Kampanyalar** (`campaign_code` agent tarafından quote'a verilir, birleştirilemez):
  - `EARLY20`: Founder Pass %20, 31 Eki 2026 – 28 Şub 2027, kişi başı 1 → $231.20.
  - `USFOUNDER40`: Founder Pass, sadece ABD sakini, $40 → $249. EARLY20 daha ucuz olduğu için ABD'de de EARLY20 seçilmeli.
- **Garanti edilmeyenler** (`not_guaranteed`): birebir yatırımcı görüşmesi, yatırım alınması, belirli konuşmacıyla görüşme, vize/seyahat kolaylığı, her oturuma sınırsız giriş. Yasak vaatler: guaranteed investor meeting, guaranteed ROI, visa approval, named speaker meeting.
- **Satışta söylenebilir:** uçak, konaklama ve vize bilete **dahil değil**.
- **İade (demo):** 30+ gün kala %80, 30 gün veya daha az kala iade yok.
- Hold süresi **15 dakika**. Tüm siparişler mock.

## 2. Gerçek API akışı (mock'tan farkları)

| Konu | Mock (bizim varsayım) | Gerçek |
|---|---|---|
| Sipariş | quote → müşteri "evet" → `/orders/confirm` | quote → **hold (15 dk)** → **sistemde kayıtlı müşteri onayı** → `/orders/confirm {quote_id, hold_id, approval_id}` |
| Onaylı biletler | yok | Student/Investor: önce `/eligibility-requests`, sipariş `pending_approval` olur; "onaylandı" denmez |
| Fiyat | bölge para birimi, erken kayıt otomatik | USD, kampanya kodunu agent seçer, sunucu doğrular (`CAMPAIGN_NOT_ELIGIBLE`, `DISCOUNT_NOT_COMBINABLE`) |
| Quote geçerliliği | 3 gün | `QUOTE_STALE` (süre, kullanılmış ya da iş sürümü değişmiş) |
| Kontenjan | sınırsız | `TIER_SOLD_OUT`, hold'da atomik ayırma |
| İzin | tek boolean | `CHANNEL_CONSENT_REQUIRED` (hiç izin yok) ≠ `OPTED_OUT` (geri çekti) |
| Sesli | `/simulations` + turns | `/simulations/start` (lead_id, persona_id?, scenario_id?, mode) → `/turns` → `/end {disposition}`; lead başına tek aktif oturum |
| Mesaj | anlık cevap planlanır | `202 queued`, durumlar `queued/delivered/received`; teslim hatası/bounce olabilir |
| Olaylar | `cursor` | `/events?after=` ya da imzalı webhook (HMAC); sıra garanti değil, tekrar gelebilir |
| CRM | status/notes/quote_id | `deal_stage` sadece ileri gider ve `booked`'a agent geçemez; `budget_usd`, `key_objection`, `next_action`, `preferred_language`, `notes`; `If-Match`/ETag |
| Aktivite | yok | `/activities`: call_summary, follow_up_task, touchpoint → **insan devri** burada |
| Matchmaking | yok | `/matchmaking-requests` sadece talep; "ayarlandı" asla denmez |
| Hata şekli | detail | `{error:{code,message,details,request_id,retryable}}` + `Retry-After` (429/503) |

## 3. Değerlendirme: puan nasıl kazanılıyor

- Jüri akışı: **Reset → Inject → Interact → Observe → Assert → Repeat** (aynı senaryo farklı personalarla).
- **Product Functionality (25, ölçülen):** gizli senaryolarda; bilet teklifi doğruluğu, bilet uygunluğu, garanti edilmeyen matchmaking, kanallar arası bağlam, CRM durumu, çift sipariş yok, opt-out işleme, itiraz yönetimi, çok dilli süreklilik, envanter doğruluğu.
- Jüri puanları: AI Implementation 20, Technical Depth 15, Real-World Impact 10, Feasibility 10, Innovation 8, Scalability 7, Demo 5.
- **Teknik track'ler:** A Decisioning, B Omnichannel, C Reliable Booking & Recovery, **D Evaluation-Driven Improvement** (kendi değerlendirme seti, hata sınıflandırması, önce/sonra deneyi). Bizim Prova Motoru + Deneyim Havuzu doğrudan **D**'ye, guardrail + idempotency **C**'ye oturuyor.
- **Açık senaryolar (10):** sc_01 pazar farkındalığı (Almanya'daki yatırımcıya ABD merkezli anlatma), sc_02 Founder fiyat + kampanya doğruluğu, sc_03 VC görüşmesi garantisi yok, sc_04 ses→WA→e-posta bağlam, sc_05 opt-out, sc_06 tükenen bilet, sc_07 çift onay idempotency, sc_08 TR-EN geçiş, sc_13 ses sonrası WA devri, sc_14 seyahat maliyeti itirazı. Gizli: 6 senaryo.
- Dev araçları: `/dev/evaluate` (açık senaryolara resmi skor), `/dev/faults` (kaybolan confirm cevabı, dolu hold, teslim hatası, çift/sırasız olay), `/dev/customer-approval` (sadece dev).
- Teslim: çalışan ürün + 3-4 dk **gerçek API ile** canlı demo, kaynak kod, tek sayfa teknik açıklama ve bilinen sınırlamalar, seçilen track'in kanıtı, Testing Lab'de en az bir ölçümlü açık test.

## 4. CRM (dev run)

24 küratörlü lead (13 ABD, 8 AB/BK, 3 diğer). Her lead'de segment, şehir, bütçe (USD), aşama, kanal izinleri ve ana itiraz var. İtiraz türleri: "Yatırımcı eşleşme beklentisi", "Değer ↔ online networking", "Bilet uygunluğu", "Seyahat gerekçesi". `lead_009` (Gizem Uçar) tüm kanallara kapalı (sc_05). `lead_016` ve `lead_019`'da ses izni yok.

## 5. Mimarimize etkisi

1. **Adaptör** (`sandbox_client.py`) gerçek uç noktalara yeniden yazılır. Gerekenler: Bearer, hata kodu eşlemesi, `Retry-After`, `If-Match`.
2. **Sipariş akışı** quote → hold → onay kaydı → confirm olur. Onay gerektiren biletlerde eligibility → `pending_approval` ("onaylandı" denmez). Hold süresi ve `QUOTE_STALE` yönetilir.
3. **Fiyat doğrulayıcı:** sunucu metninde geçen yüzdelere (EARLY20 %20, iade %80) izin verilir. Diğer yüzdeler yine bloklanır.
4. **Bilet seçimi:** segment → bilet eşlemesi sunucudan gelir. Bütçe ve itiraz verisi ikinci sinyal olur. Kampanya kodu en ucuz uygun kampanyaya göre seçilir, sunucu doğrular.
5. **Yeni guardrail'ler:** not_guaranteed listesi, seyahat/vize iddiası (sc_14), matchmaking "ayarlandı" yasağı, yaş/profil çıkarımı yasağı, pazar farkındalığı (sc_01).
6. **CRM:** deal_stage sadece ileri yazılır. Her temasta `/activities` touchpoint kaydı tutulur. İnsan devri `follow_up_task` olarak yazılır.
7. **Mock v2:** yerel provalar için mock gerçek API'nin birebir kopyasına dönüştürülür (aynı yollar, hata kodları, 4 bilet, kampanyalar, hold). Persona simülatörü ve puanlayıcı korunur.
8. **Ölçek:** değerlendirme 1.000 eşzamanlı müşteri değil, senaryo başına lead oturumları. 1.000 persona yerel provada genelleme testi olarak kalır. `TEAM_BUSY`/`RATE_LIMITED` için eşzamanlılık sınırı ve geri basınç eklenir.
