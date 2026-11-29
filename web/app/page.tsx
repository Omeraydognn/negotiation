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

const usd = (v: number | null | undefined) => (v == null ? "—" : `$${Number(v).toLocaleString("en-US", { maximumFractionDigits: 2 })}`);
const STAGE_TR: Record<string, string> = { new: "Yeni", opened: "İletişimde", discovery: "Keşif", offered: "Teklif", objection: "İtiraz", confirming: "Onay bekliyor", won: "Satıldı", declined: "Kapandı", dnc: "İletişim yok" };
const CH: Record<string, string> = { voice: "Ses", whatsapp: "WhatsApp", email: "E-posta" };

export default function Dashboard() {
  const [source, setSource] = useState<"real" | "mock">("mock");
  const [health, setHealth] = useState<Json>(null);
  const [ov, setOv] = useState<Json>(null);
  const [leads, setLeads] = useState<Json[]>([]);
  const [learning, setLearning] = useState<Json>(null);
  const [sel, setSel] = useState<string | null>(null);
  const [detail, setDetail] = useState<Json>(null);
  const [err, setErr] = useState<string | null>(null);
  const [view, setView] = useState<"home" | "workspace">("home");
  const [treeMode, setTreeMode] = useState<"ready"|"rehearsal"|"live">("ready");

  const refresh = useCallback(async () => {
    try {
      const [h, o, l] = await Promise.all([get("health"), get(`api/overview?source=${source}`), get(`api/leads?source=${source}`)]);
      setHealth(h); setOv(o); setLeads(l.leads || []); setErr(null);
      if (o?.job?.state === "running") setTreeMode("rehearsal");
      else if (o?.job?.state === "done" && treeMode === "rehearsal") setTreeMode("live");
    } catch (e: any) { setErr(String(e.message || e)); }
  }, [source, treeMode]);

  useEffect(() => { const initial = window.setTimeout(refresh, 0); const t = setInterval(refresh, 3000); return () => { clearTimeout(initial); clearInterval(t); }; }, [refresh]);
  useEffect(() => { get("api/learning").then(setLearning).catch(() => {}); }, [source]);
  useEffect(() => {
    if (!sel) return;
    const load = () => get(`api/leads/${sel}?source=${source}`).then(setDetail).catch(() => {});
    load(); const t = setInterval(load, 3000); return () => clearInterval(t);
  }, [sel, source]);

  const k = ov?.kpi || {};
  return (
    <main className="app-shell">
      <nav className="top-nav">
        <a className="brand" href="#top" onClick={(e) => { e.preventDefault(); setView("home"); window.scrollTo({ top: 0, behavior: "smooth" }); }}>
          <span className="brand-mark">gc<span>✳</span></span><span>global<span className="brand-light">connect</span></span>
        </a>
        <div className="nav-links"><a href="#method">Nasıl çalışır</a><a href="#workspace" onClick={(e) => { e.preventDefault(); setView("workspace"); document.getElementById("workspace")?.scrollIntoView({ behavior: "smooth" }); }}>Canlı sistem</a><a href="#insights">Öğrenme motoru</a></div>
        <div className="nav-right"><span className={`status-pill ${health?.ok ? "is-online" : "is-offline"}`}><i />{health?.ok ? "Ajan çevrimiçi" : "Bağlantı bekleniyor"}</span><button className="button button-small button-dark" onClick={() => { refresh(); setView("workspace"); document.getElementById("workspace")?.scrollIntoView({ behavior: "smooth" }); }}>Panele geç <span>↗</span></button></div>
      </nav>

      {view === "home" ? (
        <>
          <section className="hero" id="top">
            <div className="hero-copy"><div className="eyebrow"><span className="eyebrow-dot" /> YENİ NESİL SATIŞ ZEKÂSI <span className="eyebrow-divider">/</span> GLOBAL CONNECT 2027</div>
              <h1>Her görüşmeden<br />önce <span>yüzlerce kez</span><br />prova yapar.</h1>
              <p className="hero-lede">Dijital ikizlerle hazırlanan satış uzmanı agent; olası senaryoları dener, doğru pazarlık stratejisini bulur ve gerçek görüşme boyunca planını anlık olarak günceller.</p>
              <div className="hero-actions"><button className="button button-dark" onClick={() => { refresh(); setView("workspace"); document.getElementById("workspace")?.scrollIntoView({ behavior: "smooth" }); }}>Canlı sistemi keşfet <span>↗</span></button><a className="text-link" href="#method">Sistem nasıl çalışıyor? <span>↓</span></a></div>
              <div className="hero-proof"><div className="avatar-stack"><span>AI</span><span>02</span><span>∞</span></div><div><b>Prova et. Öğren. Uyarla.</b><small>Satış stratejisi, her yeni sinyalle gelişir.</small></div></div>
            </div>
            <div className="hero-art" aria-label="Satış senaryolarının dallanan strateji haritası">
              <div className="art-orbit orbit-one"/><div className="art-orbit orbit-two"/><div className="art-label label-top"><span className="mini-dot"/> DIGITAL TWIN LAB <span>● LIVE</span></div>
              <svg className="hero-tree" viewBox="0 0 650 560" role="img" aria-label="Dijital ikizden farklı satış senaryolarına açılan animasyonlu strateji dalları">
                <defs><linearGradient id="treeStroke" x1="0" x2="1" y1="1" y2="0"><stop stopColor="#ffc62f"/><stop offset="1" stopColor="#f2a900"/></linearGradient><filter id="glow"><feGaussianBlur stdDeviation="4" result="blur"/><feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>
                <path className="tree-branch branch-main" d="M324 493 C324 430 323 401 324 350 C325 296 322 271 320 229 C318 183 322 151 324 103"/><path className="tree-branch" d="M324 352 C273 332 238 306 205 273 C171 240 153 212 126 181"/><path className="tree-branch" d="M324 352 C373 331 409 307 443 274 C478 240 495 209 525 180"/><path className="tree-branch" d="M320 230 C280 212 250 190 230 160 C214 138 207 115 198 86"/><path className="tree-branch" d="M320 229 C365 211 392 186 416 156 C434 133 443 107 454 79"/><path className="tree-branch branch-thin" d="M205 273 C191 248 190 222 184 200"/><path className="tree-branch branch-thin" d="M443 274 C461 251 469 228 478 206"/><path className="tree-branch branch-thin" d="M230 160 C215 145 196 139 176 136"/><path className="tree-branch branch-thin" d="M416 156 C434 141 455 136 473 129"/>
                {[ [324,352],[205,273],[443,274],[320,230],[230,160],[416,156],[126,181],[525,180],[198,86],[454,79],[184,200],[478,206],[176,136],[473,129] ].map(([cx,cy],i)=><circle key={i} className={`tree-node ${i===0?"node-active":""}`} cx={cx} cy={cy} r={i===0?7:4}/>)}
                <circle className="tree-pulse" cx="324" cy="352" r="14"/><circle className="tree-root" cx="324" cy="494" r="15"/>
                <g className="tree-caption"><rect x="74" y="292" width="125" height="35" rx="17"/><text x="136" y="314" textAnchor="middle">Fiyat itirazı</text><rect x="454" y="299" width="130" height="35" rx="17"/><text x="519" y="321" textAnchor="middle">Değer arayışı</text><rect x="70" y="76" width="118" height="35" rx="17"/><text x="129" y="98" textAnchor="middle">Kararsızlık</text><rect x="450" y="64" width="129" height="35" rx="17"/><text x="514" y="86" textAnchor="middle">Satın alma niyeti</text></g>
              </svg>
              <div className="profile-card"><div className="profile-avatar">AK</div><div><small>DİJİTAL İKİZ · PROFİL #014</small><b>Ayşe Kaya</b><span>Kurucu · Berlin, DE</span></div><span className="profile-signal">●</span></div>
              <div className="strategy-chip"><span>✳</span><div><small>CANLI STRATEJİ</small><b>Değeri savun · güveni artır</b></div><span className="chip-arrow">↗</span></div>
              <div className="art-label label-bottom"><span className="signal-bars"><i/><i/><i/><i/></span> 12 SENARYO TEST EDİLİYOR <span>+8 yeni dal</span></div>
              <div className="hero-card-note">Her yanıt yeni bir olasılık.<br/><b>Her olasılık, daha iyi bir hamle.</b></div>
            </div>
            <div className="hero-side-note">SATIŞIN<br/>GELECEĞİ <span>→</span></div>
          </section>

          <section className="intro-strip"><div className="intro-number">01 <span>/ 03</span></div><p>Tek bir satış konuşması, sayısız olasılık. <b>Biz hepsine önceden hazırlanıyoruz.</b></p><a href="#method">Yaklaşımımızı gör <span>↓</span></a></section>

          <section className="method-section" id="method"><div className="section-heading"><div><div className="eyebrow dark-eyebrow"><span className="eyebrow-dot"/> SATIŞIN ARKA PLANINDA</div><h2>İyi satış, iyi<br/><span>hazırlıkla</span> başlar.</h2></div><p>Agent, gerçek kişiyle konuşmadan önce onun profiline özel dijital ikizler oluşturur. Onlarca prova, tek bir görüşme için en doğru stratejiyi şekillendirir.</p></div>
            <div className="method-grid"><MethodCard num="01" title="Profili tanır" text="İhtiyaç, bütçe, pazar ve olası itirazlar kişi özelinde analiz edilir. Her dijital ikiz farklı bir karar biçimini temsil eder." icon="◉"/><MethodCard num="02" title="Olasılıkları dener" text="Dijital ikizlerle onlarca senaryo prova edilir. Farklı mesajlar, fiyat itirazları ve satın alma sinyalleri simüle edilir." icon="⌘"/><MethodCard num="03" title="Stratejiyi uyarlar" text="Görüşme başladığında gerçek yanıtlar senaryo ağacını günceller. Agent, başarılı ve kârlı satış için bir sonraki hamlesini seçer." icon="↗"/></div>
          </section>

          <section className="feature-section" id="insights"><div className="feature-copy"><div className="eyebrow"><span className="eyebrow-dot"/> CANLI SENARYO MOTORU</div><h2>Konuşma değişir.<br/><span>Strateji de.</span></h2><p>Gerçek görüşmedeki her sinyal, prova ağacındaki dalları yeniden şekillendirir. Yeni itirazlar yeni senaryolara; değişen olasılıklar daha isabetli pazarlık hamlelerine dönüşür.</p><div className="feature-points"><div><span>↗</span> Görüşmeyle eş zamanlı senaryo güncellemesi</div><div><span>↗</span> Her fiyat kararı için olasılık ve beklenen değer</div><div><span>↗</span> Sınırları koruyan güvenli pazarlık stratejisi</div></div><button className="button button-light" onClick={() => { setView("workspace"); document.getElementById("workspace")?.scrollIntoView({ behavior: "smooth" }); }}>Sistemi canlı incele <span>↗</span></button></div><div className="feature-visual"><ScenarioTree active={true} compact={false} mode="live" conversation={[{direction:"inbound",body:"Bütçem bu ay biraz sınırlı…"}]}/><div className="feature-visual-caption"><span className="live-indicator"/> AYŞE KAYA İLE GÖRÜŞME · CANLI</div><div className="message-float"><small>SON SİNYAL · 00:08</small><span>“Bütçem bu ay biraz sınırlı…”</span><b>→ Bütçe hassasiyeti senaryosu güçlendi</b></div></div></section>

          <section className="closing-cta"><div className="eyebrow dark-eyebrow"><span className="eyebrow-dot"/> HER GÖRÜŞMEYE HAZIR</div><h2>Satış stratejisi<br/>artık <span>öğreniyor.</span></h2><button className="button button-dark" onClick={() => { setView("workspace"); document.getElementById("workspace")?.scrollIntoView({ behavior: "smooth" }); }}>Canlı kontrol kulesine git <span>↗</span></button><span className="closing-star">✳</span></section>
          </>
      ) : (
        <section id="workspace" className="workspace">
            <div className="workspace-heading"><div><div className="eyebrow dark-eyebrow"><span className="eyebrow-dot"/> GLOBAL CONNECT · LIVE WORKSPACE</div><h1>Satış kontrol kulesi</h1><p>Prova senaryoları, canlı görüşmeler ve strateji kararları tek yerde.</p></div><div className="workspace-actions"><span className={`status-pill ${health?.ok ? "is-online" : "is-offline"}`}><i/>{health?.ok ? `Ajan çevrimiçi · ${(health.llm_backends || []).join(" → ") || "kural beyni"}` : "Ajan bağlantısı yok"}</span><div className="source-toggle">{(["mock", "real"] as const).map((s)=><button key={s} className={source===s?"selected":""} onClick={()=>{setSource(s);setSel(null);}}>{s==="mock"?"Prova verisi":"Canlı sandbox"}</button>)}</div></div></div>
          {err && <div className="error-banner">{err}</div>}
          <section className="kpi-grid"><Kpi label="Kişi profili" value={k.leads ?? "—"} hint="analiz edilen"/><Kpi label="Başarılı satış" value={k.orders ?? "—"} hint="sipariş"/><Kpi label="Satış geliri" value={usd(k.revenue_usd)} hint="toplam"/><Kpi label="Tam fiyat" value={k.full_price_orders ?? "—"} hint="değer korundu"/><Kpi label="Stratejik teklif" value={k.discounted_orders ?? "—"} hint="indirimli satış"/><Kpi label="Engellenen ihlal" value={k.blocked_attempts ?? "—"} hint="politika motoru"/></section>
          <div className="workspace-grid"><section className="panel-card lead-panel"><div className="panel-head"><div><div className="panel-kicker">KİŞİ ANALİZİ</div><h2>Görüşme profilleri <span>· {ov?.run_id ?? "run bekleniyor"}</span></h2></div><span className="refresh-note"><i/> 3 sn&apos;de yenilenir</span></div><div className="lead-list">{leads.map((l)=><button key={l.lead_id} onClick={()=>setSel(l.lead_id)} className={`lead-row ${sel===l.lead_id?"active":""}`}><span className="lead-initials">{String(l.name||"?").split(" ").map((x:string)=>x[0]).slice(0,2).join("")}</span><span className="lead-person"><b>{l.name}</b><small>{l.lead_id} · {l.city} ({l.market}) · {l.segment}</small></span><span className="lead-stage">{STAGE_TR[l.stage]||l.stage}</span><span className="lead-price">{l.order_usd!=null?usd(l.order_usd):"—"}</span><span className="row-arrow">↗</span></button>)}{!leads.length&&<p className="empty-state">Bu kaynakta henüz kişi profili veya koşu yok.</p>}</div></section>
            <section className="panel-card analysis-panel">{detail?<LeadDetail d={detail} mode={treeMode}/>:<><div className="panel-head"><div><div className="panel-kicker">PROVA SENARYOLARI</div><h2>Canlı strateji ağacı</h2></div><span className="live-tag"><i/> AĞAÇ HAZIR</span></div><ScenarioTree active={false} compact={true} mode={treeMode}/><p className="analysis-hint">Bir kişi profili seçtiğinde görüşme sinyalleri ve olası pazarlık yolları burada görünür.</p></>}</section>
          </div>
          <div className="workspace-grid lower-grid"><Learning learning={learning}/><Controls source={source} ov={ov} onStart={(kind,ids)=>{setSel(ids[0]||leads[0]?.lead_id||null);setTreeMode(kind==="mock"?"rehearsal":"live");}}/></div>
          <button className="back-home" onClick={()=>{setView("home");window.scrollTo({top:0,behavior:"smooth"});}}>← Ana sayfaya dön</button>
        </section>
      )}
      <footer className="site-footer"><a className="brand" href="#top" onClick={(e)=>{e.preventDefault();setView("home");window.scrollTo({top:0,behavior:"smooth"});}}><span className="brand-mark">gc<span>✳</span></span><span>global<span className="brand-light">connect</span></span></a><span>DIASPORA AI SALES CHALLENGE · 2027</span><span>İnsan sezgisi. Agent hızı.</span></footer>
    </main>
  );
}

function MethodCard({num,title,text,icon}:{num:string;title:string;text:string;icon:string}) { return <article className="method-card"><div className="method-card-top"><span>{num} / 03</span><i>{icon}</i></div><h3>{title}</h3><p>{text}</p><span className="method-arrow">↗</span></article>; }

const scenarioNames = ["Fiyat hassasiyeti", "Değer anlatımı", "Bütçe itirazı", "Karar verici", "Satın alma", "Takip planı"];
function ScenarioTree({active,compact,lead,conversation=[],mode="ready"}:{active:boolean;compact:boolean;lead?:Json;conversation?:Json[];mode?:"ready"|"rehearsal"|"live"}) {
  const treeId=useId().replace(/[^a-zA-Z0-9_-]/g,"");
  const lastMessage = [...conversation].reverse().find((m)=>m.direction==="inbound")?.body || "";
  const branches = useMemo(()=>{
    const text=lastMessage.toLocaleLowerCase("tr");
    if(/bütçe|pahalı|fiyat|indirim|maliyet/.test(text)) return ["Fiyat itirazı","Değer kanıtı","Ödeme zamanı","Bütçe sınırı","Karar verici","Satın alma"];
    if(/düşün|sonra|emin|karar ver/.test(text)) return ["Karar süresi","Alternatifler","Risk azaltma","Güven sinyali","Karar verici","Takip planı"];
    if(/ilgilen|ihtiyaç|ekip|network|bağlantı/.test(text)) return ["İhtiyaç eşleşmesi","Değer anlatımı","Ekip faydası","Etkinlik uyumu","Satın alma","Takip planı"];
    return scenarioNames;
  },[lastMessage]);
  const paths = useMemo(()=>{
    const ends=[56,150,244,340,434,528];
    const base=ends.map((end,i)=>{
      const sway=(i-2.5)*12;
      const c1=290+(end-290)*.12+sway;
      const c2=290+(end-290)*.42-sway*.45;
      const c3=290+(end-290)*.64+sway*.65;
      const c4=290+(end-290)*.88-sway*.3;
      return {i,end,d:`M290 55 C${c1} 87 ${c2} 102 ${290+(end-290)*.34} 126 S${c3} 158 ${290+(end-290)*.61} 177 S${c4} 207 ${end} 235`};
    });
    const live=[0,1,2,3].map((n)=>{
      const source=base[(n*2+1)%base.length];
      const sx=source.end*.42+290*.58;
      const ex=[35,190,380,545][n];
      const ey=[218,247,224,246][n];
      return {i:n,source:(n*2+1)%base.length,d:`M${sx} ${153+n%2*10} C${sx+(ex-sx)*.26} ${143+n*6} ${sx+(ex-sx)*.42} ${178-n*4} ${sx+(ex-sx)*.55} ${190+n*3} S${ex-20} ${ey-28} ${ex} ${ey}`};
    });
    return {base,live};
  },[]);
  const activeIndex=/bütçe|pahalı|fiyat|indirim|maliyet/i.test(lastMessage)?2:/düşün|sonra|emin|karar ver/i.test(lastMessage)?3:/satın|onay|evet|order|teşekkür/i.test(lastMessage)?4:1;
  const person=lead?.name || "Ayşe Kaya";
  const initials=String(person).split(" ").map((x:string)=>x[0]).slice(0,2).join("");
  return <div className={`scenario-tree ${compact?"tree-compact":""} ${active?"tree-live":""} roots-${mode}`}>
    <div className="scenario-top"><span className="scenario-person"><i>{initials}</i><span><small>{mode==="rehearsal"?"PROVA SENARYOLARI":mode==="live"?"KONUŞMA ANALİZİ":"DİJİTAL İKİZ"}</small><b>{person}</b></span></span><span className="scenario-count">{mode==="rehearsal"?"12":Math.max(6,branches.length)} <small>senaryo</small></span></div>
    <svg key={`${mode}-${lastMessage}-${branches.join("|")}`} viewBox="0 0 580 310" role="img" aria-label="Bir başlangıç noktasından yayılan siyah prova senaryoları ve gerçek görüşme sonrası eklenen kırmızı dallar">
      <circle className="scenario-origin-halo" cx="290" cy="55" r="15"/><circle className="scenario-origin" cx="290" cy="55" r="5.5"/>
      {paths.base.map(({i,end,d})=><g key={`base-${i}`} className={`scenario-base-group ${mode==="live"?"base-dimmed":""}`} style={{"--branch-delay":`${i*.12}s`} as React.CSSProperties}>
        <path pathLength="1" id={`${treeId}-scenario-${i}`} className="scenario-base-line" d={d}/>
        <circle className="scenario-endpoint" cx={end} cy="276" r="2.7"/>
      </g>)}
      {mode==="live"&&paths.live.map(({i,d})=><g key={`live-${i}`} className={`scenario-live-group ${i===activeIndex?"live-selected":""}`} style={{"--branch-delay":`${i*.18}s`} as React.CSSProperties}>
        <path pathLength="1" className="scenario-live-line" d={d}/>
        <circle className="scenario-live-endpoint"><animateMotion dur={`${2.8+i*.25}s`} repeatCount="indefinite" begin={`${i*.22}s`} path={d}/></circle>
      </g>)}
    </svg>
    <div className="scenario-label-grid">{branches.map((label,i)=><span key={`${i}-${label}`} className={mode==="live"&&i===activeIndex?"label-live":""}><i/>{label}</span>)}</div>
    <div className="scenario-legend"><span><i className="legend-black"/> Önceden prova edilen senaryolar</span>{mode==="live"&&<span><i className="legend-red"/> Görüşmede oluşan yeni yollar</span>}<b>{mode==="rehearsal"?"SENARYOLAR OLUŞUYOR":mode==="live"?"GERÇEK YANIT · YENİ DALLAR":"BAŞLANGIÇ NOKTASI"}</b></div>
  </div>;
}

function Kpi({label,value,hint}:{label:string;value:any;hint?:string}) { return <div className="kpi-card"><span>{label}</span><b>{value}</b><small>{hint}</small></div>; }
function Stage({s}:{s:string}) { return <span className={`stage stage-${s}`}>{STAGE_TR[s]||s}</span>; }

function LeadDetail({d,mode}:{d:Json;mode:"ready"|"rehearsal"|"live"}) {
  const pa=d.memory?.last_price_analysis||{}; const plan=d.memory?.plan||{};
  const decisions=(d.timeline||[]).filter((t:Json)=>t.kind==="decision").slice(-6).reverse();
  const branches=useMemo(()=>{const msgs=d.conversation||[];const last=msgs[msgs.length-1]?.body||"";if(/bütçe|pahalı|fiyat|indirim/i.test(last))return ["Bütçe hassasiyeti","Değer karşılaştırma","Kampanya koşulu","Ödeme zamanı","Karar verici","Satın alma"] as string[];if(/düşüneyim|sonra|emin/i.test(last))return ["Karar süresi","Alternatifler","Risk azaltma","Takip planı","Güven sinyali","Satın alma"] as string[];return ["Değer anlatımı","Fiyat hassasiyeti","Zamanlama","Karar verici","İtiraz çözümü","Satın alma"] as string[];},[d]);
  return <div className="lead-detail"><div className="panel-head"><div><div className="panel-kicker">KİŞİ ANALİZİ · CANLI GÜNCELLENİR</div><h2>{d.lead.name} <Stage s={d.memory.stage}/></h2></div><span className="live-tag"><i/> {d.memory.stage==="won"?"SATIŞ TAMAMLANDI":"GÖRÜŞME CANLI"}</span></div><div className="lead-meta">{d.lead.lead_id} · {d.lead.city} ({d.lead.market}) · {d.lead.segment} · bütçe {usd(d.lead.budget_usd)}</div>{plan.brief&&<div className="plan-brief"><small>PROVA PLANI</small>{plan.brief}</div>}
    <ScenarioTree active={true} compact={false} lead={d.lead} conversation={d.conversation||[]} mode={mode==="rehearsal"?"rehearsal":d.conversation?.length?"live":mode}/>
    {pa.action&&<div className="decision-card"><small>MÜZAKERE ANALİSTİ · SON FİYAT KARARI</small><b>{pa.action==="hold"?"Değeri koru · liste fiyatında kal":"Koşula bağlı teklif sun"}</b><span>{pa.reason}</span>{pa.ev_hold_usd!=null&&<div className="ev-row"><span>Fiyatı koru <b>{usd(pa.ev_hold_usd)}</b></span><span>Teklif ver <b>{usd(pa.ev_concede_usd)}</b></span></div>}</div>}
    <div className="conversation-block"><div className="panel-kicker">GÖRÜŞME AKIŞI · SES / WHATSAPP / E-POSTA</div><div className="conversation-list">{(d.conversation||[]).slice(-6).map((m:Json,i:number)=><div key={i} className={`chat-row ${m.direction==="outbound"?"outbound":"inbound"}`}><small>{m.direction==="outbound"?"AGENT":"MÜŞTERİ"} · {CH[m.channel]||m.channel}</small><p>{m.body}</p></div>)}{!d.conversation?.length&&<p className="empty-state">Görüşme henüz başlamadı. Prova senaryoları hazır.</p>}</div></div>
    <div className="decision-list"><div className="panel-kicker">STRATEJİ KARAR İZİ</div>{decisions.map((t:Json,i:number)=><div key={i} className="decision-row"><span>{t.data.strategy}</span><small>{t.data.rationale}</small>{t.data.rehearsal?.candidates?.length>0&&<em>Prova: {t.data.rehearsal.candidates.map((c:Json)=>`${c.strategy} · EV ${c.ev}`).join(" / ")}</em>}</div>)}</div><div className="scenario-update"><i/> SON SİNYALİ TAKİP EDEN OLASILIKLAR <span>{branches.join(" · ")}</span></div></div>;
}

function Learning({learning}:{learning:Json}) { const pool=learning?.pool;const moves=learning?.price_moves||{};const rows=Object.entries(moves).filter(([,v]:any)=>(v.hold?.[1]||0)+(v.concede?.[1]||0)>=3).slice(0,8);return <section className="panel-card"><div className="panel-head"><div><div className="panel-kicker">KOŞUDAN KOŞUYA İYİLEŞME</div><h2>Deneyim havuzu</h2></div><span className="panel-icon">✳</span></div>{pool?<div className="learning-summary"><b>{pool.runs}</b><span>koşu tamamlandı</span><b>{pool.state_actions}</b><span>durum &amp; strateji</span><b>{pool.lessons}</b><span>öğrenilen ders</span></div>:<p className="empty-state">Öğrenme verisi yükleniyor…</p>}<div className="learning-table-wrap"><table className="learning-table"><thead><tr><th>Segment · pazar · durum</th><th>Fiyatı koru</th><th>Teklif ver</th><th>Gereksiz</th></tr></thead><tbody>{rows.map(([key,v]:any)=><tr key={key}><td>{key}</td><td>{v.hold?.[1]?`${Math.round(100*v.hold[0]/v.hold[1])}%`:"—"}</td><td>{v.concede?.[1]?`${Math.round(100*v.concede[0]/v.concede[1])}%`:"—"}</td><td>{v.concede?.[1]?`${Math.round(100*(v.concede[2]||0)/v.concede[1])}%`:"—"}</td></tr>)}</tbody></table></div>{learning?.lessons?.slice(0,3).map((l:Json,i:number)=><div className="lesson-row" key={i}><span>✳</span><p><b>{l.condition}</b> → {l.action}</p></div>)}</section>; }

function Controls({source,ov,onStart}:{source:string;ov:Json;onStart:(kind:"real"|"mock",ids:string[])=>void}) { const[pw,setPw]=useState("");const[leadIds,setLeadIds]=useState("lead_014");const[msg,setMsg]=useState<string|null>(null);const job=ov?.job;async function start(kind:"real"|"mock"){if(kind==="real"&&!confirm(`GERÇEK sandbox'ta ${leadIds} için canlı koşu başlatılsın mı?`))return;const ids=leadIds.split(",").map(s=>s.trim()).filter(Boolean);onStart(kind,ids);setMsg("Senaryo kökleri hazırlanıyor…");const r=await fetch("/api/worker/api/jobs",{method:"POST",headers:{"Content-Type":"application/json","x-admin-password":pw},body:JSON.stringify({kind,confirm_real:kind==="real",lead_ids:ids,note:"jury live demo",max_minutes:20})});const j=await r.json().catch(()=>({}));setMsg(r.ok?`Başladı: ${j.job_id}`:`Hata: ${j.error||j.detail||r.status}`);}return <section className="panel-card controls-card"><div className="panel-head"><div><div className="panel-kicker">SİMÜLASYON VE GÖRÜŞME</div><h2>Bir sonraki provayı başlat</h2></div><span className="panel-icon">↗</span></div><p>Yerel mock provası, agent’ın dijital ikiz senaryolarını ve yeni stratejileri değerlendirir.</p><div className="control-fields"><input value={leadIds} onChange={e=>setLeadIds(e.target.value)} placeholder="lead_014, lead_004"/><input value={pw} onChange={e=>setPw(e.target.value)} type="password" placeholder="Yönetici şifresi"/></div><div className="control-buttons"><button className="button button-yellow" onClick={()=>start("mock")}>Prova başlat <span>↗</span></button><button className="button button-outline" onClick={()=>start("real")}>Gerçek görüşme <span>↗</span></button></div>{msg&&<div className="job-message">{msg}</div>}{job&&<div className="job-state">{job.job_id} · {job.kind} · <b>{job.state}</b>{job.error?` · ${job.error}`:""}</div>}{ov?.progress&&<pre className="progress-json">{JSON.stringify(ov.progress,null,2)}</pre>}<small className="source-note">VERİ KAYNAĞI · {source==="real"?"CANLI SANDBOX":"YEREL PROVA"}</small></section>; }
