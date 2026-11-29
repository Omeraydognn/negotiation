/* Sessizlik Karar Matrisi */

const signals = [
  { id: "isliyor", label: "İşliyor", hint: "Not alıyor, gözü aşağıda", num: "01" },
  { id: "direniyor", label: "Direniyor", hint: "Baş sallamıyor, kollar kapalı", num: "02" },
  { id: "duygusal", label: "Duygusal", hint: "Yüz gergin, ses düştü", num: "03" },
  { id: "kararsiz", label: "Kararsız", hint: "Göz kaçırıyor, soruyu tekrarlıyor", num: "04" },
  { id: "baski", label: "Baskı kuruyor", hint: "Dik bakış, saat, telefon", num: "05" },
  { id: "onayliyor", label: "Onaylıyor", hint: "Omuz gevşedi, kaleme uzandı", num: "06" }
];

const scenarios = [
  { id: "fiyat", label: "Fiyat teklifi verildi", hint: "Rakam masada, itiraz yok", short: "Fiyat teklifi" },
  { id: "itiraz", label: "İtiraz geldi", hint: "Fiyat, rakip ya da ihtiyaç itirazı", short: "İtiraz" },
  { id: "sunum", label: "Ürün sunumu bitti", hint: "Demo bitti, ilk tepki yok", short: "Sunum" },
  { id: "taviz", label: "İndirim isteniyor", hint: "Kapsam sabit, fiyat baskısı var", short: "İndirim" },
  { id: "kapanis", label: "Kapanış anı", hint: "Karar, imza, takvim", short: "Kapanış" }
];

const tactics = [
  {
    id: "hold3",
    name: "Üç saniye kuralı",
    cat: "Bekleme",
    desc: "Cevap vermeden önce sessizce üçe kadar sayın. İlk cümleyi karşı tarafa bırakın.",
    best: "Teklif, itiraz veya zor soru sonrası ilk an."
  },
  {
    id: "handoff",
    name: "Sessizliği devretme",
    cat: "Bekleme",
    desc: "Boşluğu doldurmak yerine karşı tarafın düşünmesine izin verin; kısa bir davetten sonra susun.",
    best: "Karşı tarafın hesaplama yaptığı anlar."
  },
  {
    id: "mirror",
    name: "Aynalama",
    cat: "Dil",
    desc: "Son iki üç kelimeyi soru tonuyla tekrarlayın; açıklama gelene kadar bekleyin.",
    best: "Anlamı belirsiz, yarım bırakılmış itirazlar."
  },
  {
    id: "label",
    name: "Etiketleme",
    cat: "Dil",
    desc: "Karşı tarafın duygusunu ya da duruşunu tahmin edip adlandırın: “Sanki…”",
    best: "Sessizliğin direniş veya hayal kırıklığı taşıdığı anlar."
  },
  {
    id: "audit",
    name: "Suçlayıcı denetim",
    cat: "Dil",
    desc: "Kendi varsayımınızı sorgulayın: “Belki de yanlış anlıyorum…”",
    best: "Karşı taraf itirazında ısrarcıysa."
  },
  {
    id: "name_emotion",
    name: "Duyguyu adlandırma",
    cat: "Dil",
    desc: "Yükselen duyguyu yargılamadan söyleyin, sonra susun. Savunma değil, tanık olun.",
    best: "Ses düştüğünde, yüz gerildiğinde."
  },
  {
    id: "open_q",
    name: "Açık uçlu soru",
    cat: "Sorgu",
    desc: "Tek kelimeyle yanıtlanamayacak bir soru sorun ve cevabı bekleyin.",
    best: "Kararsızlık ve kibar direniş."
  },
  {
    id: "diagnostic",
    name: "Teşhis sorusu",
    cat: "Sorgu",
    desc: "Eksik bilgiyi veya karar ölçütünü bulmaya çalışın; çözüm önermeden önce anlayın.",
    best: "Sessizliğin “anlamadım” anlamına geldiği durumlar."
  },
  {
    id: "reframe",
    name: "Değer çerçevesi",
    cat: "Çerçeve",
    desc: "Fiyatı toplam maliyet, birim ekonomi veya risk üzerinden yeniden çerçeveleyin.",
    best: "Rakam şoku sonrası, indirimden önce."
  },
  {
    id: "objective",
    name: "Nesnel ölçüt",
    cat: "Çerçeve",
    desc: "Tartışmayı irade değil ölçüt zeminine taşıyın: pazar verisi, emsal, standart.",
    best: "Baskı ve kişisel üstünlük kurma girişimleri."
  },
  {
    id: "contingent",
    name: "Koşullu taviz",
    cat: "Taviz",
    desc: "Her esneme bir karşılık taşısın: “Eğer … ise … yapabilirim.”",
    best: "Israrlı indirim talepleri."
  },
  {
    id: "trade",
    name: "Kapsam takası",
    cat: "Taviz",
    desc: "Fiyat yerine kapsamı, süreyi, hacmi veya ödeme planını değiştirin.",
    best: "Bütçe baskısı gerçek ama ihtiyaç esnekse."
  },
  {
    id: "bracket",
    name: "Aralık çapalama",
    cat: "Taviz",
    desc: "Tek rakam yerine iki uçlu bir aralık verin; aralığın içini siz seçin.",
    best: "Fiyat beklentisinin net olmadığı ilk görüşmeler."
  },
  {
    id: "balcony",
    name: "Balkona çıkma",
    cat: "Süreç",
    desc: "Kısa bir ara isteyin; duygu ile kararı birbirinden ayırın.",
    best: "Son anda yükselen gerginlik."
  },
  {
    id: "process",
    name: "Karar süreci haritası",
    cat: "Süreç",
    desc: "Kimin, hangi adımda, hangi ölçütle karar vereceğini netleştirin.",
    best: "Sessizliğin “bu iş bende değil” anlamına geldiği durumlar."
  },
  {
    id: "pressure_test",
    name: "Zaman baskısını test etme",
    cat: "Süreç",
    desc: "Tarihin gerçek bir kısıt mı, yoksa taktik mi olduğunu sorun.",
    best: "İmza gelmiyor ama itiraz da yoksa."
  },
  {
    id: "micro",
    name: "Mikro taahhüt",
    cat: "Kapanış",
    desc: "Büyük evet yerine tek başlıkta küçük evet alın; ilerlemeyi görünür kılın.",
    best: "İtiraz çözüldükten hemen sonra."
  },
  {
    id: "assume",
    name: "Kapanışı varsayma",
    cat: "Kapanış",
    desc: "Onay varmış gibi bir sonraki adımı konuşun; itiraz varsa ortaya çıkar.",
    best: "Sessiz ama olumlu beden dili."
  },
  {
    id: "lock",
    name: "Anlaşmayı kilitleme",
    cat: "Kapanış",
    desc: "Sözlü uzlaşmayı hemen yazıya ve takvime bağlayın.",
    best: "Taviz veya fiyat kabul edildiğinde."
  },
  {
    id: "boundary",
    name: "Sınır cümlesi",
    cat: "Sınır",
    desc: "Nazik ama net bir duruş söyleyin; gerekçeyi uzun uzun savunmayın.",
    best: "Ultimatom ve baskı kurma anları."
  }
];

const cells = {
  "fiyat-isliyor": {
    tactic: "hold3",
    note: "Rakam masada ve henüz itiraz yok. İlk sessizlik genellikle hesaplama anıdır; bu boşluğu doldurmak, kendi fiyatınızı savunmaya başlamanız demektir.",
    script: "Rakamı sindirmeniz için acele etmeyin.",
    time: "3–7 sn",
    trap: "İlk saniyede indirim gerekçesi saymaya başlamak.",
    source: "MIT Sloan"
  },
  "fiyat-direniyor": {
    tactic: "label",
    note: "Sessizlik, rakamın kabul aralığının dışında olduğunu söylüyor olabilir. Karşı argüman yerine gözlemi adlandırın; itirazı siz söylemezseniz o söylemek zorunda kalır.",
    script: "Sanki bu rakam, bütçenizin rahatça taşıyabileceğinin üstünde kalıyor.",
    time: "3–10 sn",
    trap: "Rakamı hemen savunmak veya “nereye kadar esner” diye sormak.",
    source: "Harvard PON"
  },
  "fiyat-duygusal": {
    tactic: "name_emotion",
    note: "Yüzdeki gerginlik fiyatın kendisinden çok, beklenmedik olmasından kaynaklanabilir. Duyguyu adlandırıp susmak, savunma refleksini keser.",
    script: "Bu rakam beklediğinizden yüksek geldi; bunu görüyorum.",
    time: "5–10 sn",
    trap: "Duygu yatışmadan indirim konuşmaya geçmek.",
    source: "PON · Ury"
  },
  "fiyat-kararsiz": {
    tactic: "diagnostic",
    note: "Sessizlik “hayır” değil, “anlamadım” olabilir. Rakamın hangi parçasının belirsiz olduğunu bulun; belirsizliği indirimle çözmeyin.",
    script: "Rakamın neresi net değil: toplam yatırım mı, aylık nakit akışı mı, taahhüt süresi mi?",
    time: "Soru + 5 sn",
    trap: "Anlaşılmamış bir rakamı indirimle anlaşılır kılmaya çalışmak.",
    source: "Sentez"
  },
  "fiyat-baski": {
    tactic: "handoff",
    note: "Karşı taraf sessizliği koz olarak kullanıyorsa, siz konuşarak onu ödüllendirirsiniz. Rakamı tekrar etmeyin; sessizliği paylaşın.",
    script: "Bu rakam üzerinde düşünmeniz için zamanınız var; ben buradayım.",
    time: "10–15 sn",
    trap: "Baskıyı kırmak için kendi kendinize taviz vermek.",
    source: "Harvard PON"
  },
  "fiyat-onayliyor": {
    tactic: "assume",
    note: "Sessizlik olumluysa, evet’i yüksek sesle söyletmeye çalışmak yerine sonraki adıma geçin. Hareket, onayı görünür kılar.",
    script: "O halde başlangıç tarihini ve ilk teslimatı netleştirelim.",
    time: "2–3 sn",
    trap: "Onayı uzun bir özetle geciktirmek.",
    source: "Kapanış tekniği"
  },

  "itiraz-isliyor": {
    tactic: "hold3",
    note: "İtirazın ilk cümlesi genellikle tam itiraz değildir. Kısa bir sessizlik, ikinci ve daha dürüst cümlenin gelmesine yer açar.",
    script: "Devam edin.",
    time: "3–5 sn",
    trap: "İlk cümleye hemen cevap yetiştirmek.",
    source: "MIT Sloan"
  },
  "itiraz-direniyor": {
    tactic: "audit",
    note: "Karşı taraf itirazında ısrarcıysa, onu ikna etmeye çalışmak direnci artırır. Kendi varsayımınızı sorgulayın; belki de yanlış problemi çözüyorsunuz.",
    script: "Belki de yanlış anlıyorum: itiraz fiyata mı, yoksa bu işin önceliğine mi?",
    time: "Soru + 7 sn",
    trap: "Kanıt üstüne kanıt yığmak.",
    source: "Harvard PON"
  },
  "itiraz-duygusal": {
    tactic: "label",
    note: "Öfke çoğu zaman duyulmamış bir endişenin sesidir. Etiket doğruysa karşı taraf “evet” der ve yumuşar; yanlışsa düzeltir. İkisi de ilerlemedir.",
    script: "Bu, size daha önce verilmiş bir sözün tutulmadığı hissini veriyor gibi.",
    time: "5–10 sn",
    trap: "Duyguyu “sakin olun” diye bastırmak.",
    source: "Harvard PON"
  },
  "itiraz-kararsiz": {
    tactic: "open_q",
    note: "Ne istemediğini biliyor ama ne istediğini bilmiyor olabilir. Kapıyı açık uçlu soruyla açın; çözümü erken önermeyin.",
    script: "Sizin için ideal çözüm neye benzerdi?",
    time: "Soru + 10 sn",
    trap: "Kendi çözümünüzü ilk saniyede masaya koymak.",
    source: "Sentez"
  },
  "itiraz-baski": {
    tactic: "objective",
    note: "Sessizlik bir üstünlük kurma hamlesiyse, tartışmayı kişiler arasından çıkarıp ölçüt zeminine taşıyın. Ölçüt, baskıyı etkisiz bırakır.",
    script: "Bu konuda hepimizin kabul edeceği ölçüt ne olabilir?",
    time: "Soru + bekleme",
    trap: "Karşı tarafın çerçevesini kabul edip savunmaya geçmek.",
    source: "Harvard PON"
  },
  "itiraz-onayliyor": {
    tactic: "micro",
    note: "İtiraz çözüldüyse tüm anlaşmaya atlamayın; çözülen başlığı kilitleyin. Küçük evet, büyük evetin taşıyıcısıdır.",
    script: "Bu başlık bizim için kapandı mı?",
    time: "2–3 sn",
    trap: "Çözümü sözlü bırakıp bir sonraki konuya geçmek.",
    source: "Sentez"
  },

  "sunum-isliyor": {
    tactic: "handoff",
    note: "Sunumun son cümlesinden sonra ilk konuşan siz olmayın. Sessizlik, dinleyicinin düşüncesini oluşturduğu yerdir; özet, o düşünceyi böler.",
    script: "Buyurun, ilk izleniminizi merak ediyorum.",
    time: "5–10 sn",
    trap: "Sunumu özetlemeye devam etmek.",
    source: "MIT Sloan"
  },
  "sunum-direniyor": {
    tactic: "open_q",
    note: "Kibar sessizlik, “ikna olmadım” demenin en yaygın yoludur. Beğenmediği yeri doğrudan sorun; savunmaya değil, öğrenmeye geçin.",
    script: "Hangi kısım sizin için en az ikna ediciydi?",
    time: "Soru + 10 sn",
    trap: "Daha fazla özellik ve daha fazla slayt anlatmak.",
    source: "Sentez"
  },
  "sunum-duygusal": {
    tactic: "name_emotion",
    note: "Hayal kırıklığı, beklenti ile görülen arasındaki farktan doğar. Farkı adlandırın; teknik özellikler duyguyu ikna etmez.",
    script: "Beklediğinizden daha farklı bir şey görmüşsünüz gibi.",
    time: "5–10 sn",
    trap: "Teknik özelliklerle duyguyu ezmek.",
    source: "Harvard PON"
  },
  "sunum-kararsiz": {
    tactic: "diagnostic",
    note: "Karar için eksik olan bilgiyi bulun. Çoğu zaman eksik olan fiyat değil; risk, referans veya iç onaydır.",
    script: "Karar vermek için hangi bilgi eksik kalıyor?",
    time: "Soru + bekleme",
    trap: "Eksik bilgi yerine indirim vermek.",
    source: "Sentez"
  },
  "sunum-baski": {
    tactic: "process",
    note: "Sessizlik “bu iş bende değil” anlamına gelebilir. Süreci haritalayın; doğru kişiyle doğru adımda konuşun.",
    script: "Bu değerlendirme kimden geçecek, hangi adımda karar çıkıyor?",
    time: "Soru + 7 sn",
    trap: "Karşınızdakini tek karar verici sanmak.",
    source: "Sentez"
  },
  "sunum-onayliyor": {
    tactic: "micro",
    note: "Olumlu sessizliği hemen büyük bir taahhüde çevirmeyin; küçük bir denemeyle başlayın. Pilot, imzadan daha kolay bir evettir.",
    script: "Bir haftalık pilotla başlayalım mı?",
    time: "2–3 sn",
    trap: "İlk görüşmede yıllık sözleşme istemek.",
    source: "Kapanış tekniği"
  },

  "taviz-isliyor": {
    tactic: "hold3",
    note: "İndirim talebinden sonra sessizlik, talebin ciddiyetini ölçer. Bu boşlukta ilk konuşan taraf genellikle indirimi veren taraf olur.",
    script: "Bu talebi duydum.",
    time: "5–10 sn",
    trap: "Hemen “ne kadar düşünebilirim” demek.",
    source: "MIT Sloan"
  },
  "taviz-direniyor": {
    tactic: "contingent",
    note: "Israrlı indirim baskısı, karşılıksız tavizle bitmez. Her esnemeye bir koşul bağlayın; koşul, tavizi bir hediye olmaktan çıkarır.",
    script: "Fiyatta esneyebilirim; karşılığında taahhüt süresi iki yıl olur.",
    time: "3 sn",
    trap: "Koşulsuz indirim verip sonra koşul aramak.",
    source: "Harvard PON"
  },
  "taviz-duygusal": {
    tactic: "label",
    note: "Bütçe baskısı gerçek olabilir; duyulmak, indirimden önce gelir. Duyguyu duymadan rakamı düşürmek, baskının devam edeceği mesajını verir.",
    script: "Bu bütçeyle gerçekten zorlandığınızı duyuyorum.",
    time: "5 sn",
    trap: "Duyguyu duymadan rakamı düşürmek.",
    source: "Harvard PON"
  },
  "taviz-kararsiz": {
    tactic: "trade",
    note: "Karşı taraf fiyatı tek değişken sanıyor olabilir. Kapsamı açın; aynı bütçe içinde daha az ama daha kritik bir paket çoğu zaman yeterlidir.",
    script: "Fiyatı koruyup kapsamı ayarlayabiliriz: hangi bölüm sizin için gerçekten gerekli?",
    time: "Soru + 7 sn",
    trap: "Tek çözümü indirim sanmak.",
    source: "Sentez"
  },
  "taviz-baski": {
    tactic: "boundary",
    note: "Ultimatom ve sessizlik birlikte geldiğinde, sınır cümlesi ve ardından gelen sessizlik en net cevaptır. Gerekçeyi savunmak yeni bir pazarlık başlatır.",
    script: "Bu noktada daha ileri gidemem.",
    time: "Cümle + 10 sn",
    trap: "Sınırı gerekçelendirip müzakereye açmak.",
    source: "Harvard PON"
  },
  "taviz-onayliyor": {
    tactic: "lock",
    note: "Taviz kabul edildiyse sessizliği kapatın. Sözlü uzlaşma kısa sürede yazıya geçmezse erozyona uğrar; yazı, tavizin faturasını sabitler.",
    script: "Bugün özeti geçeyim, yarın imzaya hazır olsun.",
    time: "2–3 sn",
    trap: "Tavizi “sonra hallederiz” diye bırakmak.",
    source: "Kapanış tekniği"
  },

  "kapanis-isliyor": {
    tactic: "hold3",
    note: "Karar cümlesinden sonra sessizlik, kararın içeride oturmasıdır. Burada konuşmak, son anda yeni bir itiraz davet eder.",
    script: "Karar sizin.",
    time: "5–10 sn",
    trap: "Kapanıştan sonra ek özellik veya ek indirim açmak.",
    source: "MIT Sloan"
  },
  "kapanis-direniyor": {
    tactic: "pressure_test",
    note: "İmza gelmiyorsa direniş karar değil, zamanlama olabilir. Tarihin gerçek bir kısıt mı, yoksa taktik mi olduğunu test edin.",
    script: "Bu tarih neye bağlı: bütçe dönemi mi, başka bir onay mı?",
    time: "Soru + bekleme",
    trap: "Tarihi düşürmek için fiyatı düşürmek.",
    source: "Sentez"
  },
  "kapanis-duygusal": {
    tactic: "balcony",
    note: "Son anda yükselen duygu, karar verememenin gerginliğidir. Kısa bir ara, karardan daha önemlidir; duygu yüksekken imza sağlıklı değildir.",
    script: "İki dakika ara verelim; sonra kaldığımız yerden bakarız.",
    time: "2 dk",
    trap: "Duygu yüksekken imza zorlamak.",
    source: "PON · Ury"
  },
  "kapanis-kararsiz": {
    tactic: "process",
    note: "Kararsızlık çoğu zaman eksik bir onaydan gelir. Karar haritasını tamamlayın; karşı taraf tek başına karar veremiyor olabilir.",
    script: "Sizin dışınızda kimin “evet”i gerekiyor?",
    time: "Soru + 7 sn",
    trap: "Kararsızlığı ikna eksikliği sanmak.",
    source: "Sentez"
  },
  "kapanis-baski": {
    tactic: "boundary",
    note: "Ultimatom karşısında panik satışı, en pahalı tavizdir. Sınır koyun ve alternatifinizi koruyun; kaldıraç sabit değildir.",
    script: "Bugün bu koşullarla ilerleyemem; yarın aynı masada olurum.",
    time: "Cümle + bekleme",
    trap: "Ultimatom altında kapsam veya fiyat vermek.",
    source: "Harvard PON"
  },
  "kapanis-onayliyor": {
    tactic: "assume",
    note: "Sessiz onay varsa tören değil takvim konuşun. Tarih ve sorumlu isim, “evet” kelimesinden daha güçlü bir kilittir.",
    script: "Kurulumu ayın 8’inde yapalım; sizin tarafta kim olacak?",
    time: "2–3 sn",
    trap: "Onayı kutlayıp takvimi belirsiz bırakmak.",
    source: "Kapanış tekniği"
  }
};

const tacticById = Object.fromEntries(tactics.map((t) => [t.id, t]));
const scenarioById = Object.fromEntries(scenarios.map((s) => [s.id, s]));
const signalById = Object.fromEntries(signals.map((s) => [s.id, s]));

const state = { selected: "fiyat-direniyor", scenario: "fiyat" };

/* ------------------------------------------------------------------
   Matris
   ------------------------------------------------------------------ */

const table = document.getElementById("matrix-table");
const thead = table.querySelector("thead tr");
const tbody = table.querySelector("tbody");

signals.forEach((s) => {
  const th = document.createElement("th");
  th.scope = "col";
  th.innerHTML = `<span class="col-head"><span class="col-num">${s.num}</span><span class="col-name">${s.label}</span><span class="col-hint">${s.hint}</span></span>`;
  thead.appendChild(th);
});

scenarios.forEach((sc, r) => {
  const tr = document.createElement("tr");
  const rowHead = document.createElement("th");
  rowHead.scope = "row";
  rowHead.innerHTML = `<span class="row-head"><span class="row-num">0${r + 1}</span><span class="row-name">${sc.label}</span><span class="row-hint">${sc.hint}</span></span>`;
  tr.appendChild(rowHead);

  signals.forEach((sig, c) => {
    const key = `${sc.id}-${sig.id}`;
    const cell = cells[key];
    const td = document.createElement("td");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "cell";
    btn.dataset.key = key;
    btn.dataset.r = r;
    btn.dataset.c = c;
    btn.setAttribute("aria-pressed", String(key === state.selected));
    btn.setAttribute("aria-label", `${sc.label}, ${sig.label}: ${tacticById[cell.tactic].name}`);
    btn.innerHTML = `<span class="cell-name">${tacticById[cell.tactic].name}</span>
      <span class="cell-foot"><span class="cell-time">${cell.time}</span><span class="cell-dot" aria-hidden="true"></span></span>`;
    btn.addEventListener("click", () => select(key, { reveal: true }));
    td.appendChild(btn);
    tr.appendChild(td);
  });
  tbody.appendChild(tr);
});

/* klavye ile matris gezinmesi */
table.addEventListener("keydown", (e) => {
  const btn = e.target.closest(".cell");
  if (!btn) return;
  const moves = { ArrowRight: [0, 1], ArrowLeft: [0, -1], ArrowDown: [1, 0], ArrowUp: [-1, 0] };
  const move = moves[e.key];
  if (!move) return;
  e.preventDefault();
  const r = Math.min(scenarios.length - 1, Math.max(0, Number(btn.dataset.r) + move[0]));
  const c = Math.min(signals.length - 1, Math.max(0, Number(btn.dataset.c) + move[1]));
  const next = tbody.querySelector(`.cell[data-r="${r}"][data-c="${c}"]`);
  if (next) next.focus();
});

/* ------------------------------------------------------------------
   Detay paneli
   ------------------------------------------------------------------ */

const detailEls = {
  overline: document.getElementById("detail-overline"),
  title: document.getElementById("detail-title"),
  note: document.getElementById("detail-note"),
  script: document.getElementById("detail-script"),
  time: document.getElementById("detail-time"),
  source: document.getElementById("detail-source"),
  trap: document.getElementById("detail-trap")
};

function select(key, opts = {}) {
  const cell = cells[key];
  if (!cell) return;
  state.selected = key;
  const [scId, sigId] = key.split("-");
  const sc = scenarioById[scId];
  const sig = signalById[sigId];
  const tactic = tacticById[cell.tactic];

  detailEls.overline.textContent = `${sc.label} × ${sig.label}`;
  detailEls.title.textContent = tactic.name;
  detailEls.note.textContent = cell.note;
  detailEls.script.textContent = `“${cell.script}”`;
  detailEls.time.textContent = cell.time;
  detailEls.source.textContent = cell.source;
  detailEls.trap.textContent = cell.trap;

  table.querySelectorAll(".cell").forEach((b) => {
    b.setAttribute("aria-pressed", String(b.dataset.key === key));
  });

  if (window.innerWidth <= 1020) renderMobile();
  else if (opts.reveal) revealDetail();
}

let revealTimer = null;
function revealDetail() {
  const d = document.getElementById("detail");
  if (!d || !window.matchMedia("(max-width: 1480px)").matches) return;
  const box = d.getBoundingClientRect();
  if (box.top > window.innerHeight - 120 || box.top < 0) {
    clearTimeout(revealTimer);
    revealTimer = setTimeout(() => d.scrollIntoView({ behavior: "smooth", block: "start" }), 220);
  }
}

/* ------------------------------------------------------------------
   Mobil matris
   ------------------------------------------------------------------ */

const mobileWrap = document.getElementById("matrix-mobile");

function renderMobile() {
  mobileWrap.innerHTML = "";
  const chips = document.createElement("div");
  chips.className = "mob-scenarios";
  chips.setAttribute("role", "group");
  chips.setAttribute("aria-label", "Müzakere anı seçin");

  scenarios.forEach((sc) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "mob-scenario";
    b.textContent = sc.short;
    b.setAttribute("aria-pressed", String(sc.id === state.scenario));
    b.addEventListener("click", () => {
      state.scenario = sc.id;
      renderMobile();
    });
    chips.appendChild(b);
  });

  const sc = scenarioById[state.scenario];
  const context = document.createElement("p");
  context.className = "mob-context";
  context.innerHTML = `<span>Seçili an</span>${sc.label} — ${sc.hint}`;

  const list = document.createElement("div");
  list.className = "mob-list";

  signals.forEach((sig) => {
    const key = `${sc.id}-${sig.id}`;
    const cell = cells[key];
    const tactic = tacticById[cell.tactic];
    const b = document.createElement("button");
    b.type = "button";
    b.className = "mob-item";
    b.innerHTML = `<span><span class="sig">${sig.label} · ${sig.hint}</span><span class="tac">${tactic.name}</span><span class="dur">${cell.time}</span></span><span class="chev" aria-hidden="true">›</span>`;
    b.addEventListener("click", () => openSheet(key));
    list.appendChild(b);
  });

  mobileWrap.append(chips, context, list);
}

/* ------------------------------------------------------------------
   Mobil detay sayfası
   ------------------------------------------------------------------ */

const sheet = document.getElementById("sheet");
const sheetEls = {
  overline: document.getElementById("sheet-overline"),
  title: document.getElementById("sheet-title"),
  note: document.getElementById("sheet-note"),
  script: document.getElementById("sheet-script"),
  time: document.getElementById("sheet-time"),
  source: document.getElementById("sheet-source"),
  trap: document.getElementById("sheet-trap")
};
let lastFocus = null;

function openSheet(key) {
  const cell = cells[key];
  const [scId, sigId] = key.split("-");
  const sc = scenarioById[scId];
  const sig = signalById[sigId];
  const tactic = tacticById[cell.tactic];

  lastFocus = document.activeElement;
  sheetEls.overline.textContent = `${sc.label} × ${sig.label}`;
  sheetEls.title.textContent = tactic.name;
  sheetEls.note.textContent = cell.note;
  sheetEls.script.textContent = `“${cell.script}”`;
  sheetEls.time.textContent = cell.time;
  sheetEls.source.textContent = cell.source;
  sheetEls.trap.textContent = cell.trap;

  sheet.hidden = false;
  document.body.style.overflow = "hidden";
  sheet.querySelector(".sheet-close").focus();
}

function closeSheet() {
  sheet.hidden = true;
  document.body.style.overflow = "";
  if (lastFocus) lastFocus.focus();
}

sheet.addEventListener("click", (e) => {
  if (e.target.closest("[data-close]")) closeSheet();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !sheet.hidden) closeSheet();
});

/* ------------------------------------------------------------------
   Zamanlayıcı
   ------------------------------------------------------------------ */

const timerEls = {
  value: document.getElementById("timer-value"),
  ring: document.getElementById("ring-progress"),
  status: document.getElementById("timer-status"),
  toggle: document.getElementById("timer-toggle"),
  reset: document.getElementById("timer-reset"),
  phaseLabel: document.getElementById("phase-label"),
  phaseText: document.getElementById("phase-text"),
  live: document.getElementById("timer-live"),
  bar: Array.from(document.querySelectorAll(".phase-bar li"))
};

const phases = [
  { label: "Durun.", text: "İlk cümleyi karşı tarafa bırakın. Rakamı savunmak için henüz erken." },
  { label: "Sessizliği okuyun.", text: "Beden, göz ve nefes: işliyor mu, direniyor mu, duygusal mı? Henüz konuşmayın." },
  { label: "Tek cümleyle kapı açın.", text: "Etiketleyin ya da açık uçlu soru sorun; ardından yeniden susun." },
  { label: "Yönlendirin.", text: "Sessizlik bilgi üretmiyorsa süreç sorusuna geçin veya kısa bir ara isteyin." }
];

const MAX = 20;
const CIRC = 2 * Math.PI * 108;
timerEls.ring.style.strokeDasharray = CIRC.toFixed(2);
let elapsed = 0;
let running = false;
let startStamp = 0;
let raf = null;
let lastPhase = -1;

function phaseIndex(t) {
  if (t < 3) return 0;
  if (t < 7) return 1;
  if (t < 15) return 2;
  return 3;
}

function paint() {
  const whole = Math.floor(elapsed);
  const tenths = Math.floor((elapsed - whole) * 10);
  const mins = Math.floor(whole / 60);
  const secs = whole % 60;
  timerEls.value.innerHTML = `${mins}:${String(secs).padStart(2, "0")}<span>.${tenths}</span>`;

  const ratio = Math.min(elapsed / MAX, 1);
  timerEls.ring.style.strokeDashoffset = String(CIRC * (1 - ratio));

  const pi = phaseIndex(elapsed);
  if (pi !== lastPhase) {
    lastPhase = pi;
    timerEls.phaseLabel.textContent = phases[pi].label;
    timerEls.phaseText.textContent = phases[pi].text;
    timerEls.bar.forEach((li, i) => {
      li.classList.toggle("is-on", i === pi);
      li.classList.toggle("is-past", i < pi);
    });
    if (running) timerEls.live.textContent = `${phases[pi].label} ${phases[pi].text}`;
  }
}

function tick(now) {
  if (!running) return;
  elapsed = (now - startStamp) / 1000;
  if (elapsed >= MAX) {
    elapsed = MAX;
    stop(true);
    return;
  }
  paint();
  raf = requestAnimationFrame(tick);
}

function start() {
  running = true;
  startStamp = performance.now() - elapsed * 1000;
  timerEls.toggle.textContent = "Duraklat";
  timerEls.status.textContent = "Sessizlik sürüyor";
  raf = requestAnimationFrame(tick);
}

function stop(finished) {
  running = false;
  if (raf) cancelAnimationFrame(raf);
  raf = null;
  timerEls.toggle.textContent = finished ? "Tekrar başlat" : "Devam et";
  timerEls.status.textContent = finished ? "Tamamlandı · 20 sn" : "Duraklatıldı";
  if (finished) {
    timerEls.live.textContent = "Yirmi saniye tamamlandı. Şimdi karşı tarafın cevabını dinleyin.";
  }
}

timerEls.toggle.addEventListener("click", () => {
  if (running) {
    stop(false);
  } else {
    if (elapsed >= MAX) {
      elapsed = 0;
      lastPhase = -1;
      paint();
    }
    start();
  }
});

timerEls.reset.addEventListener("click", () => {
  running = false;
  if (raf) cancelAnimationFrame(raf);
  raf = null;
  elapsed = 0;
  lastPhase = -1;
  timerEls.toggle.textContent = "Başlat";
  timerEls.status.textContent = "Hazır";
  timerEls.phaseLabel.textContent = "Hazır olduğunuzda başlatın";
  timerEls.phaseText.textContent = "Sessizlik bir performans değil, karşı tarafa ayrılan alandır.";
  timerEls.bar.forEach((li) => li.classList.remove("is-on", "is-past"));
  paint();
});

/* ------------------------------------------------------------------
   Taktik kütüphanesi
   ------------------------------------------------------------------ */

const cats = ["Tümü", ...new Set(tactics.map((t) => t.cat))];
const filterWrap = document.getElementById("filters");
const grid = document.getElementById("tactic-grid");
let activeCat = "Tümü";

cats.forEach((cat) => {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "filter";
  b.textContent = cat;
  b.setAttribute("aria-pressed", String(cat === activeCat));
  b.addEventListener("click", () => {
    activeCat = cat;
    filterWrap.querySelectorAll(".filter").forEach((f) => {
      f.setAttribute("aria-pressed", String(f.textContent === cat));
    });
    renderTactics();
  });
  filterWrap.appendChild(b);
});

function renderTactics() {
  grid.innerHTML = "";
  let n = 0;
  tactics.forEach((t) => {
    if (activeCat !== "Tümü" && t.cat !== activeCat) return;
    n += 1;
    const article = document.createElement("article");
    article.className = "tactic";
    article.innerHTML = `<div class="tactic-top"><span class="tactic-num">${String(n).padStart(2, "0")}</span><span class="tactic-cat">${t.cat}</span></div>
      <h3>${t.name}</h3>
      <p>${t.desc}</p>
      <p class="best"><strong>Ne zaman</strong>${t.best}</p>`;
    grid.appendChild(article);
  });
}

/* ------------------------------------------------------------------
   Gezinme
   ------------------------------------------------------------------ */

const railLinks = Array.from(document.querySelectorAll(".rail-link"));
railLinks.forEach((link) => {
  link.addEventListener("click", () => {
    document.getElementById(link.dataset.target).scrollIntoView({ behavior: "smooth", block: "start" });
  });
});

const sections = ["matris", "zamanlayici", "taktikler", "kanit"].map((id) => document.getElementById(id));
const observer = new IntersectionObserver(
  (entries) => {
    entries.forEach((entry) => {
      if (entry.isIntersecting) {
        railLinks.forEach((l) => l.classList.toggle("is-active", l.dataset.target === entry.target.id));
      }
    });
  },
  { rootMargin: "-25% 0px -60% 0px", threshold: 0 }
);
sections.forEach((s) => observer.observe(s));

/* yatay taşma göstergesi */
const matrixWrap = document.getElementById("matrix-wrap");
const matrixHint = document.getElementById("matrix-hint");
function syncMatrixOverflow() {
  if (!matrixWrap || !matrixHint) return;
  const overflows = matrixWrap.scrollWidth - matrixWrap.clientWidth > 4;
  matrixWrap.classList.toggle("has-overflow", overflows);
  matrixHint.hidden = !overflows;
}
syncMatrixOverflow();
window.addEventListener("resize", syncMatrixOverflow);
if (typeof ResizeObserver !== "undefined") new ResizeObserver(syncMatrixOverflow).observe(matrixWrap);

/* başlangıç */
paint();
renderTactics();
renderMobile();
select(state.selected);
syncMatrixOverflow();
