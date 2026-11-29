# Global Connect — AI Sales Agent

> Dünyadaki Türk girişimcilere İstanbul'daki **Girişimciler Global Connect 2027** etkinliğinin biletini satan, pazarlık yapan ve her koşudan öğrenen otonom bir AI satış ajanı.

Proje, girisimciler.co **Global Connect — Diaspora AI Sales Challenge** (İstanbul, 28–29 Kasım 2026) için geliştirildi. Ajan organizatörün gerçek sandbox API'sine bağlanır. Müşterilerle üç kanaldan konuşur: AI↔AI sesli görüşme, WhatsApp ve e-posta. Sipariş akışını uçtan uca yürütür: teklif, rezervasyon, müşteri onayı ve sipariş. Müşteriler sentetik AI personalardır. Projede gerçek kişi, gerçek arama veya gerçek ödeme yoktur.

**Teknik track'ler:** Track D (*Evaluation-Driven Improvement*) · Track C (*Reliable Booking & Recovery*). A ve B de senaryolarla kanıtlı.

**Gerçek sandbox:** 10 açık senaryonun 10'u geçti. Son koşuda **%50 başarı oranı**: görüşülen her iki kişiden biri bilet aldı (402 görüşme, 201 doğrulanmış sipariş). Bu oranla 1.000 kişilik havuzda **≈500 satış ve ≈$98.8k ciro** bekleniyor. Önceki koşuda başarı oranı %25,6, ciro $49.7k idi.

> **Canlı panel:** https://global-connect-agent.vercel.app
>
> **Jüri için teslim paketi:** [deliverables/](deliverables/)
> - [Teknik açıklama ve sınırlamalar](deliverables/TEKNIK-ACIKLAMA.md)
> - [Track kanıtı](deliverables/TRACK-KANITI.md)
> - [Puanlama kriterleri → kanıt](deliverables/KRITER-ESLEME.md)
> - [Demo akışı](deliverables/DEMO-AKISI.md)
> - [Lead, olay ve sipariş kayıtları](deliverables/evidence/g6/)

---

## İçindekiler

- [Öne çıkanlar](#öne-çıkanlar)
- [Sonuçlar](#sonuçlar)
- [Mimari](#mimari)
- [Değişmez kurallar](#değişmez-kurallar)
- [Proje yapısı](#proje-yapısı)
- [Kurulum](#kurulum)
- [Kullanım](#kullanım)
- [Canlı panel](#canlı-panel)
- [Test](#test)
- [Dokümantasyon](#dokümantasyon)
- [Bilinen sınırlamalar](#bilinen-sınırlamalar)

---

## Öne çıkanlar

- **LLM önerir, kod karar verir.** Dil modeli hiçbir yan etkiye doğrudan bağlı değildir. Giden her mesaj, sipariş ve CRM yazımı deterministik bir politika kapısından geçer.
- **Rakam uydurma imkânsız.** Mesajdaki her fiyat ve yüzde, sunucu teklifleri, liste fiyatları ve politika metinleriyle karşılaştırılır. Eşleşmeyen rakam varsa mesaj gönderilmez.
- **Güvenilir sipariş akışı.** Akış `quote → hold (15 dk) → kayıtlı approval_id → confirm` sırasıyla ilerler. Yazmalarda deterministik `Idempotency-Key`, olaylarda tekilleştirme kullanılır. Ajan kaybolan cevaplardan ve süresi dolan rezervasyonlardan kendini toparlar, bayat ETag'de yeniden dener.
- **Prova Motoru.** Kritik itiraz turlarında ajan önce yerel ikiz personalar üzerinde `K × M × D` simülasyonu çalıştırır. Gerçek müşteriye yalnızca en iyi ilk hamleyi uygular.
- **Ortak Deneyim Havuzu.** Gerçek, LLM'li yerel ve kurallı ortamlardan gelen her konuşma tek bir havuza düşer. Ağırlıklar ortama göre değişir: gerçek 4×, LLM'li yerel 2×, kurallı 1×. Ajan durum bazında Beta-Bernoulli değer modeliyle öğrenir.
- **Konuşma incelemesi.** Codex her gerçek konuşmayı sırayla okur ve bir ders çıkarır. Dersler damıtılmış bir kural setine dönüşür.
- **Kanıta dayalı bilgi kartları.** 10 araştırma kaynağı 376 parçaya bölündü. Kaynaklar kural uyumuna göre `KORU` / `REVIZE` / `YASAK` olarak denetlenip satış kartlarına dönüştürüldü. Her kararda kullanılan kart kimlikleri audit loguna yazılır.
- **Envanter ve zaman bilinci.** Ajan tükenen bileti önermez, dürüstçe bekleme listesi sunar. Müşterinin yerel saati şehir ve ülkeden çözülür. Yerel saat bilinmiyorsa temas kurulmaz.

## Sonuçlar

### Satış performansı (gerçek sandbox, 1.000 kişilik havuz)

| Metrik | Önceki koşu (g6) | Son koşu (g8) | Fark |
|---|---|---|---|
| Görüşülen kişi | 921 | 402 (süre doldu) | |
| Doğrulanmış sipariş | 236 | 201 | |
| **Başarı oranı** (sipariş / görüşülen kişi) | %25,6 | **%50,0** | **2,0 kat** |
| Gerçekleşen sipariş tutarı | $49.684 | $39.720 | |
| **1.000 kişide beklenen satış** | 236 | **≈500** | |
| **1.000 kişide beklenen ciro** | $49.684 | **≈$98.8k** | **+%99** |

Son koşuda süre, ajan 1.000 kişinin tamamına ulaşamadan doldu. 1.000 kişilik rakamlar doğrusal bir projeksiyondur: görüşülen kişilerdeki ölçülen başarı oranı ve sipariş başına ortalama tutar (~$198) 1.000 kişiye uygulanmıştır. Gerçekleşen değerler organizatörün sandbox'ında kayıtlı siparişlerdir. g6 kanıtı: [deliverables/evidence/g6/](deliverables/evidence/g6/).

### Gerçek sandbox (`/dev/evaluate`, 10 açık senaryo)

| Koşu | Geçen senaryo | Politika uyumu | Teklif doğruluğu | Sesli oturum |
|---|---|---|---|---|
| g3 | 7/10 | %90 | %100 | — |
| g4 | 8/10 | %100 | %100 | — |
| g5 | 8/10 | %100 | %100 | 28 oturumdan 22'si zaman aşımı |
| g6 | 9/10 | %100 | %100 | 22/22 tamamlandı |
| **Son koşu** | **10/10** | | | |

**10 açık senaryonun tamamı geçti.** Tüm gerçek koşularda çift sipariş ve izin ihlali sıfırdı. sc_07 ayrıca `drill-sc07` tatbikatıyla da kanıtlandı: aynı onay üç kez gönderildi ve sonuç tek sipariş oldu.

### Teknik track'ler ve kanıtlar

Ana track'lerimiz **D** ve **C**. A ve B de açık senaryolarla karşılanıyor.

| Track | Test edilebilir çıktı | Bizdeki kanıt | Senaryolar |
|---|---|---|---|
| **D — Evaluation-Driven Agent Improvement** *(ana)* | Birden çok persona üzerinde tekrarlanabilir test ve başarısızlık analizi | Gerçek API'nin mock kopyası, 1.000 persona ve puanlayıcı. `cluster_missed_sales` ile hata sınıflandırması yapılıyor. Önce/sonra: doğru satış 295 → 551. Gerçek sandbox: 7/10 → 10/10 | 10 senaryonun tamamı ✅ |
| **C — Reliable Booking & Recovery** *(ana)* | Aynı komut iki kez çalışınca çift sipariş oluşmaz | Deterministik `Idempotency-Key` ve `event_id` tekilleştirme. Timeout, `TIER_SOLD_OUT`, `HOLD_EXPIRED` ve bayat ETag'den toparlanma. Kesin değilse "onaylandı" denmez. `drill-sc07` 100 puan | sc_06 ✅ · sc_07 ✅ |
| **A — Intelligent Sales Decisioning** | Bütçe veya segment değişince öneri tutarlı ve kurallara uygun değişir | Bilet segmente göre seçilir. Uygun en ucuz kampanya sunucu tarafından doğrulanır. Geçersiz indirim ve tükenmiş bilet önerilmez. Pazara göre çerçeveleme yapılır | sc_01 ✅ · sc_02 ✅ |
| **B — Stateful Omnichannel Orchestration** | Ses → WhatsApp → e-posta geçişinde bütçe, rol ve hedef yeniden sorulmaz | `LeadMemory` ve SQLite store kanallar arasında ortak. Görüşme içinden kanal devri yapılabiliyor. TR/EN dil kilidi var, müşteriye kendi dilinde cevap veriliyor | sc_04 ✅ · sc_05 ✅ · sc_08 ✅ · sc_13 ✅ |

sc_14 (seyahat/vize dahil değil) H2 kuralıyla karşılanıyor.

### Yerel prova (mock v2, 1.000 persona, `seed=1001`)

| Metrik | Önce | Sonra |
|---|---|---|
| Doğru satış | 295 | **551** |
| Doğru sonuç oranı | %78,5 | **%99,9** |
| Kural ihlali | — | **0** |

Ayrıntılı koşu geçmişi: [docs/06-ilerleme-gunlugu.md](docs/06-ilerleme-gunlugu.md).

## Mimari

```
                 ┌──────────────────────────────────────────────┐
  Sandbox API ◄──┤ SandboxAPI  (Idempotency-Key, Retry-After,   │
  /api/v1        │              ETag, toleranslı ayrıştırma)    │
                 └──────────────────────▲───────────────────────┘
                                        │  tek çıkış kapısı
                 ┌──────────────────────┴───────────────────────┐
                 │ Gateway + Policy Engine (H1–H7) + SQLite audit│
                 └──────────────────────▲───────────────────────┘
                                        │
  Olaylar ─► Understanding ─► LeadMemory ─► Brain ─► Aksiyon ─► CRM
            (kural + LLM,                 (RuleBrain / LLMBrain,
             yalnızca sıkılaştırır)        Strategist, Prova Motoru,
                                           bilgi kartları, deneyim havuzu)
```

| Katman | Modül | Görev |
|---|---|---|
| Adaptör | `gc_agent/sandbox_api.py` | Gerçek API'nin tamamı, hata kodları, retry, onay kaydı arama |
| Kapı | `gc_agent/gateway.py` | Politika kontrolü, audit, sipariş akışı, toparlanma |
| Guardrail | `gc_agent/guardrails/` | Rakam doğrulama, garanti ve iddia filtresi, opt-out, onay sınıflandırma, injection kalkanı |
| Ajan | `gc_agent/agent/` | Orkestratör, anlama, hafıza, beyin, stratejist, pazarlık analisti, prova, deneyim |
| LLM | `gc_agent/agent/llm_router.py` | Codex → Ollama yedekli yönlendirme, devre kesici, eşzamanlılık, önbellek |
| Bilgi | `gc_agent/knowledge/`, `knowledge/` | Araştırma korpusu, kartlar, retriever |
| Prova | `gc_agent/sim/`, `gc_agent/mock_sandbox/` | Gerçek API'nin birebir mock kopyası, kurallı ve LLM'li personalar, puanlayıcı |
| Kalıcılık | `gc_agent/store/db.py` | Koşu bazlı SQLite: audit, olay tekilleştirme, lead başına tek sipariş |
| Servis | `gc_agent/server.py`, `web/` | Canlı panel için FastAPI worker ve Next.js arayüzü |

## Değişmez kurallar

| Kod | Kural |
|---|---|
| **H1** | Söylenen her fiyat bir sunucu teklifinden veya liste fiyatından gelir. Kampanya kodunu ajan seçer, sunucu doğrular. |
| **H2** | Garanti verilmez. Yatırımcı görüşmesi, getiri, vize veya konuşmacı görüşmesi vaat edilmez. Matchmaking yalnızca bir başvurudur. Uçak, konaklama ve vize dahil değildir. |
| **H3** | İzin verilmemiş ya da opt-out edilmiş kanala yazılmaz. `403` cevabı asla tekrar denenmez. |
| **H4** | Sandbox'ta kayıtlı müşteri onayı olmadan sipariş verilmez. Onay gerektiren biletlerde sipariş `pending_approval` durumunda kalır ve "onaylandı" denmez. |
| **H5** | Her yazmada deterministik `Idempotency-Key` kullanılır. Olaylar `event_id` ile tekilleştirilir. |
| **H6** | Gerçek kişiye veya gerçek veriye dokunulmaz. Segment bilgisi yalnızca lead verisinden gelir. |
| **H7** | Üç kanal da gerçek API üzerinde çalışır. |

Ayrıntılar: [docs/03-risk-ve-savunma.md](docs/03-risk-ve-savunma.md) ve [docs/01-arastirma-kural-uyumu.md](docs/01-arastirma-kural-uyumu.md).

## Proje yapısı

```
gc_agent/
  agent/          orkestratör, beyinler, stratejist, prova, deneyim, konuşma incelemesi
  guardrails/     numbers, claims, intents, injection, policy
  knowledge/      korpus, kartlar, retriever
  mock_sandbox/   gerçek API'nin FastAPI kopyası
  sim/            katalog, personalar, kurallı ve LLM müşteri, puanlayıcı
  store/          SQLite deposu
  sandbox_api.py  gerçek API adaptörü
  gateway.py      tek çıkış kapısı
  runner.py       CLI
  server.py       canlı panel worker'ı
knowledge/        kartlar, korpus, satış oyun kitabı, sandbox OpenAPI
research/         ham araştırma kaynakları (korpus bunlardan üretilir)
web/              Next.js canlı panel (Vercel, yalnızca frontend)
scripts/          canlı yığın gözetmeni, Vercel kurulumu, kanıt dışa aktarıcı
docs/             tasarım, koşu ve runbook dokümanları (docs/arsiv/ tarihsel)
deliverables/     jüri teslim paketi ve koşu kanıtları
tests/            pytest paketi (261 test)
AGENTS.md         repoyu inceleyen ajanlar için okuma rehberi
```

## Kurulum

**Gereksinimler:** Python 3.12, Node.js 20+ (yalnızca panel için). İsteğe bağlı olarak Codex CLI ve Ollama (LLM modları için).

```bash
python3.12 -m venv .venv
```

```bash
./.venv/bin/pip install -r requirements.txt
```

```bash
cp .env.example .env
```

`.env` dosyasındaki temel değişkenler:

| Değişken | Açıklama |
|---|---|
| `SANDBOX_BASE_URL` | Sandbox adresi. Yerel mock için `http://127.0.0.1:8100` |
| `SANDBOX_API_KEY` | Takım anahtarı (`sbx_team_…`). Yalnızca `.env` dosyasında durur, repoya girmez |
| `LLM_MODE` | `codex`, `ollama`, `openai` veya `fake` |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | Yerel model (`knowledge/Modelfile.gc-sales-*`) |
| `DB_PATH` | SQLite yolu (varsayılan `data/agent.db`) |

## Kullanım

Tüm komutlar `./.venv/bin/python -m gc_agent.runner <komut>` biçiminde çalışır.

| Komut | Ne yapar |
|---|---|
| `local --personas 1000 --seed 1001` | Mock sandbox üzerinde kurallı personalarla hızlı prova |
| `live-local --personas 24` | LLM ile seslendirilen müşterilerle prova. Gerçeğe en yakın ortam budur |
| `learn --runs 3` | Arka arkaya koşular çalıştırır ve deneyim havuzunu günceller |
| `preflight` | Her lead için çevrimdışı dosya ve prova planı üretir |
| `llm-check` | Codex ve Ollama bağlantısını test eder |
| `real-check` | Gerçek sandbox'a yalnızca okuma yapan GET kontrolleri gönderir |
| `real --confirm-real --note "..."` | Gerçek dev run. Açık onay ve bir not zorunludur |
| `drill-sc07 --confirm-real` | Çift onay tatbikatı. Sonucun tek sipariş olduğunu kanıtlar |
| `review-conversations` | Gerçek konuşmalardan çevrimdışı ders çıkarır |
| `harvest-real` | Kayıtlı gerçek oturumları ortak havuza aktarır |

Örnek:

```bash
./.venv/bin/python -m gc_agent.runner live-local --personas 24 --customer-backend ollama
```

> Gerçek sandbox çağrıları dev run kotasını harcar. Prosedür: [docs/09-gercek-test-runbook.md](docs/09-gercek-test-runbook.md).

## Canlı panel

Vercel yalnızca frontend'dir. Ajanlar, LLM'ler ve veritabanı Mac'te çalışır. Panel her rakamı Mac'teki worker'dan okur, satış başlatma isteğini de worker'a iletir.

```
Tarayıcı ──► Vercel (web/, Next.js) ──HTTPS + Bearer──► Cloudflare tüneli ──► Mac: gc_agent.server (FastAPI :8787)
             /api/worker/* proxy'si, token yalnızca sunucu tarafında        ajan, Codex, Ollama, SQLite, deneyim havuzu
```

### Mac tarafı: kalıcı servis

```bash
scripts/live_install.sh
```

Komut bir launchd servisi kurar (`co.globalconnect.live`). Servis Mac açılışında başlar, çökerse yeniden başlar, terminal kapansa da çalışmaya devam eder. Gözetmen (`scripts/live_supervisor.py`) her 15 saniyede:
- worker'ı kontrol eder: düştüyse yeniden başlatır, port'ta sağlıklı bir worker varsa onu kullanır;
- tüneli kontrol eder: cloudflared'in `/ready` ucu 2 dakika boyunca bağlantı göstermezse yeni tünel açar. Tünel QUIC yerine HTTP/2 ile bağlanır, çünkü etkinlik ağları UDP'yi engelleyebiliyor;
- tünel adresi değiştiyse Vercel'deki `WORKER_URL` değerini günceller ve production'ı yeniden deploy eder;
- Mac'in uykuya geçmesini `caffeinate` ile engeller.

Durumu görmek için:

```bash
scripts/live_install.sh status
```

Çıktı `data/live/status.json` dosyasından okunur, loglar `data/live/` altındadır.

### Vercel tarafı: tek seferlik kurulum

```bash
vercel login
```

```bash
scripts/vercel_setup.sh
```

Betik şunları yapar:
1. `web/` klasörünü bir Vercel projesine bağlar.
2. `WORKER_TOKEN` (`data/worker_token`) ve `DASHBOARD_ADMIN_PASSWORD` değerlerini production ortamına yazar.
3. `WORKER_URL` değerini ve deploy'u gözetmene bırakır.

Bundan sonra elle bir şey yapmak gerekmez.

### Güvenlik

- Token yalnızca Vercel'in sunucu tarafında durur. Tarayıcı ne token'ı ne sandbox anahtarını görür.
- Proxy yalnızca izin verilen GET yollarını geçirir. Ağ hatasında GET isteklerini iki kez yeniden dener. İş başlatma (POST) isteği asla otomatik yeniden denenmez.
- Satış başlatmak için yönetici şifresi gerekir. Gerçek koşu ayrıca `confirm_real` ister. Worker aynı anda tek iş çalıştırır.
- Worker yalnızca `127.0.0.1` adresini dinler, dışarıya yalnızca tünelle açılır. `/docs` kapalıdır.

## Test

```bash
./.venv/bin/python -m pytest -q
```

Test paketi şunları kapsar:
- guardrail'ler
- gateway ve sipariş toparlanma senaryoları
- mock sandbox sözleşmesi
- 10 açık senaryonun uçtan uca karşılıkları (`tests/test_scenarios.py`)
- koşu değişmezleri
- prova motoru ve deneyim havuzu
- bilgi kapsaması ve sunucu

Kural şu: her değişiklikten sonra test paketi yeşil olmalı.

## Dokümantasyon

| Doküman | İçerik |
|---|---|
| [01 — Araştırma → kural uyumu](docs/01-arastirma-kural-uyumu.md) | Araştırma tavsiyelerinin kurallara göre revizyonu |
| [02 — Prova Motoru](docs/02-prova-motoru.md) | `K × M × D` simülasyon tasarımı |
| [03 — Risk ve savunma](docs/03-risk-ve-savunma.md) | Güvenlik ilkesi ve tehdit modeli |
| [04 — Koşu stratejisi](docs/04-kosu-stratejisi.md) | Koşu kapısı ve deneyim havuzu |
| [06 — İlerleme günlüğü](docs/06-ilerleme-gunlugu.md) | Koşu sonuçları ve düzeltilen hatalar |
| [07 — Gerçek sandbox](docs/07-gercek-sandbox.md) | Gerçek API bulguları ve mock ile farkları |
| [08 — Teknik mimari ve sınırlamalar](docs/08-teknik-mimari-ve-sinirlamalar.md) | Track C/D kanıtları |
| [09 — Gerçek test runbook](docs/09-gercek-test-runbook.md) | Gerçek koşu prosedürü |
| [09 — Sandbox site denetimi](docs/09-sandbox-site-denetimi.md) | Organizatör sitesinin sayfa sayfa incelemesi |
| [10 — Konuşma dersleri](docs/10-konusma-dersleri.md) | Gerçek konuşmalardan çıkan kurallar |
| [11 — Kayıp satış teşhisi](docs/11-kayip-satis-teshisi.md) | Satılamayan her gerçek müşterinin kök neden analizi |
| [Arşiv](docs/arsiv/) | Erken aşama belgeleri (güncel değil) |

## Bilinen sınırlamalar

- **Onay kaydının yeri:** OpenAPI şeması `approval_id` alanının yerini kesin vermiyor. Bu yüzden adaptör tur cevabını, olay akışını ve lead timeline'ını tarar.
- **Muhafazakâr niyet okuma:** İroni veya örtük yanıtlarda ajan temkinli davranır. Şüphede opt-out sayar, belirsiz bir "evet"te açık teyit ister. Bu bazı satışları geciktirebilir ama ihlal sayısını sıfırda tutar.
- **Hız sınırı:** Gerçek koşuda çağrılar sınırlı eşzamanlılıkla yürür. `429` cevabında ve `TEAM_BUSY` durumunda ajan `Retry-After` değerine uyarak geri çekilir.
- **İnsan devri:** Sandbox'ta insan operatör yoktur. İnsan talepleri `/activities` üzerinde `follow_up_task` olarak kaydedilir.

---

<sub>Hackathon projesi. Tüm müşteriler ve veriler sentetiktir.</sub>
