# AGENTS.md — bu repoyu inceleyen ajanlar için rehber

**Proje:** Global Connect — Diaspora AI Sales Challenge için otonom outbound bilet satış ajanı.
**Canlı panel:** https://global-connect-agent.vercel.app
**Track'ler:** D (Evaluation-Driven Improvement) ve C (Reliable Booking & Recovery).

Önce [deliverables/README.md](deliverables/README.md) dosyasını okuyun. Organizatörün istediği altı teslim orada tek tabloda, her biri bir dosyaya bağlı. Puanlama kriterlerine göre kanıt eşlemesi: [deliverables/KRITER-ESLEME.md](deliverables/KRITER-ESLEME.md).

## Okuma sırası

1. **Mimari ilke:** `gc_agent/gateway.py` dosyasındaki tek çıkış kapısı. Giden her mesaj ve sipariş `gc_agent/guardrails/policy.py` dosyasından geçer.
2. **Sipariş güvenilirliği (Track C):** `Gateway.place_order_detailed` ile `gc_agent/sandbox_api.py` (Idempotency-Key, Retry-After). Testleri `tests/test_gateway.py` ve `tests/test_scenarios.py` dosyalarında.
3. **Karar döngüsü:** `gc_agent/agent/orchestrator.py`. Akış: olay → anlama → hafıza → beyin/stratejist → aksiyon → CRM.
4. **Değerlendirme (Track D):** `gc_agent/sim/` (personalar, müşteriler, puanlayıcı), `gc_agent/mock_sandbox/app.py` (gerçek API kopyası), `gc_agent/agent/experience.py`, `gc_agent/agent/rehearsal.py`.
5. **Kanıt:** `deliverables/evidence/g6/`, 1.000 lead'lik gerçek sandbox koşusunun salt-okunur dışa aktarımı.

## İddiaları doğrulamak

Test paketini çalıştırın. Ağ ve API anahtarı gerektirmez, beklenen sonuç 261 testin geçmesidir:

```bash
python3.12 -m venv .venv && ./.venv/bin/pip install -r requirements.txt && ./.venv/bin/python -m pytest -q
```

Çift siparişin olmadığını kanıt dosyasından kontrol edin. Beklenen değer `0`:

```bash
python3 -c "import json;print(json.load(open('deliverables/evidence/g6/summary.json'))['leads_with_more_than_one_order'])"
```

Yerel prova (mock sandbox ve kurallı personalar) API anahtarı gerektirmez:

```bash
./.venv/bin/python -m gc_agent.runner local --personas 200 --seed 1001
```

## Dizinler

| Dizin | İçerik |
|---|---|
| `gc_agent/` | Ajan kaynak kodu (Python 3.12) |
| `tests/` | pytest paketi |
| `web/` | Next.js panel (Vercel). Yalnızca frontend, veriyi Mac'teki worker'dan alır |
| `scripts/` | Canlı yığın gözetmeni, Vercel kurulumu, kanıt dışa aktarıcı |
| `knowledge/` | Araştırmadan türetilen bilgi kartları, korpus, satış oyun kitabı, sandbox OpenAPI |
| `research/` | Ham araştırma kaynakları (Türkçe rehberler). Korpus bunlardan üretilir |
| `docs/` | Tasarım ve koşu günlükleri. `docs/arsiv/` tarihseldir, güncel durumu yansıtmaz |
| `deliverables/` | Jüri teslim paketi |

## Kurallar (değiştirirken)

- Fiyat, yüzde veya kampanya bilgisi LLM'den gelmez. Tek kaynak sunucu teklifi ve katalogdur.
- Gerçek sandbox çağrısı `.env` dosyasındaki `SANDBOX_API_KEY` ile ve açık onayla yapılır (`--confirm-real`). Anahtar repoda yoktur.
- Her değişiklikten sonra `pytest` yeşil olmalıdır.
