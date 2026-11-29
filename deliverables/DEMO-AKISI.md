# Canlı demo akışı (3–4 dakika)

Jüri kuralı: demo gerçek API çağrıları ve sandbox durumu üzerinden yapılmalı. Hazır video ya da yalnızca arayüz göstermek yeterli değil. Bu yüzden her adımda sandbox'tan gelen bir kanıt gösteriliyor.

## Hazırlık (demodan 15 dk önce)

1. Mac'te canlı yığını başlat:
   ```bash
   scripts/live.sh
   ```
2. Tünel adresi değiştiyse Vercel'deki `WORKER_URL` değerini güncelleyip yeniden deploy et.
3. Panelin açıldığını ve `/health` uç noktasının `sandbox: real` döndüğünü kontrol et.
4. Sekmeleri hazırla:
   - **Sekme 1:** panel
   - **Sekme 2:** organizatör sitesinde Agent Testing Lab sonucu (10/10)
   - **Sekme 3:** GitHub reposu
5. Yedek: internet ya da tünel düşerse [evidence/g6/](evidence/g6/) dosyaları ve Testing Lab ekran görüntüsü gösterilir.

## Akış

| Süre | Ekran | Söylenecek | Gösterilecek kanıt |
|---|---|---|---|
| 0:00–0:25 | Panel genel bakış | "Agent'ımız 1.000 sentetik diaspora girişimcisine üç kanaldan bilet satıyor. Başarıyı konuşmayla değil, sandbox'taki doğrulanmış siparişle ölçüyoruz." | KPI'lar: lead sayısı, sipariş, ciro, politika bloğu |
| 0:25–1:15 | Tek lead detayı (sesli görüşme → WhatsApp → e-posta) | "Müşteri ses kanalında bütçesini ve hedefini söyledi. WhatsApp ve e-postada bunlar tekrar sorulmuyor. Fiyat sunucu teklifinden geliyor, kampanya kodunu sunucu doğruluyor." | Konuşma, quote kimliği ve tutarı, sipariş durumu |
| 1:15–1:45 | Aynı ekranda karar zaman çizelgesi | "LLM yalnızca öneri yapıyor. Her mesaj politika kapısından geçiyor: teyitsiz rakam, garanti vaadi ya da izinsiz kanal varsa mesaj gönderilmiyor." | `outbound.check` ve bloklanan deneme kaydı |
| 1:45–2:25 | Reliability (Track C) | "Aynı onay üç kez geldi, timeout enjekte edildi, yine tek sipariş oluştu. 1.000 lead'de birden fazla siparişi olan lead sayısı sıfır." | `drill-sc07` sonucu ve `summary.json` içindeki `leads_with_more_than_one_order: 0` |
| 2:25–3:15 | Öğrenme ekranı (Track D) | "Her koşuyu ölçüp hatayı sınıflandırıyoruz. Gerçek sandbox'ta 7/10 ile başladık, 10/10'a çıktık. Yerelde 1.000 personada doğru satış 295'ten 551'e yükseldi." | Deneyim havuzu eğrisi ve Testing Lab 10/10 |
| 3:15–3:40 | Kapanış | "Küçük bir satış ekibi bunu bugün kullanabilir: izin ve uyum otomatik, insan devri doğru yerde, her karar denetlenebilir." | GitHub ve teknik açıklama |

## Jüri sorularına hazır cevaplar

- **"LLM fiyat uydurursa?"** Gönderilmez. `numbers.py` mesajdaki her rakamı sunucu teklifleriyle karşılaştırır, eşleşmeyen rakam bloklanır.
- **"Müşteri ne zaman 'evet' demiş sayılıyor?"** Sandbox'ta kayıtlı bir `approval_id` varsa. Belirsiz "evet"te ajan açık teyit ister.
- **"1.000 lead'de ölçek?"** Sınırlı eşzamanlılık, `Retry-After` ile geri basma, `event_id` tekilleştirme, müşterinin yerel saatine göre temas. g6 koşusunda 4.600 olay işlendi.
- **"Maliyet?"** Token başına ücretli API yok. Codex ChatGPT oturumuyla, yedek model Ollama yerelde çalışıyor.
- **"Zayıf noktanız?"** Codex yoğunlukta kuyruğa giriyor, o turda ajan kurallı şablona düşüyor. Ayrıca worker tek makinede çalışıyor. İkisi de teknik açıklamada yazılı.
