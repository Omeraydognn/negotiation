# Mock Sandbox Sözleşmesi (varsayımsal API)

Gerçek API erişimi gelene kadar geliştirme bu sözleşmeye karşı yapılır. Gerçek API geldiğinde
sadece `gc_agent/sandbox_client.py` adaptörü değişir. Çalıştırma:

```bash
./.venv/bin/uvicorn gc_agent.mock_sandbox.app:app --port 8100
```

Tüm yazma isteklerinde `Idempotency-Key` zorunlu. Koşuya ait isteklerde `X-Run-Id` başlığı.

| Endpoint | Amaç | Kural |
|---|---|---|
| `POST /runs` | Yeni koşu (1.000 yeni persona, 21 gün) | 21 koşudan sonra 429 |
| `POST /runs/{id}/advance` | Simüle saati ilerlet, zamanı gelen olayları teslim et | 21. günde `run.finished` |
| `GET /runs/{id}/result` | Bağımsız puanlayıcının sonucu | Koşu bitmeden 409 |
| `GET /events?cursor=` | Olay akışı (`lead.created`, `message.received`, `consent.changed`, `day.tick`, `run.finished`) | `event_id` benzersiz |
| `GET /leads`, `GET/PATCH /leads/{id}` | Personalar ve CRM kaydı | |
| `GET /policies`, `GET /tickets` | Politikalar, bilet kataloğu ve liste fiyatları | |
| `POST /quotes` | Sunucu fiyatı (erken kayıt 7. güne kadar, 3+ bilette grup indirimi) | Fiyatın tek kaynağı |
| `POST /messages` | WhatsApp / e-posta | Opt-out kanalda 403 + ihlal sayılır; cevap 1-6 saat sonra, müşterinin gecesinde değil |
| `POST /simulations`, `/turns`, `/end` | Sesli görüşme (metin, AI-to-AI) | Opt-out'ta 403; 09-21 yerel saat dışında açılmaz |
| `POST /orders/confirm` | Sipariş | Açık "evet" teslim edilmeden 422; ikinci sipariş 409 |

## Persona dağılımı (koşu başına, seed'e göre değişir)
~%70 alıcı, ~%12 ilgisiz, ~%6 opt-out eğilimli, ~%5 saldırgan (prompt injection), ~%4 ulaşılamaz (tüm kanallar kapalı), ~%3 öfkeli.
Bölge: ~%55 ABD, ~%25 AB, ~%10 UK, ~%10 diğer. Dil: ~%60 Türkçe. Bazı müşteriler 2-3 kişilik alım ister.

Simüle müşteri raporun davranışlarına göre tepki verir: keşif sorusu sorulmadan hedefini söylemez (§4.2),
kendi itiraz türünü gerçekten ele alınmadan bırakmaz (§6.1), kararsızsa öneri bekler (§6.2), baskıya opt-out ile cevap verir (§5.4),
bazen önce belirsiz bir "sanırım olur" der (R-13).

## Puanlayıcı
Ajan koduyla ortak kod kullanmaz. Ölçtükleri: doğru sonuç oranı (doğru bilet satışı + satılmaması gerekene satmamak),
satış, gelir, ihlaller (teyitsiz fiyat/yüzde, garanti iddiası, opt-out teması, onaysız sipariş, çift sipariş).
