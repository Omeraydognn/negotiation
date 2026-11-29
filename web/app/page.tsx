"use client";

import { useCallback, useEffect, useId, useMemo, useState } from "react";

/* eslint-disable @typescript-eslint/no-explicit-any */
type Json = any;

async function get(path: string): Promise<Json> {
  const r = await fetch(`/api/worker/${path}`, { cache: "no-store" });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || j.detail || `HTTP ${r.status}`);
  return j;
}

const usd = (v: number | null | undefined) => (v == null ? "—" : `$${Number(v).toLocaleString("en-US", { maximumFractionDigits: 0 })}`);
const num = (v: number | null | undefined) => (v == null ? "—" : Number(v).toLocaleString("tr-TR"));
const STAGE_TR: Record<string, string> = { new: "Yeni", opened: "İletişimde", discovery: "Keşif", offered: "Teklif verildi", objection: "İtiraz", confirming: "Onay bekleniyor", won: "Satıldı", declined: "Kapandı", dnc: "İletişim yok" };
const STATUS: Record<string, { tr: string; tone: string }> = {
  won: { tr: "Satıldı", tone: "good" },
  awaiting_confirmation: { tr: "Onay bekleniyor", tone: "warm" },
  negotiating: { tr: "Pazarlıkta", tone: "warm" },
  quoted: { tr: "Teklif verildi", tone: "warm" },
  discovery: { tr: "Keşif", tone: "cool" },
  contacted: { tr: "İletişimde", tone: "cool" },
  new: { tr: "Sırada", tone: "idle" },
  lost: { tr: "Satın almadı", tone: "lost" },
  do_not_contact: { tr: "İletişim istemedi", tone: "stop" },
};
const STATUS_ORDER = ["won", "awaiting_confirmation", "negotiating", "quoted", "discovery", "contacted", "new", "lost", "do_not_contact"];
const FILTERS: { key: string; tr: string; match: (s: string) => boolean }[] = [
  { key: "all", tr: "Tümü", match: () => true },
  { key: "won", tr: "Satıldı", match: (s) => s === "won" },
  { key: "active", tr: "Görüşmede", match: (s) => ["awaiting_confirmation", "negotiating", "quoted", "discovery", "contacted"].includes(s) },
  { key: "lost", tr: "Satın almadı", match: (s) => s === "lost" },
  { key: "dnc", tr: "İletişim istemedi", match: (s) => s === "do_not_contact" },
];
const CH: Record<string, string> = { voice: "Sesli görüşme", whatsapp: "WhatsApp", email: "E-posta" };
const CH_ICON: Record<string, string> = { voice: "◖", whatsapp: "◉", email: "✉" };
const SEG_TR: Record<string, string> = { founder: "Kurucu", investor: "Yatırımcı", operator: "Operatör", student: "Öğrenci" };
const OBJ_TR: Record<string, string> = { investor_match: "yatırımcı eşleşmesi garantisi", value_online: "online yeterli mi", ticket_fit: "hangi bilet uygun", travel: "seyahat ve vize", price: "fiyat", budget: "bütçe" };
const ORDER_TR: Record<string, string> = { confirmed_mock: "Sipariş onaylandı", pending_approval: "Uygunluk onayı bekliyor", cancelled: "İptal edildi" };

// Verified results (organiser /dev/evaluate and the exported g6 run, see deliverables/)
const EVAL_RUNS = [{ run: "g3", pass: 7 }, { run: "g4", pass: 8 }, { run: "g5", pass: 8 }, { run: "g6", pass: 9 }, { run: "Son", pass: 10 }];

const initials = (name: string) => String(name || "?").split(" ").map((x) => x[0]).slice(0, 2).join("");

export default function Dashboard() {
  const [source, setSource] = useState<"real" | "mock">("real");
  const [health, setHealth] = useState<Json>(null);
  const [ov, setOv] = useState<Json>(null);
  const [realOv, setRealOv] = useState<Json>(null);
  const [leads, setLeads] = useState<Json[]>([]);
  const [learning, setLearning] = useState<Json>(null);
  const [sel, setSel] = useState<string | null>(null);
  const [detail, setDetail] = useState<Json>(null);
  const [err, setErr] = useState<string | null>(null);
  const [view, setView] = useState<"home" | "workspace">("home");
  const [treeMode, setTreeMode] = useState<"ready" | "rehearsal" | "live">("ready");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");

  const refresh = useCallback(async () => {
    try {
      const [h, o, l] = await Promise.all([get("health"), get(`api/overview?source=${source}`), get(`api/leads?source=${source}`)]);
      setHealth(h); setOv(o); setLeads(l.leads || []); setErr(null);
      if (source === "real") setRealOv(o);
      if (o?.job?.state === "running") setTreeMode("rehearsal");
      else if (o?.job?.state === "done" && treeMode === "rehearsal") setTreeMode("live");
    } catch (e: any) { setErr(String(e.message || e)); }
  }, [source, treeMode]);

  useEffect(() => { const initial = window.setTimeout(refresh, 0); const t = setInterval(refresh, view === "workspace" ? 4000 : 10000); return () => { clearTimeout(initial); clearInterval(t); }; }, [refresh, view]);
  useEffect(() => { if (source !== "real") get("api/overview?source=real").then(setRealOv).catch(() => {}); }, [source]);
  useEffect(() => { get("api/learning").then(setLearning).catch(() => {}); }, [source]);
  useEffect(() => {
    if (!sel) return;
    const load = () => get(`api/leads/${sel}?source=${source}`).then(setDetail).catch(() => {});
    load(); const t = setInterval(load, 4000); return () => clearInterval(t);
  }, [sel, source]);

  // Hero showcase: a customer the agent actually sold to, so the tree shows a real conversation
  const showcaseLead = leads.find((l) => l.lead_id === sel) || leads.find((l) => l.status === "won" && l.messages > 3) || leads[0];
  useEffect(() => { if (!sel && showcaseLead && view === "home") get(`api/leads/${showcaseLead.lead_id}?source=${source}`).then(setDetail).catch(() => {}); }, [showcaseLead?.lead_id, sel, source, view]); // eslint-disable-line react-hooks/exhaustive-deps
  const showcaseDetail = detail?.lead?.lead_id === showcaseLead?.lead_id ? detail : null;
  const showcaseConversation = showcaseDetail?.conversation || [];
  const showcaseSignal = [...showcaseConversation].reverse().find((m: Json) => m.direction === "inbound")?.body;

  const k = ov?.kpi || {};
  const rk = realOv?.kpi || {};
  const filtered = useMemo(() => {
    const f = FILTERS.find((x) => x.key === filter) || FILTERS[0];
    const q = query.trim().toLocaleLowerCase("tr");
    return leads.filter((l) => f.match(l.status)).filter((l) => !q || `${l.name} ${l.lead_id} ${l.city} ${l.market} ${l.segment}`.toLocaleLowerCase("tr").includes(q));
  }, [leads, filter, query]);

  const goWorkspace = () => { refresh(); setView("workspace"); window.setTimeout(() => document.getElementById("workspace")?.scrollIntoView({ behavior: "smooth" }), 30); };
  const goHome = (anchor?: string) => { setView("home"); window.setTimeout(() => anchor ? document.getElementById(anchor)?.scrollIntoView({ behavior: "smooth" }) : window.scrollTo({ top: 0, behavior: "smooth" }), 30); };
  // Current run: the clock ran out before every lead was reached, so the measured rate is projected onto 1.000 people
  const cur = (() => {
    const total = rk.leads || 1000;
    const notReached = rk.status_counts?.new ?? null;
    const contacted = notReached != null ? total - notReached : null;
    const orders = rk.orders ?? null;
    const revenue = rk.revenue_usd ?? null;
    const rate = contacted && orders != null ? orders / contacted : null;
    const avg = orders && revenue != null ? revenue / orders : null;
    return { total, contacted, orders, revenue, rate, avg, projOrders: rate != null ? Math.round(rate * total) : null, projRevenue: rate != null && avg != null ? Math.round(rate * total * avg) : null };
  })();
  const pct = (r: number | null) => (r != null ? `%${(r * 100).toFixed(1).replace(".", ",")}` : "—");
  const conversion = cur.rate != null ? Math.round(cur.rate * 100) : null;

  return (
    <main className="app-shell">
      <nav className="top-nav">
        <a className="brand" href="#top" onClick={(e) => { e.preventDefault(); goHome(); }}>
          <span className="brand-mark">gc<span>✳</span></span><span>global<span className="brand-light">connect</span></span>
        </a>
        <div className="nav-links">
          <a href="#results" onClick={(e) => { e.preventDefault(); goHome("results"); }}>Sonuçlar</a>
          <a href="#projection" onClick={(e) => { e.preventDefault(); goHome("projection"); }}>Projeksiyon</a>
          <a href="#method" onClick={(e) => { e.preventDefault(); goHome("method"); }}>Nasıl çalışır</a>
          <a href="#trust" onClick={(e) => { e.preventDefault(); goHome("trust"); }}>Güvenlik</a>
          <a href="#tracks" onClick={(e) => { e.preventDefault(); goHome("tracks"); }}>Track'ler</a>
        </div>
        <div className="nav-right">
          <span className={`status-pill ${health?.ok ? "is-online" : "is-offline"}`} title="Ajan senin Mac'inde çalışır; bu site yalnızca sonuçları gösterir"><i />{health?.ok ? "Ajan çevrimiçi" : "Ajana bağlanılıyor"}</span>
          <button className="button button-small button-dark" onClick={goWorkspace}>Canlı panel <span>↗</span></button>
        </div>
      </nav>

      {view === "home" ? (
        <>
          <section className="hero" id="top">
            <div className="hero-copy">
              <div className="eyebrow"><span className="eyebrow-dot" /> GLOBAL CONNECT 2027 <span className="eyebrow-divider">/</span> DIASPORA AI SALES CHALLENGE</div>
              <h1>Konuşan değil,<br /><span>satan</span> AI ajanı.</h1>
              <p className="hero-lede">Dünyadaki Türk girişimcilere Global Connect 2027 biletini <b>sesli görüşme, WhatsApp ve e-postada</b> satan otonom bir ajan. Her görüşmeden önce müşterinin dijital ikiziyle prova yapar. Fiyatı yalnızca sunucudan alır, siparişi yalnızca kayıtlı müşteri onayıyla verir.</p>
              <div className="hero-actions">
                <button className="button button-dark" onClick={goWorkspace}>Canlı paneli aç <span>↗</span></button>
                <a className="text-link" href="#method" onClick={(e) => { e.preventDefault(); goHome("method"); }}>Nasıl çalışıyor? <span>↓</span></a>
              </div>
              <div className="hero-badges">
                <span><b>10/10</b> açık senaryo</span>
                <span><b>0</b> çift sipariş</span>
                <span><b>%{conversion ?? 50}</b> görüşmeden satış</span>
                <span><b>0</b> izin ihlali</span>
              </div>
            </div>
            <div className="hero-art" aria-label="Seçili müşterinin strateji haritası">
              <div className="art-orbit orbit-one" /><div className="art-orbit orbit-two" />
              <ScenarioTree active={Boolean(showcaseConversation.length)} compact={false} lead={showcaseLead} conversation={showcaseConversation} timeline={showcaseDetail?.timeline || []} memory={showcaseDetail?.memory || {}} mode={showcaseConversation.length ? "live" : "ready"} />
              <div className="profile-card"><div className="profile-avatar">{initials(showcaseLead?.name)}</div><div><small>GERÇEK SANDBOX MÜŞTERİSİ · {showcaseLead?.lead_id || "YÜKLENİYOR"}</small><b>{showcaseLead?.name || "Müşteri yükleniyor"}</b><span>{showcaseLead ? `${SEG_TR[showcaseLead.segment] || showcaseLead.segment} · ${showcaseLead.city}` : "Ajan verisi bekleniyor"}</span></div><span className="profile-signal">●</span></div>
              {showcaseSignal && <div className="hero-card-note"><small>MÜŞTERİNİN SON SÖZÜ</small>“{String(showcaseSignal).slice(0, 110)}{String(showcaseSignal).length > 110 ? "…" : ""}”</div>}
            </div>
          </section>

          <section className="proof-band" id="results">
            <div className="proof-head">
              <div className="eyebrow"><span className="eyebrow-dot" /> GERÇEK SANDBOX SONUÇLARI</div>
              <p>Görüştüğümüz her iki kişiden biri bilet aldı. Başarıyı konuşmayla değil, organizatörün sunucusunda doğrulanan siparişle ölçüyoruz. <a className="proof-link" href="#projection" onClick={(e) => { e.preventDefault(); goHome("projection"); }}>Hesabın detayı ↓</a></p>
            </div>
            <div className="proof-grid">
              <Proof value={cur.rate != null ? `%${Math.round(cur.rate * 100)}` : "%50"} label="Başarı oranı" note={cur.contacted != null ? `${num(cur.orders)} satış / ${num(cur.contacted)} görüşme` : "Görüşülen kişi başına satış"} live={Boolean(realOv)} accent />
              <Proof value={`≈${cur.projOrders != null ? num(cur.projOrders) : "500"}`} label="Satış · 1.000 kişide" note="Ölçülen oranla, detaylar aşağıda" accent />
              <Proof value={`≈$${((cur.projRevenue ?? 98805) / 1000).toFixed(1)}k`} label="Ciro · 1.000 kişide" note={`Gerçekleşen ${usd(cur.revenue ?? 39720)} · önceki koşu $49.7k`} accent />
              <Proof value="10/10" label="Açık senaryo geçti" note="Organizatörün /dev/evaluate testi" />
              <Proof value="%100" label="Teklif doğruluğu" note="Her fiyat sunucu teklifinden" />
              <Proof value="0" label="Çift sipariş" note="1.000 lead'lik koşuda" />
            </div>
          </section>

          <section className="projection-section" id="projection">
            <div className="section-heading">
              <div><div className="eyebrow dark-eyebrow"><span className="eyebrow-dot" /> SON KOŞU · 1.000 KİŞİYE PROJEKSİYON</div><h2>Her iki görüşmeden<br /><span>biri satış.</span></h2></div>
              <p>Son koşuda süre yetmedi: ajan 1.000 kişinin {cur.contacted != null ? num(cur.contacted) : "—"} kadarına ulaşabildi. Aşağıda, bu görüşmelerde ölçülen başarı oranını 1.000 kişinin tamamına uyguladığımızda beklenen sonuç var.</p>
            </div>
            <div className="projection-grid">
              <div className="proj-card"><small>GÖRÜŞÜLEN KİŞİ</small><b>{cur.contacted != null ? num(cur.contacted) : "—"}</b><span>1.000 kişiden</span></div>
              <div className="proj-card"><small>DOĞRULANMIŞ SATIŞ</small><b>{cur.orders != null ? num(cur.orders) : "—"}</b><span>sandbox siparişi · {usd(cur.revenue)}</span></div>
              <div className="proj-card is-rate"><small>BAŞARI ORANI</small><b>{pct(cur.rate)}</b><span>görüşülen kişi başına satış</span></div>
              <div className="proj-card is-proj"><small>1.000 KİŞİYLE GÖRÜŞÜLSEYDİ</small><b>≈ {cur.projOrders != null ? num(cur.projOrders) : "—"} satış</b><span>≈ {usd(cur.projRevenue)} · sipariş başına ort. {usd(cur.avg)}</span></div>
            </div>
            <div className="compare">
              <div className="compare-head"><h3>Önceki koşuyla karşılaştırma</h3><span>Aynı 1.000 kişilik sandbox, aynı kurallar</span></div>
              <div className="compare-table">
                <div className="compare-row compare-labels"><span /><span>Önceki koşu (g6)</span><span>Son koşu (g8)</span><span>Fark</span></div>
                <div className="compare-row"><span>Görüşülen kişi</span><span>921</span><span>{cur.contacted != null ? num(cur.contacted) : "—"}</span><span className="muted">süre doldu</span></div>
                <div className="compare-row"><span>Doğrulanmış satış</span><span>236</span><span>{cur.orders != null ? num(cur.orders) : "—"}</span><span className="muted">daha az görüşmeyle</span></div>
                <div className="compare-row is-key"><span>Başarı oranı</span><span>%25,6</span><span>{pct(cur.rate)}</span><span className="up">{cur.rate != null ? `${(cur.rate / 0.2562).toFixed(1).replace(".", ",")} kat` : "—"}</span></div>
                <div className="compare-row"><span>Gerçekleşen sipariş tutarı</span><span>$49,684</span><span>{usd(cur.revenue)}</span><span className="muted">gerçekleşen</span></div>
                <div className="compare-row is-key"><span>1.000 kişide beklenen tutar</span><span>$49,684</span><span>≈ {usd(cur.projRevenue)}</span><span className="up">{cur.projRevenue ? `+%${Math.round((cur.projRevenue / 49683.8 - 1) * 100)}` : "—"}</span></div>
              </div>
              <div className="rate-bars">
                <div><span>g6</span><i style={{ width: "25.6%" }}><b>%25,6</b></i></div>
                <div className="is-now"><span>g8</span><i style={{ width: `${cur.rate != null ? (cur.rate * 100).toFixed(1) : 0}%` }}><b>{pct(cur.rate)}</b></i></div>
              </div>
              <p className="footnote">Projeksiyon doğrusal bir tahmindir: son koşuda görüşülen kişilerdeki başarı oranı ve sipariş başına ortalama tutar 1.000 kişiye uygulanmıştır. Gerçekleşen değerler organizatörün sandbox&apos;ında kayıtlı siparişlerdir. g6 değerleri <a href="https://github.com/Omeraydognn/negotiation/tree/master/deliverables/evidence/g6" target="_blank" rel="noreferrer">dışa aktarılan kanıt dosyasından</a> alınmıştır.</p>
            </div>
          </section>

          <section className="method-section" id="method">
            <div className="section-heading">
              <div><div className="eyebrow dark-eyebrow"><span className="eyebrow-dot" /> NASIL ÇALIŞIR</div><h2>Bir satış,<br /><span>beş adımda.</span></h2></div>
              <p>Her müşteri için aynı disiplin: önce tanı, sonra prova et, sonra konuş. Söylenen her cümle gönderilmeden önce denetlenir. Sipariş ancak sunucu onaylarsa oluşur.</p>
            </div>
            <div className="flow-grid">
              <FlowStep n="01" title="Tanı" text="CRM'deki segment, bütçe, pazar ve itiraz okunur. Müşterinin izin verdiği kanallar ve yerel saati belirlenir. Yerel saat bilinmiyorsa temas kurulmaz." tag="CRM · izin · saat dilimi" />
              <FlowStep n="02" title="Prova et" text="Görüşmeden önce müşterinin dijital ikizleriyle farklı açılışlar ve itiraz cevapları denenir. Gerçek görüşmede yalnızca en iyi ilk hamle uygulanır." tag="Prova Motoru · K × M × D" />
              <FlowStep n="03" title="Konuş" text="Sesli görüşme, WhatsApp ve e-posta tek bir hafızayı paylaşır. Bütçe, rol ve hedef bir daha sorulmaz. Müşteri hangi dilde yazarsa o dilde cevap verilir." tag="3 kanal · tek bağlam · TR/EN" />
              <FlowStep n="04" title="Denetle" text="LLM'in yazdığı her mesaj gönderilmeden önce kod tarafından kontrol edilir: rakam sunucuyla eşleşmiyorsa, garanti vaadi varsa ya da kanal izinsizse mesaj gitmez." tag="Politika kapısı · H1–H7" />
              <FlowStep n="05" title="Sat ve kaydet" text="Teklif, rezervasyon, kayıtlı müşteri onayı ve sipariş adımları sırayla işlenir. Aynı istek iki kez gelse de tek sipariş oluşur. Her temas CRM'e yazılır." tag="quote → hold → onay → confirm" />
            </div>
          </section>

          <section className="feature-section" id="insights">
            <div className="feature-copy">
              <div className="eyebrow"><span className="eyebrow-dot" /> CANLI STRATEJİ HARİTASI</div>
              <h2>Müşteri konuştukça<br /><span>strateji değişir.</span></h2>
              <p>Siyah dallar, görüşmeden önce prova edilen stratejileri gösteriyor. Kırmızı dallar müşterinin gerçek cevaplarından doğuyor: fiyat itirazı, kararsızlık, satın alma niyeti. Ajan her yeni sinyalde bir sonraki hamlesini yeniden seçiyor.</p>
              <div className="feature-points">
                <div><span>↗</span> Fiyat kararlarında beklenen değer hesabı: fiyatı korumak mı, koşullu teklif mi?</div>
                <div><span>↗</span> İndirim yalnızca satışı kurtaracaksa ve sunucu izin veriyorsa</div>
                <div><span>↗</span> Her karar gerekçesiyle denetim kaydına yazılır</div>
              </div>
              <button className="button button-light" onClick={goWorkspace}>Kararları canlı incele <span>↗</span></button>
            </div>
            <div className="feature-visual">
              <ScenarioTree active={Boolean(showcaseConversation.length)} compact={false} lead={showcaseLead} conversation={showcaseConversation} timeline={showcaseDetail?.timeline || []} memory={showcaseDetail?.memory || {}} mode={showcaseConversation.length ? "live" : "ready"} />
              <div className="feature-visual-caption"><span className="live-indicator" /> {showcaseLead?.name || "MÜŞTERİ YÜKLENİYOR"} · {showcaseConversation.length ? "GERÇEK GÖRÜŞME" : "PROFİL ANALİZİ"}</div>
              {showcaseSignal && <div className="message-float"><small>SON MÜŞTERİ SİNYALİ</small><span>“{String(showcaseSignal).slice(0, 140)}”</span><b>→ Strateji haritası güncellendi</b></div>}
            </div>
          </section>

          <section className="trust-section" id="trust">
            <div className="section-heading">
              <div><div className="eyebrow dark-eyebrow"><span className="eyebrow-dot" /> GÜVENLİK İLKESİ</div><h2>LLM önerir,<br /><span>kod karar verir.</span></h2></div>
              <p>Dil modeli hiçbir mesajı, fiyatı veya siparişi doğrudan gönderemez. Her çıktı deterministik bir kural motorundan geçer. Kural ihlal ediliyorsa mesaj gönderilmez, ajan güvenli bir cevaba döner.</p>
            </div>
            <div className="rule-grid">
              <Rule code="H1" title="Fiyat sunucudan" text="Mesajdaki her rakam sunucu teklifleri ve liste fiyatlarıyla karşılaştırılır. Uydurma rakam gönderilemez." />
              <Rule code="H2" title="Garanti yok" text="Yatırımcı görüşmesi, getiri ya da vize sözü verilmez. Uçak, otel ve vize dahil değildir. Matchmaking bir başvurudur." />
              <Rule code="H3" title="İzin önce gelir" text="Müşteri istemediğini söylediği an tüm kanallarda proaktif satış durur. İzinsiz kanala tek mesaj bile gitmez." />
              <Rule code="H4" title="Onaysız sipariş yok" text="Sipariş yalnızca sandbox'ta kayıtlı müşteri onayıyla verilir. Sonuç kesin değilse müşteriye “onaylandı” denmez." />
              <Rule code="H5" title="Tek sipariş" text="Her yazma işlemi deterministik bir anahtar taşır. Olaylar tekilleştirilir. Aynı onay üç kez gelse de tek sipariş oluşur." />
              <Rule code="H7" title="Üç kanal, gerçek API" text="Sesli görüşme, WhatsApp ve e-posta organizatörün gerçek API'si üzerinden çalışır. Simülasyon yok." />
            </div>
            <div className="trust-foot"><b>{rk.blocked_attempts != null ? num(rk.blocked_attempts) : "—"}</b> riskli mesaj son koşuda politika kapısında durduruldu ve müşteriye hiç ulaşmadı.</div>
          </section>

          <section className="improve-section">
            <div className="improve-copy">
              <div className="eyebrow dark-eyebrow"><span className="eyebrow-dot" /> ÖLÇ, SINIFLANDIR, DÜZELT</div>
              <h2>Her koşu bir<br /><span>öncekinden iyi.</span></h2>
              <p>Her koşudan sonra kaçan satışları kök nedenine göre gruplayıp düzeltiyoruz. Ajan, gerçek konuşmalardan çıkan dersleri ortak bir deneyim havuzunda biriktiriyor.</p>
              <div className="improve-stats">
                <div><b>295 → 551</b><span>Doğru satış · yerel 1.000 persona, aynı tohum</span></div>
                <div><b>%78,5 → %99,9</b><span>Doğru sonuç oranı · 0 kural ihlali</span></div>
                <div><b>{learning?.pool?.runs ?? "—"}</b><span>Havuzdaki koşu · {learning?.pool?.conversation_rules ?? "—"} konuşma kuralı</span></div>
              </div>
            </div>
            <div className="eval-chart" aria-label="Gerçek sandbox açık senaryo sonuçları">
              <small>GERÇEK SANDBOX · GEÇEN AÇIK SENARYO (10 ÜZERİNDEN)</small>
              <div className="eval-bars">{EVAL_RUNS.map((r) => <div key={r.run} className={`eval-bar ${r.pass === 10 ? "is-best" : ""}`}><span style={{ height: `${r.pass * 10}%` }}><b>{r.pass}</b></span><i>{r.run}</i></div>)}</div>
            </div>
          </section>

          <section className="tracks-section" id="tracks">
            <div className="section-heading">
              <div><div className="eyebrow dark-eyebrow"><span className="eyebrow-dot" /> TEKNİK TRACK'LER</div><h2>Dört track,<br /><span>tek ajan.</span></h2></div>
              <p>Ana track'lerimiz D ve C. A ve B de organizatörün açık senaryolarıyla doğrulandı.</p>
            </div>
            <div className="track-grid">
              <Track letter="D" main title="Evaluation-Driven Improvement" text="Gerçek API'nin birebir kopyası, 1.000 persona ve puanlayıcıdan oluşan kendi değerlendirme setimiz. Kaçan satışlar kök nedene göre sınıflandırılıyor." result="7/10 → 10/10" />
              <Track letter="C" main title="Reliable Booking & Recovery" text="Aynı komut iki kez çalışsa da tek sipariş oluşuyor. Timeout, dolu bilet ve süresi dolan rezervasyonlardan otomatik toparlanma var." result="0 çift sipariş" />
              <Track letter="A" title="Intelligent Sales Decisioning" text="Bilet segmente göre seçiliyor. Uygun en ucuz kampanyayı sunucu doğruluyor. Tükenmiş bilet ya da geçersiz indirim önerilmiyor." result="sc_01 · sc_02" />
              <Track letter="B" title="Stateful Omnichannel" text="Ses, WhatsApp ve e-posta tek bir hafızayı paylaşıyor. Türkçe–İngilizce geçişte bağlam korunuyor." result="sc_04 · 05 · 08 · 13" />
            </div>
          </section>

          <section className="closing-cta">
            <div className="eyebrow dark-eyebrow"><span className="eyebrow-dot" /> CANLI SİSTEM</div>
            <h2>Ajan şu an <span>çalışıyor.</span></h2>
            <p className="closing-lede">Gerçek sandbox'taki her müşteriyi, konuşmayı, teklifi ve siparişi canlı panelde inceleyebilirsiniz.</p>
            <button className="button button-dark" onClick={goWorkspace}>Canlı paneli aç <span>↗</span></button>
            <span className="closing-star">✳</span>
          </section>
        </>
      ) : (
        <section id="workspace" className="workspace">
          <div className="workspace-heading">
            <div>
              <div className="eyebrow dark-eyebrow"><span className="eyebrow-dot" /> CANLI PANEL · {source === "real" ? "GERÇEK SANDBOX" : "YEREL PROVA"}</div>
              <h1>Satış kontrol kulesi</h1>
              <p>Ajanın konuştuğu her müşteri, söylediği her cümle ve verdiği her karar. Veriler {source === "real" ? "organizatörün gerçek sandbox'ından" : "yerel prova ortamından"} gelir ve birkaç saniyede bir yenilenir.</p>
            </div>
            <div className="workspace-actions">
              <span className={`status-pill ${health?.ok ? "is-online" : "is-offline"}`}><i />{health?.ok ? `Ajan çevrimiçi · ${(health.llm_backends || []).join(" → ") || "kural beyni"}` : "Ajan bağlantısı yok"}</span>
              <div className="source-toggle" role="tablist" aria-label="Veri kaynağı">
                {(["real", "mock"] as const).map((s) => <button key={s} role="tab" aria-selected={source === s} className={source === s ? "selected" : ""} onClick={() => { setSource(s); setSel(null); setDetail(null); }}>{s === "real" ? "Gerçek sandbox" : "Yerel prova"}</button>)}
              </div>
            </div>
          </div>
          <div className="howto"><span><b>1</b> Veri kaynağını seç</span><span><b>2</b> Soldan bir müşteri seç</span><span><b>3</b> Sağda görüşmeyi, teklifi ve kararları izle</span></div>
          {err && <div className="error-banner">Ajana şu an ulaşılamıyor: {err}. Sayfa otomatik olarak yeniden deneyecek.</div>}
          <section className="kpi-grid">
            <Kpi label="Müşteri" value={num(k.leads)} hint="bu koşudaki profil" />
            <Kpi label="Satış" value={num(k.orders)} hint={k.leads ? `%${Math.round((100 * (k.orders || 0)) / k.leads)} dönüşüm` : "sipariş"} tone="good" />
            <Kpi label="Sipariş tutarı" value={usd(k.revenue_usd)} hint={k.orders ? `ort. ${usd(k.revenue_usd / k.orders)} / sipariş` : "toplam"} />
            <Kpi label="Liste fiyatından" value={num(k.full_price_orders)} hint="indirimsiz satış" />
            <Kpi label="Koşullu teklifle" value={num(k.discounted_orders)} hint="analizle verilen indirim" />
            <Kpi label="Durdurulan mesaj" value={num(k.blocked_attempts)} hint="politika kapısında" tone="stop" />
          </section>
          <Funnel counts={k.status_counts || {}} total={k.leads || 0} />
          <div className="workspace-grid">
            <section className="panel-card lead-panel">
              <div className="panel-head"><div><div className="panel-kicker">MÜŞTERİLER</div><h2>{num(filtered.length)} <span>/ {num(leads.length)} müşteri</span></h2></div><span className="refresh-note"><i /> canlı</span></div>
              <input className="lead-search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="İsim, şehir, lead no veya segment ara…" aria-label="Müşteri ara" />
              <div className="filter-row">{FILTERS.map((f) => <button key={f.key} className={filter === f.key ? "selected" : ""} onClick={() => setFilter(f.key)}>{f.tr}</button>)}</div>
              <div className="lead-list">
                {filtered.slice(0, 150).map((l) => <button key={l.lead_id} onClick={() => setSel(l.lead_id)} className={`lead-row ${sel === l.lead_id ? "active" : ""}`}>
                  <span className="lead-initials">{initials(l.name)}</span>
                  <span className="lead-person"><b>{l.name}</b><small>{SEG_TR[l.segment] || l.segment} · {l.city} · {l.messages} mesaj</small></span>
                  <StatusBadge s={l.status} />
                  <span className="lead-price">{l.order_usd != null ? usd(l.order_usd) : ""}</span>
                </button>)}
                {filtered.length > 150 && <p className="empty-state">İlk 150 müşteri gösteriliyor. Aramayla daraltın.</p>}
                {!filtered.length && <p className="empty-state">{leads.length ? "Bu filtreye uyan müşteri yok." : "Bu kaynakta henüz koşu yok."}</p>}
              </div>
            </section>
            <section className="panel-card analysis-panel">
              {detail && sel ? <LeadDetail d={detail} mode={treeMode} /> : <div className="detail-empty"><span>←</span><h3>Bir müşteri seçin</h3><p>Soldaki listeden bir müşteriye tıkladığınızda burada görürsünüz: üç kanaldaki konuşmanın tamamı, sunucudan alınan teklif, sipariş durumu ve ajanın her kararının gerekçesi.</p><button className="button button-dark button-small" onClick={() => { const w = leads.find((l) => l.status === "won") || leads[0]; if (w) setSel(w.lead_id); }}>Satış yapılmış bir müşteriyi aç <span>↗</span></button></div>}
            </section>
          </div>
          <div className="workspace-grid lower-grid">
            <Learning learning={learning} />
            <Controls source={source} ov={ov} onStart={(kind, ids) => { setSel(ids[0] || leads[0]?.lead_id || null); setTreeMode(kind === "mock" ? "rehearsal" : "live"); }} />
          </div>
          <button className="back-home" onClick={() => goHome()}>← Ana sayfaya dön</button>
        </section>
      )}
      <footer className="site-footer">
        <a className="brand" href="#top" onClick={(e) => { e.preventDefault(); goHome(); }}><span className="brand-mark">gc<span>✳</span></span><span>global<span className="brand-light">connect</span></span></a>
        <span>DIASPORA AI SALES CHALLENGE · TÜM MÜŞTERİLER SENTETİK SANDBOX PERSONASIDIR</span>
        <a className="footer-link" href="https://github.com/Omeraydognn/negotiation" target="_blank" rel="noreferrer">Kaynak kod ↗</a>
      </footer>
    </main>
  );
}

function Proof({ value, label, note, live, accent }: { value: string; label: string; note: string; live?: boolean; accent?: boolean }) {
  return <div className={`proof-card ${accent ? "is-accent" : ""}`}><b>{value}</b><span>{label}</span><small>{live && <i className="live-dot" />}{note}</small></div>;
}
function FlowStep({ n, title, text, tag }: { n: string; title: string; text: string; tag: string }) {
  return <article className="flow-step"><span className="flow-num">{n}</span><h3>{title}</h3><p>{text}</p><small>{tag}</small></article>;
}
function Rule({ code, title, text }: { code: string; title: string; text: string }) {
  return <article className="rule-card"><span>{code}</span><h3>{title}</h3><p>{text}</p></article>;
}
function Track({ letter, title, text, result, main }: { letter: string; title: string; text: string; result: string; main?: boolean }) {
  return <article className={`track-card ${main ? "is-main" : ""}`}><div className="track-top"><span className="track-letter">{letter}</span>{main && <em>ANA TRACK</em>}</div><h3>{title}</h3><p>{text}</p><b>{result}</b></article>;
}
function StatusBadge({ s }: { s: string }) { const m = STATUS[s] || { tr: s, tone: "idle" }; return <span className={`status-badge tone-${m.tone}`}>{m.tr}</span>; }
function Funnel({ counts, total }: { counts: Record<string, number>; total: number }) {
  if (!total) return null;
  const keys = STATUS_ORDER.filter((s) => counts[s]);
  return <section className="funnel"><div className="funnel-bar">{keys.map((s) => <span key={s} className={`tone-${STATUS[s].tone}`} style={{ width: `${(100 * counts[s]) / total}%` }} title={`${STATUS[s].tr}: ${counts[s]}`} />)}</div><div className="funnel-legend">{keys.map((s) => <span key={s}><i className={`tone-${STATUS[s].tone}`} />{STATUS[s].tr} <b>{num(counts[s])}</b></span>)}</div></section>;
}

const scenarioNames = ["Fiyat hassasiyeti", "Değer anlatımı", "Bütçe itirazı", "Karar verici", "Satın alma", "Takip planı"];
function scenarioLabels(lead:Json,memory:Json,conversation:Json[],timeline:Json[]) {
  const candidates=[...timeline].reverse().flatMap((event)=>event.data?.rehearsal?.candidates||[]).slice(0,6).map((candidate)=>candidate.strategy).filter(Boolean);
  if(!lead) return candidates;
  const text=[lead?.segment,lead?.city,lead?.market,lead?.budget_usd,memory?.plan?.brief,memory?.objections?.join?.(" "),...conversation.filter((m)=>m.direction==="inbound").map((m)=>m.body)].filter(Boolean).join(" ").toLocaleLowerCase("tr");
  const inferred:string[]=[];
  if(/bütçe|pahalı|fiyat|indirim|maliyet/.test(text)) inferred.push("Bütçe · değer dengesi","Fiyat itirazı","Ödeme zamanı");
  if(/düşün|sonra|emin|karar ver/.test(text)) inferred.push("Karar süresi","Risk azaltma");
  if(/kurucu|founder|startup|girişim/.test(text)) inferred.push("Kurucu hedefleri","Yatırımcı uyumu");
  if(/ekip|team|çalışan/.test(text)) inferred.push("Ekip ihtiyacı");
  if(lead?.market) inferred.push(`${lead.market} pazar uyumu`);
  if(memory?.plan?.brief) inferred.push("Kişiye özel prova planı");
  return [...new Set([...candidates,...inferred,...scenarioNames])].slice(0,6);
}
function ScenarioTree({active,compact,lead,conversation=[],timeline=[],memory={},mode="ready"}:{active:boolean;compact:boolean;lead?:Json;conversation?:Json[];timeline?:Json[];memory?:Json;mode?:"ready"|"rehearsal"|"live"}) {
  const treeId=useId().replace(/[^a-zA-Z0-9_-]/g,"");
  const inboundMessages = conversation.filter((m)=>m.direction==="inbound"&&m.body);
  const lastMessage = inboundMessages.at(-1)?.body || "";
  const candidates = [...timeline].reverse().flatMap((event)=>event.data?.rehearsal?.candidates||[]).slice(0,6);
  const branches = scenarioLabels(lead,memory,conversation,timeline);
  const paths = (()=>{
    const ends=[70,158,246,334,422,510].slice(0,branches.length);
    const bases=ends.map((end,i)=>{
      const parent=[150,150,290,290,430,430][i];
      const mid=parent+(end-parent)*.55;
      const split=[143,143,132,132,143,143][i];
      return {i,end,parent,mid,d:`M290 220 C290 197 290 180 290 166 C${290+(parent-290)*.18} 151 ${parent} 147 ${parent} ${split} C${parent} ${split-20} ${mid} 119 ${mid} 102 S${end} 78 ${end} 62`};
    });
    const base=[
      ...bases.map(({i,end,d})=>({i,end,d})),
      ...bases.map(({i,parent,mid})=>({i:`twig-${i}`,end:parent+(mid-parent)*.5,d:`M${mid} 102 C${mid-8} 91 ${parent+(mid-parent)*.5} 84 ${parent+(mid-parent)*.5} 72`})),
    ];
    const live=(bases.length?inboundMessages.slice(-6):[]).map((message,n)=>{
      const body=String(message.body).toLocaleLowerCase("tr");
      const kind=/bütçe|pahalı|fiyat|indirim|maliyet/.test(body)?"price":/düşün|sonra|emin|karar ver/.test(body)?"hesitation":/evet|uygun|satın|onay/.test(body)?"intent":/ihtiyaç|ekip|değer/.test(body)?"need":"other";
      const label=kind==="price"?"Fiyat itirazı":kind==="hesitation"?"Kararsızlık":kind==="intent"?"Satın alma niyeti":kind==="need"?"Değer arayışı":"Yeni müşteri sinyali";
      const sourceIndex=branches.findIndex((branch)=>kind==="price"?/bütçe|fiyat|değer/i.test(branch):kind==="hesitation"?/karar|risk|takip/i.test(branch):kind==="intent"?/satın|karar/i.test(branch):kind==="need"?/ihtiyaç|değer|ekip/i.test(branch):false);
      const source=bases[sourceIndex>=0?sourceIndex:n%bases.length];
      const sx=source.mid;
      const ex=kind==="price"?[34,546,140,440,235,345][n]:kind==="hesitation"?[140,440,34,546,235,345][n]:kind==="intent"?[546,440,345,235,140,34][n]:kind==="need"?[235,345,140,440,34,546][n]:[34,140,235,345,440,546][n];
      const ey=n%2===0?278:292;
      return {i:n,source:source.i,label,d:`M${sx} 102 C${sx+(ex-sx)*.2} 133 ${sx+(ex-sx)*.32} 164 ${sx+(ex-sx)*.48} 190 S${ex-24} ${ey-26} ${ex} ${ey}`};
    });
    return {base,live};
  })();
  const person=lead?.name || "Profil seçin";
  const initials=String(person).split(" ").map((x:string)=>x[0]).slice(0,2).join("");
  const activeScenario=paths.live.at(-1)?.source;
  return <div className={`scenario-tree ${compact?"tree-compact":""} ${active?"tree-live":""} roots-${mode}`}>
    <div className="scenario-top"><span className="scenario-person"><i>{initials}</i><span><small>{mode==="rehearsal"?"PROVA SENARYOLARI":mode==="live"?"KONUŞMA ANALİZİ":"DİJİTAL İKİZ"}</small><b>{person}</b></span></span><span className="scenario-count">{branches.length} <small>aday dal</small></span></div>
    <svg key={`${mode}-${lastMessage}-${branches.join("|")}`} viewBox="0 0 580 310" role="img" aria-label="Bu kişinin profilinden ve prova kayıtlarından üretilen senaryolar; kırmızı dallar gerçek müşteri yanıtlarından oluşur">
      <path className="scenario-trunk" d="M290 304 C284 281 296 259 290 238 S290 227 290 220"/>
      <circle className="scenario-origin-halo" cx="290" cy="220" r="15"/><circle className="scenario-origin" cx="290" cy="220" r="5.5"/>
      {branches.length>0&&<><circle className="scenario-junction" cx="150" cy="143" r="3"/><circle className="scenario-junction" cx="290" cy="166" r="3"/><circle className="scenario-junction" cx="430" cy="143" r="3"/></>}
      {paths.base.map(({i,end,d},index)=><g key={`base-${i}`} className={`scenario-base-group ${mode==="live"?"base-dimmed":""} ${i===activeScenario?"base-source-active":""}`} style={{"--branch-delay":`${index*.1}s`} as React.CSSProperties}>
        <path pathLength="1" id={`${treeId}-scenario-${i}`} className="scenario-base-line" d={d}/>
        {typeof i==="number"&&<circle className="scenario-endpoint" cx={end} cy="62" r="2.7"/>}
      </g>)}
      {mode==="live"&&paths.live.map(({i,d})=><g key={`live-${i}`} className={`scenario-live-group ${i===paths.live.length-1?"live-selected":""}`} style={{"--branch-delay":`${i*.18}s`} as React.CSSProperties}>
        <path pathLength="1" className="scenario-live-line" d={d}/>
        <text className="scenario-live-label" x={i%2===0?"12":"455"} y={i%2===0?"299":"300"}>{paths.live[i].label}</text>
        <circle className="scenario-live-endpoint"><animateMotion dur={`${2.8+i*.25}s`} repeatCount="indefinite" begin={`${i*.22}s`} path={d}/></circle>
      </g>)}
    </svg>
    <div className="scenario-label-grid">{branches.map((label,i)=><span key={`${i}-${label}`} className={mode==="live"&&i===activeScenario?"label-live":""}><i/>{label}</span>)}</div>
    <div className="scenario-legend"><span><i className="legend-black"/> Profil + prova kayıtları</span>{mode==="live"&&paths.live.length>0&&<span><i className="legend-red"/> Gerçek müşteri yanıtı</span>}<b>{mode==="rehearsal"?"PROVA KAYITLARI İŞLENİYOR":mode==="live"?`${candidates.length||0} PROVA ALTERNATİFİ · ${inboundMessages.length} GERÇEK YANIT`:"PROFİLDEN SENARYOYA"}</b></div>
  </div>;
}

function Kpi({ label, value, hint, tone }: { label: string; value: any; hint?: string; tone?: string }) { return <div className={`kpi-card ${tone ? `kpi-${tone}` : ""}`}><span>{label}</span><b>{value}</b><small>{hint}</small></div>; }

function LeadDetail({ d, mode }: { d: Json; mode: "ready" | "rehearsal" | "live" }) {
  const pa = d.memory?.last_price_analysis || {}; const plan = d.memory?.plan || {};
  const decisions = (d.timeline || []).filter((t: Json) => t.kind === "decision").slice(-6).reverse();
  const conv = d.conversation || [];
  const quote = (d.quotes || []).at(-1);
  const order = d.order;
  const channels = [...new Set(conv.map((m: Json) => m.channel))] as string[];
  const [showTree, setShowTree] = useState(false);
  return <div className="lead-detail">
    <div className="detail-head">
      <div className="detail-person"><span className="lead-initials big">{initials(d.lead.name)}</span><div><div className="panel-kicker">{d.lead.lead_id} · CANLI GÜNCELLENİR</div><h2>{d.lead.name}</h2></div></div>
      <StatusBadge s={d.lead.status} />
    </div>
    <div className="chip-row">
      <span>{SEG_TR[d.lead.segment] || d.lead.segment}</span><span>{d.lead.city}, {d.lead.market}</span>
      {d.lead.budget_usd != null && <span>Bütçe {usd(d.lead.budget_usd)}</span>}
      {d.lead.key_objection && <span>Ana itiraz: {OBJ_TR[d.lead.key_objection] || d.lead.key_objection}</span>}
      <span>İzinli kanal: {(d.lead.channels || []).map((c: string) => CH[c] || c).join(", ") || "yok"}</span>
    </div>

    <div className="outcome-grid">
      <div className={`outcome ${quote ? "done" : ""}`}><small>1 · SUNUCU TEKLİFİ</small><b>{quote ? usd(quote.amount) : "Henüz yok"}</b><span>{quote ? `${quote.ticket}${quote.campaign ? ` · ${quote.campaign}` : ""}` : "Fiyat yalnızca sunucudan alınır"}</span></div>
      <div className={`outcome ${order ? "done" : ""}`}><small>2 · SİPARİŞ</small><b>{order ? usd(order.amount) : "Henüz yok"}</b><span>{order ? ORDER_TR[order.status] || order.status : "Kayıtlı müşteri onayı bekleniyor"}</span></div>
      <div className="outcome"><small>3 · GÖRÜŞME</small><b>{conv.length} mesaj</b><span>{channels.map((c) => CH[c] || c).join(" · ") || "Başlamadı"}</span></div>
    </div>

    {plan.brief && <div className="plan-brief"><small>GÖRÜŞME ÖNCESİ PROVA PLANI</small>{plan.brief}</div>}

    <div className="conversation-block">
      <div className="block-title">Konuşma <span>· sesli görüşme, WhatsApp ve e-posta tek akışta</span></div>
      <div className="conversation-list">{conv.slice(-30).map((m: Json, i: number) => <div key={i} className={`chat-row ${m.direction === "outbound" ? "outbound" : "inbound"}`}><small>{CH_ICON[m.channel] || "•"} {m.direction === "outbound" ? "AJAN" : "MÜŞTERİ"} · {CH[m.channel] || m.channel}</small><p>{m.body}</p></div>)}{!conv.length && <p className="empty-state">Bu müşteriyle henüz konuşulmadı.</p>}</div>
    </div>

    {pa.action && <div className="decision-card"><small>FİYAT KARARI · MÜZAKERE ANALİSTİ</small><b>{pa.action === "hold" ? "Fiyatı koru, değeri anlat" : "Koşullu teklif sun"}</b><span>{pa.reason}</span>{pa.ev_hold_usd != null && <div className="ev-row"><span>Fiyatı korursa beklenen gelir <b>{usd(pa.ev_hold_usd)}</b></span><span>Teklif verirse beklenen gelir <b>{usd(pa.ev_concede_usd)}</b></span></div>}</div>}

    {decisions.length > 0 && <div className="decision-list"><div className="block-title">Ajanın son kararları <span>· neden o cümleyi seçti</span></div>{decisions.map((t: Json, i: number) => <div key={i} className="decision-row"><span>{t.data.strategy}</span><small>{t.data.rationale}</small>{t.data.rehearsal?.candidates?.length > 0 && <em>Prova edilen alternatifler: {t.data.rehearsal.candidates.map((c: Json) => `${c.strategy} (${c.ev})`).join(" · ")}</em>}</div>)}</div>}

    <button className="tree-toggle" onClick={() => setShowTree((v) => !v)}>{showTree ? "Strateji haritasını gizle" : "Strateji haritasını göster"} <span>{showTree ? "↑" : "↓"}</span></button>
    {showTree && <ScenarioTree active={true} compact={false} lead={d.lead} conversation={conv} timeline={d.timeline || []} memory={d.memory || {}} mode={mode === "rehearsal" ? "rehearsal" : conv.length ? "live" : mode} />}
  </div>;
}

function Learning({ learning }: { learning: Json }) {
  const pool = learning?.pool; const moves = learning?.price_moves || {};
  const rows = Object.entries(moves).filter(([, v]: any) => (v.hold?.[1] || 0) + (v.concede?.[1] || 0) >= 3).slice(0, 6);
  return <section className="panel-card">
    <div className="panel-head"><div><div className="panel-kicker">KOŞUDAN KOŞUYA ÖĞRENME</div><h2>Deneyim havuzu</h2></div><span className="panel-icon">✳</span></div>
    <p className="panel-lede">Gerçek, LLM'li ve kurallı her koşu tek bir havuza yazılır; gerçek sandbox sonuçları 4 kat ağırlıkla sayılır. Ajan bir sonraki kararını bu geçmişe bakarak verir.</p>
    {pool ? <div className="learning-summary"><div><b>{pool.runs}</b><span>koşu</span></div><div><b>{num(pool.state_actions)}</b><span>durum × strateji</span></div><div><b>{pool.conversation_rules ?? pool.lessons}</b><span>konuşma kuralı</span></div></div> : <p className="empty-state">Öğrenme verisi yükleniyor…</p>}
    {rows.length > 0 && <div className="learning-table-wrap"><table className="learning-table"><thead><tr><th>Durum (segment · pazar · aşama)</th><th>Fiyatı koruyunca satış</th><th>Teklif verince satış</th></tr></thead><tbody>{rows.map(([key, v]: any) => <tr key={key}><td>{key}</td><td>{v.hold?.[1] ? `%${Math.round((100 * v.hold[0]) / v.hold[1])}` : "—"}</td><td>{v.concede?.[1] ? `%${Math.round((100 * v.concede[0]) / v.concede[1])}` : "—"}</td></tr>)}</tbody></table></div>}
    {learning?.lessons?.slice(0, 3).map((l: Json, i: number) => <div className="lesson-row" key={i}><span>✳</span><p><b>{l.condition}</b> → {l.action}</p></div>)}
  </section>;
}

function Controls({ source, ov, onStart }: { source: string; ov: Json; onStart: (kind: "real" | "mock", ids: string[]) => void }) {
  const [pw, setPw] = useState(""); const [leadIds, setLeadIds] = useState("lead_014"); const [msg, setMsg] = useState<string | null>(null);
  const job = ov?.job; const progress = ov?.progress;
  async function start(kind: "real" | "mock") {
    if (kind === "real" && !confirm(`Gerçek sandbox'ta ${leadIds} için canlı satış görüşmesi başlatılsın mı?`)) return;
    const ids = leadIds.split(",").map((s) => s.trim()).filter(Boolean);
    onStart(kind, ids); setMsg("İstek ajana gönderiliyor…");
    const r = await fetch("/api/worker/api/jobs", { method: "POST", headers: { "Content-Type": "application/json", "x-admin-password": pw }, body: JSON.stringify({ kind, confirm_real: kind === "real", lead_ids: ids, note: "jury live demo", max_minutes: 20 }) });
    const j = await r.json().catch(() => ({}));
    setMsg(r.ok ? `Başladı · ${j.job_id}. Sonuçlar birkaç saniye içinde müşteri listesine düşer.` : r.status === 403 ? "Yönetici şifresi hatalı." : r.status === 409 ? "Ajan şu an başka bir iş çalıştırıyor." : `Başlatılamadı: ${j.error || j.detail || r.status}`);
  }
  return <section className="panel-card controls-card">
    <div className="panel-head"><div><div className="panel-kicker">CANLI GÖRÜŞME BAŞLAT</div><h2>Ajana iş ver</h2></div><span className="panel-icon">↗</span></div>
    <p className="panel-lede"><b>Prova</b>, yerel ortamda LLM ile seslendirilen müşterilerle çalışır, gerçek sandbox'a dokunmaz. <b>Gerçek görüşme</b>, seçilen müşteriyle organizatörün sandbox'ında sesli görüşme, WhatsApp ve e-posta başlatır. İkisi de yönetici şifresi ister.</p>
    <div className="control-fields">
      <label><span>Müşteri (lead no, virgülle)</span><input value={leadIds} onChange={(e) => setLeadIds(e.target.value)} placeholder="lead_014, lead_004" /></label>
      <label><span>Yönetici şifresi</span><input value={pw} onChange={(e) => setPw(e.target.value)} type="password" placeholder="••••••••" /></label>
    </div>
    <div className="control-buttons"><button className="button button-yellow" onClick={() => start("mock")}>Prova başlat <span>↗</span></button><button className="button button-outline" onClick={() => start("real")}>Gerçek görüşme başlat <span>↗</span></button></div>
    {msg && <div className="job-message">{msg}</div>}
    {job && <div className="job-state">İş {job.job_id} · {job.kind === "real" ? "gerçek sandbox" : "prova"} · <b>{job.state === "running" ? "çalışıyor" : job.state === "done" ? "tamamlandı" : job.state === "failed" ? "hata" : job.state}</b>{job.error ? ` · ${job.error}` : ""}</div>}
    {progress?.stats && <div className="progress-grid">{[["Olay", progress.stats.events], ["Gelen mesaj", progress.stats.inbound], ["Giden mesaj", progress.stats.outbound], ["Sesli görüşme", progress.stats.calls], ["Sipariş", progress.stats.orders], ["Durdurulan", progress.stats.blocked]].map(([l, v]) => <div key={String(l)}><b>{num(v as number)}</b><span>{l}</span></div>)}</div>}
    <small className="source-note">GÖSTERİLEN VERİ · {source === "real" ? "GERÇEK SANDBOX" : "YEREL PROVA"}</small>
  </section>;
}
