# web — canlı panel (Next.js, Vercel)

Canlı adres: **https://global-connect-agent.vercel.app**

Bu klasör yalnızca frontend'dir. Ajan, LLM'ler ve veritabanı Mac'te çalışan worker'dadır (`gc_agent/server.py`). Panel her veriyi oradan okur.

| Dosya | Görev |
|---|---|
| `app/page.tsx` | Panel: KPI'lar, lead listesi ve lead detayı (konuşma, teklif, sipariş, karar zaman çizelgesi), strateji ağacı, öğrenme motoru, iş başlatma |
| `app/api/worker/[...path]/route.ts` | Sunucu tarafı proxy. İzin listesindeki GET yollarını worker'a iletir. Tek POST yolu `api/jobs`'tur ve yönetici şifresi ister. Token tarayıcıya hiç inmez |
| `vercel.json` | Next.js preset ve `fra1` bölgesi |

## Ortam değişkenleri (Vercel, production)

| Değişken | Kaynak |
|---|---|
| `WORKER_URL` | Cloudflare tünel adresi. Mac'teki gözetmen (`scripts/live_supervisor.py`) bunu kendisi günceller ve yeniden deploy eder |
| `WORKER_TOKEN` | Mac'teki `data/worker_token` dosyası |
| `DASHBOARD_ADMIN_PASSWORD` | Mac'teki `data/dashboard_admin_password` dosyası |

İlk kurulum: kök dizinde `vercel login`, ardından `scripts/vercel_setup.sh`.

## Yerelde çalıştırma

```bash
npm install
```

```bash
WORKER_URL=http://127.0.0.1:8787 WORKER_TOKEN=$(cat ../data/worker_token) npm run dev
```
