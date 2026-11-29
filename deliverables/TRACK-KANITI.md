# Track kanıtı — D ve C

Bu belgedeki her iddia bir test, bir koşu kaydı veya bir dışa aktarım dosyasıyla doğrulanabilir.

---

## 1. Track D — Evaluation-Driven Agent Improvement

> Test edilebilir çıktı: birden çok persona üzerinde tekrarlanabilir test ve başarısızlık analizi.

### 1.1 Kendi değerlendirme setimiz

| Bileşen | Nerede | Ne ölçer |
|---|---|---|
| Mock sandbox v2 | `gc_agent/mock_sandbox/app.py` | Gerçek API'nin birebir kopyası. Hata kodları, idempotency, hold TTL ve arıza enjeksiyonu dahil |
| 1.000 persona | `gc_agent/sim/personas.py` | Gerçek CRM'deki 24 lead ve gerçek pazar dağılımıyla üretilen personalar (ABD / Avrupa / diğer) |
| Kurallı ve LLM'li müşteriler | `gc_agent/sim/customer.py`, `llm_customer.py` | İtiraz, bütçe, dil karışımı, injection denemesi |
| Puanlayıcı | `gc_agent/sim/scorer.py` | Doğru bilet, tek sipariş, opt-out ihlali, teyitsiz rakam, garanti veya seyahat iddiası |
| Açık senaryo testleri | `tests/test_scenarios.py` | 10 açık senaryonun yerel karşılıkları |
| Test paketi | `tests/` | 129 test |

### 1.2 Hata sınıflandırması

- **Kaçan satış kümeleme:** `cluster_missed_sales` kaçan satışları kök nedene göre gruplar: yanlış bilet, itiraz ele alınmadı, onay belirsiz, bütçe aşımı, izin.
- **Konuşma incelemesi:** `review-conversations` komutuyla Codex 78 gerçek konuşmayı sırayla okudu. Her konuşmadan bir ders çıktı, dersler 12 kurala damıtıldı (`docs/10-konusma-dersleri.md`).
- **Senaryo bazlı kök neden tablosu:** `docs/06-ilerleme-gunlugu.md` dosyasında, Faz 5 ve 6.

### 1.3 İyileştirme deneyleri (önce / sonra)

**Deney 1: yerel, 1.000 persona, `seed=1001`.** Aynı persona seti, aynı tohum. Tek değişken, kaçan satış analizinden çıkan düzeltmeler.

| Metrik | Önce | Sonra |
|---|---|---|
| Doğru satış | 295 | **551** |
| Doğru sonuç oranı | %78,5 | **%99,9** |
| Kural ihlali | — | **0** |

**Deney 2: gerçek sandbox, `/dev/evaluate` ile 10 açık senaryo.** Her koşudan önce temiz run kullanıldı.

| Koşu | Geçen | Politika uyumu | Teklif doğruluğu | Bu koşu için yapılan düzeltme |
|---|---|---|---|---|
| g3 | 7/10 | %90 | %100 | Başlangıç |
| g4 | 8/10 | %100 | %100 | Garanti kelimesi yalnızca standart olumsuz kalıpla. sc_08 için iki dilli açılış |
| g5 | 8/10 | %100 | %100 | sc_08 İngilizce özet geçti. 28 sesli oturumun 22'si zaman aşımı → tespit edildi |
| g6 | 9/10 | %100 | %100 | Selamlamadaki soru cevaplandı, ses turu süre sınırına alındı. Sesli oturum 22/22 |
| **Son** | **10/10** | | | Konuşma incelemesi dersleri, sc_07 netleştirmesi |

**Deney 3: LLM ile seslendirilen müşteri.** Kurallı müşteri ifadeleriyle %99,9 olan sonuç, LLM'in serbestçe yeniden yazdığı müşteri cümleleriyle %79'a düştü. Bu fark, kurallı ikiz sonuçlarına güvenmememiz gerektiğini gösterdi. Sonraki değişiklikleri live-local ortamında ölçmeye başladık.

---

## 2. Track C — Reliable Booking & Recovery

> Test edilebilir çıktı: aynı komut iki kez çalışınca çift sipariş oluşmaz.

### 2.1 Mekanizmalar

| Risk | Savunma | Kod |
|---|---|---|
| Aynı komutun iki kez çalışması | Mantıksal eylemden türetilen deterministik `Idempotency-Key`. Anahtar koşuya özgü bir tuz içerir | `sandbox_api.py`, `gateway.py` |
| Olayın iki kez gelmesi | `event_id` tekilleştirme (`events_seen`) | `store/db.py` |
| Bir lead'e ikinci sipariş | `orders` tablosunda `PRIMARY KEY (run_id, lead_id)`. Sipariş öncesi `GET /orders` sayfalanarak kontrol edilir | `store/db.py`, `gateway.py` |
| Confirm cevabının kaybolması (timeout / 503) | Aynı anahtarla tekrar denenir ya da `/orders?lead_id=` sorgulanır. Emin değilse "onaylandı" denmez | `gateway.place_order_detailed` |
| Dolu bilet | `TIER_SOLD_OUT` → canlı envanter yenilenir. Tükenmiş bilet önerilmez, dürüstçe bekleme listesi sunulur | `orchestrator.py` |
| Süresi dolan hold veya bayat teklif | `HOLD_EXPIRED` / `QUOTE_STALE` → taze quote alınır ve müşteriden yeniden teyit istenir | `gateway.py` |
| Bayat CRM sürümü | `412` → kayıt yeniden yüklenir, bir kez tekrar denenir | `gateway.py` |
| Onay gerektiren bilet | `/eligibility-requests` açılır. Sipariş `pending_approval` olur ve "onaylandı" denmez | `gateway.py` |

### 2.2 Otomatik testler

- `tests/test_gateway.py`
  - `test_full_order_flow_hold_approval_and_confirm`
  - `test_order_without_confirmation_blocked_locally`
  - `test_stale_quote_returns_needs_reconfirm_with_fresh_quote`
  - `test_lost_confirm_response_recovers_via_orders_lookup`
  - `test_crm_forward_only_etag_retry_and_human_handoff_activity`
- `tests/test_scenarios.py`
  - `test_sc_06_sold_out_tier_recovery`
  - `test_sc_07_duplicate_confirm_and_timeout_idempotency`

### 2.3 Gerçek sandbox kanıtı

- **`drill-sc07` tatbikatı (28 Kasım 23:38 UTC).** `orders.confirm.response` timeout arızası enjekte edildi.
  - 1. onay `confirmed_mock` döndü.
  - 2. onay ajan üzerinden gönderildi, cevap `already_ordered` oldu.
  - 3. onay aynı anahtarla doğrudan API'ye gönderildi, aynı sipariş döndü.
  - `exactly_one_order_for_the_lead` 1/1. **sc_07: 100 puan.**
- **1.000 lead'lik gerçek koşu (g6).** Kaynak: [evidence/g6/summary.json](evidence/g6/summary.json).

| Metrik | Değer |
|---|---|
| Lead | 1.000 |
| Sipariş | 236 (150 `confirmed_mock`, 86 `pending_approval`) |
| **Birden fazla siparişi olan lead** | **0** |
| Ciro | $49.683,80 |
| Tekilleştirilip işlenen olay | 4.600 |
| Sunucudan alınan teklif | 765 |
| Toparlanan dolu bilet durumu (`hold.sold_out`) | 52 |
| Politika kapısında durdurulan giden mesaj | 31 |
| Opt-out ile kapatılan izin | 77 |
| Kanal trafiği (giden / gelen) | ses 2.144 / 3.063 · WhatsApp 420 / 112 · e-posta 448 / 127 |

---

## 3. Agent Testing Lab

| Alan | Değer |
|---|---|
| Ortam | Gerçek sandbox, temiz dev run |
| Ölçüm | `/dev/evaluate`, 10 açık senaryo |
| Sonuç | **10/10 geçti** |
| Run kimliği | _⏳ eklenecek_ |
| Ekran görüntüsü | _⏳ `deliverables/img/testing-lab.png`_ |

Her koşu `python -m gc_agent.runner real --confirm-real --evaluate --note "..."` komutuyla yeniden çalıştırılabilir. Prosedür: `docs/09-gercek-test-runbook.md`.
