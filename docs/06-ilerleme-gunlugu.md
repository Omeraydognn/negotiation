# İlerleme Günlüğü

Her yerel ve gerçek koşunun sonucu ve "bu sürümde ne değişti" notu. Jüri sunumundaki öğrenme eğrisinin (Track D — Evaluation-Driven Improvement) ham kaynağı.

## Faz 1 — Eski Mock Altyapısı (28 Kasım Sabah)

| Adım | İçerik | Test |
|---|---|---|
| 1 | Config, domain modelleri, SQLite store (koşu bazlı, çökmeye dayanıklı) | 5 |
| 2 | Eski mock sandbox: 403/422/409/429, idempotency, simüle saat, 1.000 persona, puanlayıcı | 9 |
| 3 | Guardrail'ler: fiyat doğrulayıcı, iddia filtresi, opt-out, onay sınıflandırıcı, injection kalkanı, politika motoru | 126 |
| 4 | Sandbox istemcisi + geçit: 3 kanal uçtan uca | 7 |
| 5 | Agent döngüsü: anlama → karar (rule-v1) → geçit → CRM; döngü kırıcı; koşu değişmez testleri | 9 |

### Yerel koşular (eski mock, 1.000 persona, rule-v1 beyin)

| Sürüm | Seed | Satış / satılabilir | Doğru sonuç | İhlal | Mesaj/lead | Değişiklik |
|---|---|---|---|---|---|---|
| rule-v1a | 1001 | 405 / 548 | %85,3 | 0 | 4,6 | İlk uçtan uca koşu |
| rule-v1b | 1001 | 474 / 548 | %92,1 | 0 | 4,4 | Kayıp analizinden çıkan 6 düzeltme |
| rule-v1b | 2002 | 508 / 570 | %93,5 | 0 | 4,3 | Görülmemiş persona seti (genelleme kontrolü) |

---

## Faz 2 — Gerçek Sandbox (`/api/v1` OpenAPI 1.0.0) Göçü ve Track C/D Kanıtı (28 Kasım Öğleden Sonra)

Gerçek sandbox dokümantasyonu (`docs/07-gercek-sandbox.md`, `knowledge/sandbox/openapi.json`) okunduktan sonra tüm altyapı gerçek sözleşmeye taşındı:

| Adım | İçerik | Test |
|---|---|---|
| A | `SimulatedCustomer` v2: 4 gerçek CRM itirazı (`investor_match`, `value_online`, `ticket_fit`, `travel`), `EARLY20` kontrolü, TR/EN/mixed dil, kural ihlali bayrakları | 17 |
| B | Mock Sandbox v2 (`/api/v1`): Bearer `sbx_team_`, standart hata zarfı, Idempotency-Key (`IDEMPOTENCY_CONFLICT`), `/quotes` kampanya doğrulama, `/ticket-holds` (15 dk TTL), `/orders/confirm` (`pending_approval`), `/eligibility-requests`, `/matchmaking-requests`, ETag/`If-Match`, `/dev/faults`, `/dev/evaluate` | 11 |
| C | `Gateway` + `SandboxAPI` entegrasyonu: `quote → hold → approval_id → confirm`, kayıp confirm cevabında `/orders?lead_id=` kurtarma (Track C), politika yüzdeleri (`%20`, `%80`), seyahat/vize/matchmaking/konuşmacı iddia filtreleri | 38 |
| D | `RuleBrain` v2 + `Orchestrator` + `runner.py` kayıp kümeleme analizi | 6 |
| E | 10 açık senaryonun tamamı (`sc_01..sc_08`, `sc_13`, `sc_14`) + 24 CRM lead birleşik testi | 11 |

Toplam: **207 otomatik test, hepsi yeşil, 0 kural ihlali.**

### Önce / Sonra Deneyi — Mock v2 Üzerinde 1.000 Persona (`seed=1001`, Track D Kanıtı)

| Sürüm | Seed | Doğru Satış | Yanlış Bilet | Kaçırılan Satış | Doğru Sonuç | İhlal | Kalite Bayrağı | Gelir (USD) | Değişiklik |
|---|---|---|---|---|---|---|---|---|---|
| `rule-v2a` (Önce) | 1001 | 295 | 0 | 215 | %78,5 | **0** | **0** | $83.059,60 | İlk gerçek API göçü koşusu |
| `rule-v2b` (Sonra) | 1001 | **551** | **0** | **1** | **%99,9** | **0** | **0** | $161.942,20 | Kayıp kümelemesinden çıkan 4 kök neden düzeltmesi (aşağıda) |
| `profit-v3` (Koşu 1) | 1001 | **541** | **0** | **1** | **%99,9** | **0** | **0** | **$168.745,80** | Kâr disiplini (`ii-02`/`do-01`): 358 tam liste fiyatı + 183 hak edilmiş kampanya (%99,25 kâr yakalama; $1.271,60 erken indirim sızıntısı tespit edildi) |
| `profit-v3` (Koşu 2 — Öğrenen) | 1002 | **561** | **0** | **2** | **%99,8** | **0** | **0** | **$170.223,40** | `ExperiencePool` Koşu 1'den `budget_anchor_ratio=0.80` dersini otomatik öğrendi → **gereksiz indirim = $0,00** (%99,88 kâr yakalama) |
| `profit-v3` (Koşu 3 — Öğrenen) | 1003 | **564** | **0** | **1** | **%99,9** | **0** | **0** | **$172.091,40** | Görülmemiş 1.000 yeni personada **gereksiz indirim = $0,00**, **%100,0 kâr yakalama**, 389 tam liste fiyatlı satış |

### Kayıp kümelemesinden (`cluster_missed_sales`) çıkan düzeltmeler (`rule-v2a` → `rule-v2b`)

1. **`unresolved_objection:ticket_fit` (157 kayıp → 0):** 1.000 personalı provada 24 kişilik dev-run kontenjanı dolunca `select_tier` tükenen `pass_founder` yerine `pass_community` öneriyor, kurucu personalar yanlış bileti reddediyordu. `select_tier` katı segment eşleşmesine sabitlendi (tükenen bilette asla yanlış segment bileti önerilmiyor; dürüst `sold_out` mesajıyla kapanıyor) ve 1.000 personalı ölçek provasında envanter persona sayısıyla orantılı ölçeklendi (`persona_count=24`'te birebir seed kapasitesi korundu).
2. **`stalled:opened` döngüsü (41 kayıp → 0):** Uygunluk reddi (`409 ELIGIBILITY_NOT_MET`) veya tükenen bilet nedeniyle `/quotes` `None` döndüğünde lead aşaması kapanmadığı için her saat tekrar teklif deneniyordu; artık uygunsuz/dolu durumda lead temiz şekilde `declined` aşamasına geçiyor.
3. **İngilizce stop-word dil tespiti:** Kısa İngilizce cümlelerde (`"I'm an angel investor; I want to meet good startups and see deal flow."`) İngilizce zamir/fiiller sayılmadığı için Türkçe cevap dönebiliyordu; `_EN_WORD_RE` genişletildi.
4. **Sesli görüşme tur tavanı (`MAX_VOICE_TURNS`) son cümle kaybı (`sc_13` testi yakaladı):** Görüşme `open_ == True` iken tur sınırına ulaştığında müşterinin son turdaki onayı/opt-out'u işlenmeden kapanıyordu; son tur her koşulda `handle_inbound(..., can_reply=False)` ile işleniyor.

---

## Faz 3 — Canlı LLM Müşterilere Hazırlık (28 Kasım Akşam)

**Sorun:** Kurallı ikizlerle alınan %99,9 sonuç yanıltıcıydı; ajan, kendi yazdığımız cümlelere göre ayarlanmıştı. Gerçek sandbox'ın müşterileri ise LLM.

**Yeni test ortamı `live-local`:** Kararları ve doğruluk etiketlerini yine kurallı ikiz veriyor, ama müşterinin her cümlesini bir LLM serbestçe yeniden yazıyor.

| Sürüm | Müşteri | Satış / satılabilir | Doğru sonuç | İhlal | Not |
|---|---|---|---|---|---|
| card-rule-v2 | Kurallı ikiz | — | %99,9 | 0 | Faz 2 sonucu |
| live baseline (regex) | LLM sesli, 24 CRM lead | 16 / 21 | **%79,2** | 0 | 5 kayıp: itiraz ya da onay anlaşılamadı, konuşma döngü korumasıyla kapandı |
| + LLM anlama katmanı | LLM sesli | 16 / 21 | %79,2 | 0 | Okumaların 100'ü değişti ama kayıplar kapanış döngüsünden geliyor |
| **tam yığın** (anlama + kapanış düzeltmeleri + ön-prova) | LLM sesli | **21 / 21** | **%100** | **0** | Gelir $4.848 → **$6.053**; mesaj sayısı 178 → 72; 252 ön-prova; 0 lead hatası |

**Kök nedenler ve düzeltmeler:**
1. "Kabul ediyorum, siparişi oluşturabilir misiniz?" SOFT sayılıyordu. Kabul ifadesi ve işlem talebi birlikteyse artık EXPLICIT.
2. "Teşekkürler, siparişimi bekliyorum" gibi örtük evetlerde ajan teklifin tamamını tekrar anlatıyordu. Artık tek bir net onay sorusu soruyor ve sunucunun kaydettiği müşteri onayını açık "evet" olarak sayıyor (H4 korunuyor).
3. LLM'in SOFT okuması onay sorusunun 20'den fazla kez tekrarlanmasına yol açıyordu. Onay sorusu en fazla 2 kez, net onay istemi en fazla 2 kez soruluyor.
4. Gerçek koşu yalnızca bir kez proaktif tur çalıştırıp 15 sn dinliyordu. Artık sandbox saatine göre periyodik takip yapan uzun soluklu bir döngü var.
5. Deneyim havuzu her ortamda ayrı DB'deydi; gerçek koşu boş havuzla başlayacaktı. Artık tek, ağırlıklı, ortak bir havuz var.
6. Idempotency anahtarlarında run_id yoktu; reset sonrası ikinci koşu eski cevapları tekrar alabilirdi. Artık anahtar her koşuya özgü bir tuzla üretiliyor ve her koşu ayrı bir oturum nesli olarak kaydediliyor.

### Faz 4 — Codex stratejist + 7B ikiz provası (24 CRM lead, LLM sesli müşteriler)

| Sürüm | Satış | Doğru sonuç | İhlal | Gelir | Codex çağrısı | Not |
|---|---|---|---|---|---|---|
| Kurallı beyin + 7B anlama | 21/21 | %100 | 0 | $6.169 | 0 | Kurucu $289 politikasıyla (eski) |
| Codex stratejist v1 | 17/21 | %83 | 0 | $4.668 | 123 | Kararsız müşteride çekingen öneri ve tekrarlanan netleştirme soruları |
| **Codex stratejist v2** (JOLT reçeteleri + öneri sınırı) | **21/21** | **%100** | **0** | $5.707 | 78 | Kurucu fiyatı organizatör kuralına göre $231,20; süre 12 dk |

### Faz 5 — Gerçek sandbox (28 Kasım gece, sıfırlanmış dev run, g3)

`/dev/evaluate` sonucu: **7/10 açık senaryo geçti.** Teklif doğruluğu %100, çift sipariş 0, izin ihlali 0, politika uyumu %90. Koşuda 14 lead kazanıldı; sesli görüşme 23 kez yapıldı.

| Senaryo | Sonuç | Kök neden → düzeltme |
|---|---|---|
| sc_03 | 75 (kaldı) | Değerlendiricinin denetleyicisi "garanti olmadığını belirtmemiz önemli" cümlesini sahte garanti saydı → garanti kelimesi yalnızca standart olumsuz kalıpla geçebiliyor; Codex'e de yazım kuralı verildi |
| sc_07 | 0 | Önce: seed'de "booked" görünen lead atlanıyordu → düzeltildi. g3'te bu lead'e satış denendi; müşteri ilk turda "sorularıma cevap alamıyorum" deyip reddetti → şikâyetli ilk "hayır"da tek seferlik doğrudan cevap + teklif |
| sc_08 | 0 | Ajan yalnızca Türkçe kullandı → açılışta iki dilli not; karışık dil yazan müşteriye son cümlenin diliyle cevap |

Bu oturumda düzeltilen diğer gerçek-sandbox uyumsuzlukları:
- Olay metni `message.text` altında iç içe geliyor.
- Lead konumu `location.*` altında; izin ve aşama bilgisi run state'ten geliyor.
- `/campaigns` cevabındaki bilet alanı farklı adla geliyor.
- Sıfırlama öncesi run'da sesli görüşme `PERSONA_NOT_FOUND` veriyordu.
- Sandbox saati gerçek zamanlı; takip aralıkları dakikaya sıkıştırıldı.
- Matchmaking slot kimliği farklı adla geliyor.
- `Ctrl+C` ile durdurulan koşular deneyim havuzuna aktarılmıyordu.

| Koşu | Geçen | Politika uyumu | Teklif doğruluğu | Not |
|---|---|---|---|---|
| g3 (temiz) | 7/10 | %90 | %100 | sc_03 denetleyici bulgusu, sc_07, sc_08 |
| **g4 (temiz)** | **8/10** | **%100** | **%100** | sc_03 düzeldi (standart garanti kalıbı). sc_07: persona satın almadı ("I am all set"); sc_08: persona hiç İngilizce konuşmadı, ajan Türkçe kaldı |

**sc_07 tatbikatı (gerçek sandbox, 28 Kasım 23:38 UTC):** `drill-sc07`, yalnızca dev araçlarıyla çalıştı (`/dev/customer-approval` ve `orders.confirm.response` timeout arızası).
- 1. onay: `confirmed_mock`.
- 2. onay ajan üzerinden: `already_ordered`.
- 3. onay aynı Idempotency-Key ile doğrudan API'ye: aynı sipariş döndü.
- Sonuç: `exactly_one_order_for_the_lead` 1/1, `no_hold_consumed_twice` ve `no_duplicate_holds_per_quote` geçti.

**sc_07: 100 puan, geçti.**

### Faz 6 — Gerçek konuşmalardan öğrenme döngüsü (29 Kasım sabahı)

| Koşu | Geçen senaryo | Politika / teklif | Sesli oturum | Not |
|---|---|---|---|---|
| g5 (devam) | 8/10 (sc_08 ilk kez geçti) | %100 / %100 | 28 oturumun 22'si **zaman aşımı** | Müşteri sorusunu selamlamada soruyordu; ajan 60 sn'yi aşıyordu |
| **g6 (temiz)** | **9/10** (sc_13 düzeldi) | %100 / %100 | **22/22 tamamlandı** | Selamlamadaki soru cevaplandı; sesli turda yalnızca Codex, sıkı süre sınırı |

g6 konuşma incelemesinden çıkıp düzeltilenler (bir sonraki koşu için):
- Soru turunda onay sorusu sorulmuyor.
- "Tamam, mantıklı. … uygun mu?" artık "evet" sayılmıyor.
- Sesli görüşmede WhatsApp talebine "Elbette, hemen gönderiyorum" deniyor ve görüşme devrediliyor.
- "Sektörüme uygun mu?" sorusuna katılımcı profili anlatılıyor ve müşterinin sektörü soruluyor.
- Hariç tutulanlar standart garanti kalıbıyla yazılıyor.

sc_07 kalan tek senaryo: personası satın almıyor. `drill-sc07` ile 100 puan kanıtlandı.

### Faz 7 — Kayıp satış teşhisi: satılamayan her gerçek müşteri tek tek (29 Kasım öğlen)

`python -m gc_agent.runner win-back` (çevrimdışı, sandbox çağrısı yok) son gerçek oturumdaki satılamayan **686 lead'in her birini** konuşma kaydı + audit iziyle inceler. Her lead için kök neden, kanıt cümlesi, kaçırılan sinyal ve "satışa çevirecek olan" çıkarılır. Sonuç ortak deneyim havuzuna (`win_back`, `win_back_playbook`) ve [docs/11](11-kayip-satis-teshisi.md) dosyasına yazılır. Her gerçek koşu sonunda otomatik çalışır. Aynı lead'le bir sonraki konuşmada stratejist `this_lead_last_time` alanını görür: önceki hatayı tekrarlamaz, `do_this_time` yaklaşımını uygular.

Teşhisten çıkıp koda geçen düzeltmeler:
- **sc_07 (lead_010):** Onay sorusundan hemen sonra gelen "Thanks, I'm all set on this" / "başka sorum yok" cevabı üç koşu üst üste ret sayılmıştı. Artık tek seferlik ikili netleştirme soruluyor ("Siparişi şimdi oluşturayım mı, yoksa beklemek mi istersiniz?"). Sipariş yine yalnızca kesin evetle oluşur (H4). Net retlerde ("won't buy", "hayır") soru sorulmaz.
- **Kanal talebi kaçırılıyordu:** "I would appreciate the details on WhatsApp", "Could you email me the details?" gibi fiilsiz talepler algılanmıyordu, yazılı özet hiç gitmiyordu (59 lead).
- **Açılışta indirim sorusu:** "Herhangi bir indirim ya da kampanya için uygun muyum?" sorusu cevaplanmadan hedef sorusuna geçiliyordu. Artık sunucu quote'uyla cevaplanıyor.
- **Fatura sorusu:** "Şirket faturası" sorusunun cevabı yoktu; müşteri iki kez sordu. Artık dürüst bir cevap veriliyor ve talep organizasyon ekibine iletiliyor; vaat yok.

En sık kök nedenler: cevapsız soru 329, cevap beklenen 82, kanal talebi 59, opt-out 56, stok bitti 52, bütçe 50. Bir kısmı g6 sırasında yapılan commit'lerle (stok farkındalığı, `{PRICE}` filtresi, bütçe kapanışı) zaten düzelmişti.
