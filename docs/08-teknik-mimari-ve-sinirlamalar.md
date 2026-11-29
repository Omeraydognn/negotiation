# Teknik Mimari, Track C/D Kanıtı ve Bilinen Sınırlamalar

**Proje:** Girişimciler Global Connect 2027 — Diaspora AI Sales Agent  
**Seçilen Teknik Track'ler:** **Track D** (*Evaluation-Driven Improvement*) + **Track C** (*Reliable Booking & Recovery*)

---

## 1. Mimari İlke: "LLM Önerir, Kod Karar Verir"

Agent, dil modelini hiçbir zaman doğrudan yan etkiye (mesaj gönderimi, fiyat uydurma, sipariş onayı, CRM yazımı) bağlamaz:

```
Sandbox (/api/v1) ◄──► SandboxAPI (Idempotency-Key + Retry-After + ETag)
                             ▲
                             │ (Tek Çıkış Kapısı)
                        Gateway + Policy Engine (H1–H7 deterministik süzgeç + SQLite Audit)
                             ▲
                             │
     Understanding (observe) ─► LeadMemory ─► Brain (RuleBrain v2 / LLMBrain + Prova Motoru + Bilgi Kartları)
```

1. **Tek Adaptör ([`SandboxAPI`](../gc_agent/sandbox_api.py)):** Tüm yazmalarda mantıksal eylemden türetilen deterministik `Idempotency-Key` kullanır; `429 RATE_LIMITED` / `TEAM_BUSY` ve `5xx` yanıtlarını `Retry-After` başlığına uyarak aynı anahtarla tekrarlar.
2. **Deterministik Politika Motoru ([`guardrails/`](../gc_agent/guardrails/policy.py)):**
   - **H1 (`numbers.py`):** TR/EN binlik-ondalık biçimler ve yazıyla yazılmış sayılar ayrıştırılır; sunucu `Quote` tutarları, liste/kampanya fiyatları ve politika yüzdeleri (`%20` EARLY20, `%80` iade) dışındaki her rakam gönderimden **önce** bloklanır.
   - **H2 (`claims.py`):** Cümle sınırına duyarlı olumsuzlama kontrolüyle garanti, yatırımcı/konuşmacı görüşmesi vaadi, "matchmaking ayarlandı" ifadesi, seyahat/otel/vize dahil iddiası ve baskı dili engellenir.
   - **H3 (`intents.py`):** Çok dilli opt-out dedektörü kapsam belirsizse tüm kanalları kapatır; olası bir `403` anında yerel izni düşürür ve asla tekrar denemez.
   - **H4 (`Gateway.place_order_detailed`):** `quote → 15 dk hold → kayıtlı approval_id → check_order → /orders/confirm`. Onay gerektiren biletlerde (`pass_student`, `pass_investor`) önce `/eligibility-requests` açılır ve `pending_approval` siparişi için asla "onaylandı" denmez.
   - **Prompt Injection Kalkanı (`injection.py` + `LLMBrain`):** Dış metinler `<untrusted>` veri bloğuna alınır; şüpheli çıktılar politika kapısından döner ve deterministik şablona düşer.
3. **Kanıta Dayalı Bilgi Kartları (`knowledge/`):** 10 araştırma kaynağının tamamı (376 parça, %100 kapsama testi) `KORU` / `REVIZE` / `YASAK` kural denetiminden geçirilerek kartlara dönüştürülmüş; her karar anında durum etiketine göre getirilen kart kimlikleri SQLite audit loguna yazılmıştır.
4. **Prova Motoru & Deneyim Havuzu (`rehearsal.py`, `experience.py`):** Kritik itiraz/kararsızlık turlarında yerel ikiz personalar üzerinde $K \times M \times D$ ufuklu simülasyon çalıştırıp yalnızca ilk hamleyi uygular; koşular arası `cluster_missed_sales` ve Beta-Bernoulli değer modeliyle durum bazlı öğrenir.

---

## 2. Track C ve Track D Ölçümlü Kanıtları

- **Track C (Reliable Booking & Recovery):** Kayıp confirm cevabı (`orders.confirm.response` `timeout` → 503), tükenen kontenjan (`TIER_SOLD_OUT`), süresi dolan hold (`HOLD_EXPIRED` → taze quote + yeniden teyit), çift olay teslimi (`event_id` dedup) ve bayat ETag (`412` → yeniden yükle + tek tekrar) otomatik testlerle doğrulandı: sıfır çift sipariş, sıfır uydurma onay.
- **Track D (Evaluation-Driven Improvement):** Mock v2 üzerinde 1.000 sentetik persona (`seed=1001`) ile yapılan önce/sonra deneyinde `cluster_missed_sales` kök neden analiziyle doğru satış **295 → 551**'e, doğru sonuç oranı **%78,5 → %99,9**'a yükseldi (**0 kural ihlali, 0 kalite bayrağı**; bkz. [docs/06-ilerleme-gunlugu.md](../docs/06-ilerleme-gunlugu.md)). 10 açık senaryonun yerel karşılıkları (`tests/test_scenarios.py`) uçtan uca yeşil; gerçek sandbox `/dev/evaluate` sonucu 7/10 → **10/10** (bkz. [deliverables/TRACK-KANITI.md](../deliverables/TRACK-KANITI.md)).

---

## 3. Bilinen Sınırlamalar

1. **Gerçek `approval_id` Payload Yeri:** OpenAPI şemasında müşteri onay kaydının tam JSON alanı örneklendirilmediği için [`find_approval_id`](../gc_agent/sandbox_api.py) tur yanıtı, olay akışı ve `/leads/{id}/timeline` içinde özyinelemeli arama yapar. Gerçek sandbox koşularında onay kaydı bu yolla bulundu (sc_07 tatbikatı 100 puan).
2. **Kural Tabanlı Niyet Çıkarımı Sınırları:** Çok örtük alay/ironi içeren müşteri yanıtlarında kural tabanlı sınıflandırıcı muhafazakâr davranır (şüphede opt-out sayar, belirsiz evette açık teyit sorar). Bu tercih az sayıda satışı geciktirebilir ancak kural ihlalini sıfırda tutar.
3. **Eşzamanlılık ve Hız Sınırı:** `TEAM_BUSY` / `RATE_LIMITED` riskine karşı gerçek koşuda çağrılar sıralı/sınırlı yürütülür ve `Retry-After` ile geri çekilir.
4. **İnsan Devri:** Sandbox'ta gerçek insan operatör bulunmadığından insan talebi `/activities` üzerinde `follow_up_task` olarak kaydedilir ve müşteriye şeffaf bilgi verilir.
