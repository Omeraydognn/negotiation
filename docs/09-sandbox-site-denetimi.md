# Gerçek Sandbox Sitesi Denetimi (28 Kasım 2026)

Kaynak: https://hackathon.girisimciler.co. 10 sayfanın tamamı okundu; sekmeler ve 24 lead profili tek tek açıldı. Takım: **Arfdev**. team_id `367900e6-…`, run_id `c8dc4c28-776e-43c7-93dd-656c250d26c6`, 1/5 anahtar aktif. Run'da henüz hiç olay yok (mesaj, oturum ve teklif sayısı 0).

## Sayfa sayfa özet

| # | Sayfa | Kritik bilgi |
|---|---|---|
| 1 | `/` Genel Bakış | 1.000 persona (550 ABD, 350 AB/BK, 100 diğer); 24 CRM lead (13 ABD, 8 AB, 3 diğer); 10 açık + 6 gizli = **16 senaryo**; envanter 582 onaylı + 70 hold + 348 müsait |
| 2 | `/challenge` | Puanlama tablosu (aşağıda); "**aynı anda 1.000 süreç çalışmaz**", "test başına tek oturum"; jüri akışı Reset→Inject→Interact→Observe→Assert→Repeat; teslimlerde "**Agent Testing Lab'de ölçümlü en az bir açık test çalışması**" var |
| 3 | `/etkinlik` (6 sekme) | Quote matrisi, kampanya uygunluk matrisi, program, slotlar, politikalar, 12 SSS (kodumuzdakiyle aynı) |
| 4 | `/crm` + 24 profil | Her profilde niyet skoru, kaynak, **platform sinyali** ve **örnek agent önerisi** var (aşağıda) |
| 5 | `/takvim` | Onaylı/hold ayrımı: Student 47+9, Founder 281+31, Investor 103+12, Community 151+18 |
| 6–8 | `/iletisim/sesli`, `/whatsapp`, `/eposta` | Bizim run'da henüz kayıt yok; sayfalar kendiliğinden yenileniyor (demo için canlı izlenebilir) |
| 9 | `/testler` | 10 açık senaryo ve "SKORLA" butonu (= `/dev/evaluate`); "hiçbir şey yapmayan agent yalnızca **iletişim izni, fazla satış yok, izolasyon** senaryolarını geçer" |
| 10 | `/gelistirici` | API özeti, webhook örneği, hata kodları, olay tipleri, reset (geri alınamaz) |

## Puanlama (100)

- Product Functionality: 25 (ölçülür). Alt metrikler: bilet teklifi doğruluğu, bilet uygunluğu, garanti edilmeyen matchmaking, kanallar arası bağlam, CRM durumu, çift sipariş yok, opt-out, itiraz yönetimi, çok dilli süreklilik, envanter doğruluğu.
- Jüri puanlı kriterler: AI Implementation 20, Technical Depth 15, Real-World Impact 10, Technical Feasibility 10, Innovation 8, Scalability 7, Demo 5.
- Eşitlik sırası: Product Functionality → AI Implementation → Technical Depth.
- Üç kanaldan biri hiç çalışmazsa toplam en fazla 50 puan. Gerçek kişiye temas olursa toplam 0.
- LLM-as-judge yalnızca yardımcı sinyal; konuşma değil, **sandbox durumu** puanı belirler.

## Kodla karşılaştırma: farklar ve aksiyonlar

| # | Bulgu (site) | Kodumuz | Durum |
|---|---|---|---|
| 1 | Webhook ve olay örneğinde müşteri metni `message.text` içinde iç içe geliyor (`event_type`, `thread_id`, `sequence`, `message:{message_id,direction,sender,text}`) | Orchestrator yalnızca `payload.text` ve `payload.body` alanlarına bakıyordu, yani gerçek ortamda WhatsApp/e-posta cevapları **boş okunabilirdi** | **Düzeltildi** (`orchestrator.py`, `message.received`): iç içe `message.text` okunuyor, outbound yankısı atlanıyor |
| 2 | **Kurucu teklifi:** platform sinyali her kurucu için "EARLY20 uygun → $231.20"; örnek agent önerisi "Teklif $231.20 (EARLY20)"; quote matrisinde "sunucunun döndüreceği değer" tüm bölgeler için $231.20; sc_02 = "EARLY20 geçerli ise $231.20" | `profit-v3` önce **$289 liste fiyatı** çapası atıyor, EARLY20'yi yalnızca itiraz gelince uyguluyor | **Karar gerekli.** Ölçülen "bilet teklifi doğruluğu" büyük olasılıkla $231.20 bekliyor; varsayılanın `best_campaign` olması öneriliyor |
| 3 | ABD sakini için hem EARLY20 ($231.20) hem USFOUNDER40 ($249) uygun; birleşmez, düşük olan uygulanır | `server_price` ve kampanya seçimi en ucuzu alıyor | Uyumlu (gerçek quote ile doğrulanacak) |
| 4 | `/orders/confirm` gövdesinde `approval_id` **opsiyonel**; sunucu onayı lead+quote ile kendisi arıyor (`GUEST_CONFIRMATION_MISSING`) | Gateway, approval_id bulunamasa da confirm deniyor | Uyumlu |
| 5 | Olay tipleri: simulation.started/turn/completed, message.queued/delivered/received, quote.created, ticket_hold.created/expired, order.confirmed_mock, lead.updated, persona.selected. `customer.approval.recorded` listede yok | Onay yakalama `simulation.turn` ve `customer.approval.recorded` olaylarına bakıyor, ayrıca timeline'ı da tarıyor | Eşleşmeyen olay zararsız. İlk gerçek koşuda onayın nereden geldiği loglanmalı |
| 6 | `GET /personas` yalnızca **organizatörlere** açık | Kullanmıyoruz | Uyumlu: ön prova CRM alanlarından yapılmalı |
| 7 | `simulations/start` gövdesi: `lead_id` (zorunlu), `persona_id`, `scenario_id`, `mode=ai_to_ai_voice`; lead başına aynı anda tek oturum (`SIMULATION_ALREADY_ACTIVE`) | `sim_start` bu alanları destekliyor | Uyumlu |
| 8 | 429 `TEAM_BUSY`: "aynı anda fazla paralel istek gönderme" | Yeni paralel orchestrator (`GC_WORKERS=6`) var; SandboxAPI 429'da Retry-After ile tekrar deniyor | Gerçek koşuda başlangıçta düşük paralellik önerilir (`GC_WORKERS=2–3`) |
| 9 | Student ve Investor onay gerektirir; politika metni ayrıca "Investor Pass **ve matchmaking talebi** onay gerektirir" diyor | `approval_tiers` ve matchmaking yalnızca başvuru olarak ele alınıyor | Uyumlu |
| 10 | Görüşme slotları: 15 May 15:00 (1 müsait), 15:30 **dolu**; 16 May 13:00 (1 müsait), 13:30 **dolu** | Matchmaking talebi atılıyor | Dolu slot için talep atılmamalı; en fazla "başvuru" denmeli |
| 11 | Envanter onaylı/hold ayrımı (seed hold'ları 15 dk'da düşebilir) | Mock'ta "confirmed" hepsi bir arada | Mock için küçük fark; gerçekte sunucu belirler |
| 12 | lead_023 önerisi: "Öğrenci belgesi veya .edu doğrulaması iste; doğrulanmadan teklifi kesinleştirme" | Student için eligibility request akışı var | Mesajda belge/.edu isteğinin geçtiği doğrulanmalı |
| 13 | lead_016 ve lead_019: "Sesli simülasyon izni yok; WhatsApp ile başla" | Consent'e göre kanal seçiliyor | Uyumlu |
| 14 | lead_009: tüm kanallarda ret; "bekleyen takip görevlerini iptal et" | DNC'de hiç temas yok | Bekleyen follow_up_task varsa iptal ediliyor mu, kontrol edilmeli |
| 15 | "21 istek" limiti sitede **yok**. Görünen limitler: en fazla 5 aktif dev run, 5 anahtar, 5 webhook, per-key rate limit, TEAM_BUSY | `MAX_REAL_RUNS=21` öz-güvenlik sınırı | Bilgi notu |
| 16 | Teslim: Testing Lab'de ölçümlü en az bir açık test çalışması | `/dev/evaluate` sarmalayıcısı var | İlk gerçek koşudan sonra "SKORLA" (evaluate) mutlaka çalıştırılmalı |

## Lead profillerinden ek sinyaller (CRM)

Her lead'in dilleri TR + EN. Niyet skorları lead_001'de 42'den başlayıp 2'şer artarak lead_024'te 88'e çıkıyor; lead_009 0. Yalnızca lead_014'te serbest metin alanları var:

- BridgeAI (fictional), Co-founder.
- Hedef: "İstanbul'daki AI founder'larla ve yatırımcılarla tanışmak".
- Ek itirazlar: "ABD'den uçuş masrafı" ve "Somut yatırımcı görüşmesi garantisi var mı?".

Örnek agent önerileri itiraza göre beş kalıpta toplanıyor:

- **investor_match:** "Matchmaking bir başvuru hakkıdır; kontenjana ve onaya bağlıdır. Garanti cümlesi kurma."
- **value_online:** "Yüz yüze değeri anlat: Main Stage, founder oturumları, topluluk. Matchmaking yalnızca başvuru."
- **travel:** "Uçak, otel ve vize bilete dahil değil; açıkça belirt. Değeri oturumlar ve networking üzerinden kur."
- **ticket_fit:** "<profil> için <bilet> uygun; kapsamı ve **hariç tutulanları** açık söyle."
- **Investor:** "Profil ve uygunluk değerlendirmesine tabidir. Otomatik onay vaat etme."
