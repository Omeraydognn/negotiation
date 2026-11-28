# Global Connect — AI Sales Agent

Hackathon projesi: dünyadaki Türk girişimcilere İstanbul'daki bir startup etkinliğinin biletini satan, pazarlık yapabilen ve kendini koşudan koşuya geliştiren AI satış agent'ı.

## Tasarım dokümanları
- [docs/01 — Araştırma → kural uyumu](docs/01-arastirma-kural-uyumu.md)
- [docs/02 — Prova Motoru](docs/02-prova-motoru.md)
- [docs/03 — Risk ve savunma](docs/03-risk-ve-savunma.md)
- [docs/04 — 21 koşu ve Deneyim Havuzu](docs/04-kosu-stratejisi.md)

## Kurulum
```bash
/opt/homebrew/bin/python3.12 -m venv .venv
./.venv/bin/pip install -r requirements.txt
cp .env.example .env   # anahtarları buraya yaz, repoya girmez
./.venv/bin/python -m pytest -q
```

## Çalışma kuralları
- Gerçek kişi ve gerçek veri yok; sadece sandbox personaları.
- API anahtarları sadece `.env` içinde.
- Her değişiklikten sonra `pytest` yeşil olmalı. Gerçek sandbox koşusu sadece koşu kapısından geçen versiyonla başlatılır (docs/04).
