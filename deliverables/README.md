# Teslim paketi — Global Connect AI Sales Agent

Teslim son saati: **29 Kasım 2026, 16:00**. Bu klasör, organizatörün istediği altı teslimin her birini bir dosyaya veya bağlantıya eşler.

| # | İstenen teslim | Bizdeki karşılığı | Durum |
|---|---|---|---|
| 01 | Çalışan ürün ve kısa canlı demo | Canlı panel: https://global-connect-agent.vercel.app (Vercel → Cloudflare tüneli → Mac worker) ve 3–4 dakikalık demo akışı: [DEMO-AKISI.md](DEMO-AKISI.md) | ✅ ürün · ⏳ prova |
| 02 | Kaynak kod veya erişilebilir uygulama | [github.com/Omeraydognn/negotiation](https://github.com/Omeraydognn/negotiation) | ✅ |
| 03 | Tek sayfalık teknik açıklama ve bilinen sınırlamalar | [TEKNIK-ACIKLAMA.md](TEKNIK-ACIKLAMA.md) | ✅ |
| 04 | Seçilen track için ölçülebilir kanıt | [TRACK-KANITI.md](TRACK-KANITI.md) (Track D ve Track C) | ✅ |
| 05 | İncelenebilir lead durumu, olaylar ve sipariş sonuçları | [evidence/g6/](evidence/g6/): 1.000 lead'lik gerçek sandbox koşusunun dışa aktarımı. Canlıda panelin lead ekranı | ✅ |
| 06 | Agent Testing Lab'de ölçümlü en az bir açık test çalışması | Gerçek sandbox `/dev/evaluate`: 10 açık senaryonun 10'u geçti. Kayıt organizatörün Testing Lab panelinde. Özet: [TRACK-KANITI.md §3](TRACK-KANITI.md#3-agent-testing-lab) | ✅ |

Puanlama tablosundaki her kriterin kanıtı: [KRITER-ESLEME.md](KRITER-ESLEME.md).

## Kanıt dosyalarını yeniden üretmek

Dışa aktarıcı veritabanını salt-okunur açar, koşu sürerken de güvenle çalışır.

```bash
python3 scripts/export_evidence.py --run g6
```

Çıktı (`deliverables/evidence/<koşu>/`):

| Dosya | İçerik |
|---|---|
| `summary.json` | Koşu özeti: lead durumları, sipariş sayısı ve durumları, ciro, kanal başına mesajlar, politika blokları |
| `leads.csv` | Lead başına son durum, CRM aşaması, sipariş ve mesaj sayısı |
| `leads.json` | Lead'lerin tam kaydı ve ajan hafızası |
| `orders.json` | Siparişler (`confirmed_mock` / `pending_approval`) |
| `quotes.json` | Sunucudan alınan teklifler |
| `conversations.json` | Üç kanaldaki tüm mesajlar |
| `audit_log.jsonl` | Zaman damgalı karar, gözlem, politika kontrolü ve API olayları |

Tüm müşteriler ve veriler sentetik sandbox personalarıdır.
