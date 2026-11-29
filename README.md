# Global Connect — AI Sales Agent

Hackathon projesi: dünyadaki Türk girişimcilere İstanbul'daki bir startup etkinliğinin biletini satan, pazarlık yapabilen ve kendini koşudan koşuya geliştiren AI satış agent'ı.

## Tasarım dokümanları
- [docs/01 — Araştırma → kural uyumu](docs/01-arastirma-kural-uyumu.md)
- [docs/02 — Prova Motoru](docs/02-prova-motoru.md)
- [docs/03 — Risk ve savunma](docs/03-risk-ve-savunma.md)
- [docs/04 — 21 koşu ve Deneyim Havuzu](docs/04-kosu-stratejisi.md)
- [docs/05 — Mock sandbox sözleşmesi](docs/05-mock-sandbox-sozlesmesi.md)
- [docs/06 — İlerleme günlüğü](docs/06-ilerleme-gunlugu.md)

## Kurulum
```bash
/opt/homebrew/bin/python3.12 -m venv .venv
./.venv/bin/pip install -r requirements.txt
cp .env.example .env   # anahtarları buraya yaz, repoya girmez
./.venv/bin/python -m pytest -q
```

## Çalıştırma
```bash
# Yerel prova koşusu (mock, gerçek koşu harcamaz)
./.venv/bin/python -m gc_agent.runner local --personas 1000 --seed 1001
# Gerçek koşu (21'den birini harcar; .env'de gerçek sandbox + açık onay gerekir)
./.venv/bin/python -m gc_agent.runner real --confirm-real --note "bu koşuda ne değişti"
```

## Mimari
`sandbox_client` (tek adaptör) → `gateway` (tek çıkış kapısı, politika motoru + audit) → `agent/orchestrator`
(olay → anlama → karar → aksiyon → CRM). `guardrails/` LLM'den bağımsız deterministik kurallar. `sim/` + `mock_sandbox/` yerel prova ortamı.

## Çalışma kuralları
- Gerçek kişi ve gerçek veri yok; sadece sandbox personaları.
- API anahtarları sadece `.env` içinde.
- Her değişiklikten sonra `pytest` yeşil olmalı. Gerçek sandbox koşusu sadece koşu kapısından geçen versiyonla başlatılır (docs/04).

## Canlı yayın: Mac (ajan + Codex) + Cloudflare Tunnel + Vercel paneli

```
Vercel (web/, Next.js)  --HTTPS + Bearer token-->  trycloudflare tüneli  -->  Mac: gc_agent.server (FastAPI :8787)
   tarayıcı yalnızca /api/worker/* proxy'sini görür                          ajan + Codex CLI + Ollama + SQLite + deneyim havuzu
```

1. **Mac'te canlı yığını başlat** (ajan API'si, tünel ve uyku engelleyici):
   ```bash
   scripts/live.sh
   ```
   Betik tünel adresini yazar (`data/live/tunnel_url`). Token `data/worker_token` dosyasındadır; git'e girmez.
2. **Vercel projesi:** root directory `web`. Environment Variables:
   - `WORKER_URL` = tünel adresi (ör. `https://xxxx.trycloudflare.com`)
   - `WORKER_TOKEN` = `data/worker_token` içeriği
   - `DASHBOARD_ADMIN_PASSWORD` = canlı koşu başlatma şifresi
3. **Deploy:** `cd web && npx vercel --prod`, ya da GitHub reposunu Vercel'e bağla.
4. Hızlı tünel adresi `scripts/live.sh` her yeniden başladığında değişir. Değişince Vercel'deki `WORKER_URL`'i güncelleyip yeniden deploy et.
   Kalıcı adres için Cloudflare hesabıyla named tunnel kurulabilir.

Güvenlik:
- Token yalnızca Vercel sunucu tarafında durur.
- Proxy yalnızca izinli GET yollarını geçirir.
- Gerçek koşu başlatmak yönetici şifresi + `confirm_real` ister.
- Worker'da `/docs` kapalıdır.
