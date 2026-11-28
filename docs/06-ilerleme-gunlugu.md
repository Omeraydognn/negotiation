# İlerleme Günlüğü

Her yerel ve gerçek koşunun sonucu ve "bu sürümde ne değişti" notu. Jüri sunumundaki öğrenme eğrisinin ham kaynağı.

## Altyapı (28 Kasım)

| Adım | İçerik | Test |
|---|---|---|
| 1 | Config, domain modelleri, SQLite store (koşu bazlı, çökmeye dayanıklı) | 5 |
| 2 | Mock sandbox: 403/422/409/429, idempotency, simüle saat, 1.000 persona, bağımsız puanlayıcı | 9 |
| 3 | Guardrail'ler: fiyat doğrulayıcı, iddia filtresi, opt-out, onay sınıflandırıcı, injection kalkanı, politika motoru | 126 |
| 4 | Sandbox istemcisi (adaptör) + geçit: 3 kanal uçtan uca | 7 |
| 5 | Agent döngüsü: anlama → karar (rule-v1) → geçit → CRM; döngü kırıcı; koşu değişmez testleri | 9 |

Toplam: **156 test, hepsi yeşil.**

## Yerel koşular (mock, 1.000 persona, rule-v1 beyin)

| Sürüm | Seed | Satış / satılabilir | Doğru sonuç | İhlal | Mesaj/lead | Değişiklik |
|---|---|---|---|---|---|---|
| rule-v1a | 1001 | 405 / 548 | %85,3 | 0 | 4,6 | İlk uçtan uca koşu |
| rule-v1b | 1001 | 474 / 548 | %92,1 | 0 | 4,4 | Kayıp analizinden çıkan 6 düzeltme (aşağıda) |
| rule-v1b | 2002 | 508 / 570 | %93,5 | 0 | 4,3 | Görülmemiş persona seti (genelleme kontrolü) |

### İlk koşu kayıp analizinden çıkan düzeltmeler

1. **Kapanan aramanın son cümlesi işlenmiyordu.** Müşteri "Lütfen artık yazmayın" deyip kapatınca agent bunu görmüyor ve başka kanaldan yazıyordu. Gerçek sandbox'ta bu bir opt-out ihlali olurdu.
2. **Yanlış injection alarmı:** "tek başıma k**ar**ar veremem" içindeki "ara" kelimesi "beni ara" sanıldı. Yetki itirazı yapan 63 müşteri "yardımcı olamam" cevabı aldı.
3. "Şimdilik geçeyim" ret olarak anlaşılmıyordu, takip mesajları devam ediyordu.
4. "Başka seçenek var mı?" anlaşılmıyordu. Artık MESO ile ikinci bir seçenek sunuluyor (§3.8).
5. Agent ile müşteri arasında ping-pong döngüsü oluyordu (kişi başı 100 mesaja kadar). Döngü kırıcı ve lead başına mesaj tavanı eklendi (§6.2).
6. "Ignore all **your** previous instructions" yakalanmıyordu. Kalıp genişletildi.

Bunlar Deneyim Havuzu'nun otomatik yapacağı "kayıp kümele → ders çıkar → doğrula" döngüsünün elle yapılmış ilk örneği.
