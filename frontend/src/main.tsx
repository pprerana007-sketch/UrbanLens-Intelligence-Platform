import {useEffect,useMemo,useState} from 'react'
import {createRoot} from 'react-dom/client'
import {BarChart,Bar,CartesianGrid,XAxis,YAxis,Tooltip,ResponsiveContainer,Cell,Legend} from 'recharts'
import {GeoMap} from './Map'
import {api,show,shortDate,Area,Detail,Mode,Insights,categories,colors,issueTypes,regionColors} from './model'
import {BuyerDashboard} from './BuyerDashboard'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import {StudyProvider} from './intel/shared'
import {Overview,Residential,Commercial,Opportunities,RiskPage} from './intel/assess'
import {GridPage,Simulator,SiteSelector,ComparePro,Assistant,Saved,Reports} from './intel/discover'
import {MLPage} from './intel/ml'
import './style.css'
import './intel.css'
window.L=L

const regions=['All areas','Central','East','North','South','South-East','West','Custom']
const featured=['Whitefield','Jayanagar','HSR Layout','Yelahanka']
const glyphs=['✚','▤','♧','▦','◫','◈','₹','◇','✦','▣','▥','◉','≈']
const navGroups:[string,[string,string,string][]][]=[
 ['Explore',[['/overview','Overview Dashboard','◎'],['/explore','Explore Bengaluru','⌕']]],
 ['Assess',[['/residential','Residential Intelligence','⌂'],['/commercial','Commercial Intelligence','▣'],['/risk','Risk Intelligence','≈'],['/simulator','What-If Simulator','⇄']]],
 ['Discover',[['/opportunities','Business Opportunity Finder','✦'],['/grid','Grid Intelligence','▦'],['/site-selector','Smart Site Selector','◉'],['/ml','ML Intelligence','◫']]],
 ['Decide',[['/compare','Location Comparison','⚖'],['/ai','UrbanLens AI','✧'],['/saved','Saved Locations','☆'],['/reports','Reports and Analytics','↧']]]]
const intelPages:Record<string,()=>any>={overview:Overview,residential:Residential,commercial:Commercial,risk:RiskPage,simulator:Simulator,opportunities:Opportunities,grid:GridPage,'site-selector':SiteSelector,ml:MLPage,compare:ComparePro,ai:Assistant,saved:Saved}
const href=(path:string)=>'#'+path
const route=()=>location.hash.slice(1)||'/'
function Sidebar({path}:{path:string}){
 const [open,setOpen]=useState(false)
 const page='/'+path.split('?')[0].split('/')[1]
 return <aside className={'sidebar '+(open?'open':'')} aria-label="Main navigation"><button className="nav-toggle" aria-expanded={open} onClick={()=>setOpen(!open)}>☰ Menu</button>
  <nav>{navGroups.map(([g,items])=><div key={g}><small>{g}</small>{items.map(([p,n,i])=><a key={p} href={href(p)} onClick={()=>setOpen(false)} className={page===p||(p==='/explore'&&page==='/area')?'current':''}><span aria-hidden="true">{i}</span>{n}</a>)}</div>)}</nav></aside>
}
function Search({areas,onChoose}:{areas:Area[];onChoose:(a:Area)=>void}){
 const [q,setQ]=useState(''),[open,setOpen]=useState(false)
 const matches=areas.filter(a=>(a.name+' '+a.aliases).toLowerCase().includes(q.trim().toLowerCase())).slice(0,8)
 return <div className="search-wrap"><form className="search" onSubmit={e=>{e.preventDefault();if(matches[0]){onChoose(matches[0]);setOpen(false)}else if(q.trim()){location.hash='/explore?q='+encodeURIComponent(q.trim())}}}>
  <span aria-hidden="true">⌕</span><input aria-label="Find a Bengaluru locality" placeholder="Search for a locality…" value={q} onFocus={()=>setOpen(true)} onBlur={()=>setOpen(false)} onChange={e=>{setQ(e.target.value);setOpen(true)}} onKeyDown={e=>{if(e.key==='Escape')setOpen(false)}}/><button className="primary">Search <span>↗</span></button>
 </form>{open&&<div className="suggestions">{matches.length?matches.map(a=><button key={a.id} onMouseDown={e=>e.preventDefault()} onClick={()=>{onChoose(a);setOpen(false)}}>{a.name}<small>{a.region}</small></button>):<span>No local match. Search to continue in Explore Areas.</span>}</div>}</div>
}
function Kicker({children}:{children:React.ReactNode}){return <p className="kicker"><i/>{children}</p>}
function Empty({children}:{children:React.ReactNode}){return <div className="empty">{children}</div>}
function Metric({title,value,note}:{title:string;value:string;note:string}){return <div className="metric"><small>{title}</small><strong>{value}</strong><span>{note}</span></div>}
function Section({title,sub,children}:{title:string;sub?:string;children:React.ReactNode}){return <section className="panel"><h2>{title}</h2>{sub&&<p className="muted sub">{sub}</p>}{children}</section>}
function Alert({children}:{children:React.ReactNode}){return <p className="alert" role="alert">{children}</p>}
function useLoad<T>(path:string){
 const [data,setData]=useState<T|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(true),[reload,setReload]=useState(0)
 useEffect(()=>{let current=true;setData(null);setError('');setLoading(true);api<T>(path).then(x=>{if(current)setData(x)}).catch(e=>{if(current)setError(e.message)}).finally(()=>{if(current)setLoading(false)});return()=>{current=false}},[path,reload])
 return {data,setData,error,loading,refresh:()=>setReload(v=>v+1)}
}
function App(){
 const [path,setPath]=useState(route)
 const mode:Mode='osm'
 const [email,setEmail]=useState(''),[auth,setAuth]=useState(false)
 const catalog=useLoad<Area[]>('/areas')
 const areas=catalog.data||[]
 useEffect(()=>{const fn=()=>{setPath(route());window.scrollTo(0,0)};window.addEventListener('hashchange',fn);api<{email:string|null}>('/account').then(d=>setEmail(d.email||'')).catch(()=>{});return()=>window.removeEventListener('hashchange',fn)},[])
 const go=(id:string)=>{location.hash='/area/'+id}
 const [pathname,query]=path.split('?')
 const page=pathname.split('/')[1]
 return <>
 <header className="header"><div className="shell topbar"><a href="#/" className="brand"><span className="logo">◈</span><strong>Urban<span>Lens</span></strong></a>
 <nav aria-label="Secondary"><a href="#/" className={page===''?'current':''}>Home</a><a href="#/about" className={page==='about'?'current':''}>About & methodology</a></nav>
 <button className="account" onClick={()=>setAuth(true)}>{email?'Account':'Log in / Sign up'} <span>↗</span></button></div></header>
 {catalog.error&&<div className="shell"><Alert>{catalog.error}</Alert><button onClick={catalog.refresh}>Retry catalog</button></div>}
 <StudyProvider areas={areas}><div className="app-body"><Sidebar path={path}/>
 <main>
 {page===''&&<Home areas={areas} go={go}/>}
 {page in intelPages&&(()=>{const P=intelPages[page];return <div className="shell section"><P key={page}/></div>})()}
 {page==='reports'&&<div className="shell section"><Reports Insights={()=><InsightsPage mode={mode}/>}/></div>}
 {page==='explore'&&<Explore key={path} initialQuery={new URLSearchParams(query).get('q')||''} areas={areas} go={go} reload={catalog.refresh} loading={catalog.loading}/>}
 {page==='area'&&<BuyerDashboard key={path} id={path.split('/')[2]} email={email} signIn={()=>setAuth(true)}/>}
 {page==='compare-facilities'&&<Compare areas={areas} mode={mode}/>}
 {page==='insights'&&<InsightsPage mode={mode}/>}
 {page==='about'&&<About/>}
 {!['','explore','area','compare-facilities','insights','about','reports',...Object.keys(intelPages)].includes(page)&&<div className="shell section"><Empty>Page not found. <a href="#/">Go home</a>.</Empty></div>}
 </main></div></StudyProvider>
 <footer><div className="shell foot"><div><a href="#/" className="brand"><span className="logo">◈</span><strong>Urban<span>Lens</span></strong></a><p>See beyond the streets. Understand your city.</p></div><div><b>Bengaluru, Karnataka</b><p>SDG 11 · Sustainable Cities and Communities</p></div><a href="#/about">Data & methodology ↗</a></div></footer>
 {auth&&<Auth email={email} onClose={()=>setAuth(false)} onEmail={setEmail}/>}
 </>
}
function Home({areas,go}:{areas:Area[];go:(id:string)=>void}){
 return <>
 <div className="hero"><div className="shell hero-grid"><div className="hero-copy">
 <Kicker>BENGALURU URBAN INTELLIGENCE</Kicker>
 <h1>Understand Your City<br/>{' '}Beyond the <em>Map.</em></h1>
 <p>Explore Bengaluru’s neighbourhoods with named amenities, civic records and plot-level checks before you shortlist a home.</p>
 <Search areas={areas} onChoose={a=>go(a.id)}/>
 <div className="examples"><small>POPULAR</small>{featured.map(n=><button key={n} disabled={!areas.some(a=>a.name===n)} onClick={()=>go(areas.find(a=>a.name===n)!.id)}>{n}</button>)}</div>
 <a className="primary" href="#/explore">Explore Bengaluru <span>→</span></a>
 </div><div className="hero-visual">
 <div className="map-title"><div><small>01 / CITY ATLAS</small><strong>Bengaluru</strong></div><span>12.97° N<br/>77.59° E</span></div>
 <div className="map-deck"><GeoMap areas={areas.filter(a=>!a.id.startsWith("osm-")&&!a.id.startsWith("ward-")).slice(0,45)} onArea={go} compact/></div>
 <div className="atlas-bottom"><span><i/> CLICK A LOCALITY TO EXPLORE</span><span>KA · IND</span></div>
 </div></div></div>
 <div className="stat-band"><div className="shell stat-grid"><Metric title="LOCALITIES" value={areas.length?String(areas.length):'—'} note="Mapped localities, wards and custom points"/><Metric title="GBA WARDS" value="369" note="Across five city corporations"/><Metric title="RATING SCALE" value="0–10" note="Explainable, reproducible, risk-adjusted"/><Metric title="GRID" value="1 km" note="~700 analysed cells across GBA"/></div></div>
 <div className="shell section"><Kicker>THE URBAN TOOLKIT</Kicker><h2 className="page-h2">A clearer picture of Bengaluru</h2><div className="cards three">
 { [['01','Rate a location out of 10','Residential and commercial suitability with reasons, risk caps and data confidence.','/residential'],['02','Find opportunities','Business categories that suit a site, and market-gap cells across the city grid.','/opportunities'],['03','Let the city answer','Set your priorities and the Smart Site Selector ranks every 1 km cell.','/site-selector']].map(([i,t,d,p])=><a className="feature" key={i} href={href(p)}><span className="tile-num">{i}</span><h3>{t}</h3><p>{d}</p><b>Open tool ↗</b></a>)}
 </div></div>
 </>
}
function Explore({areas,go,reload,loading,initialQuery}:{areas:Area[];go:(id:string)=>void;reload:()=>void;loading:boolean;initialQuery:string}){
 const [r,setR]=useState('All areas'),[q,setQ]=useState(initialQuery),[limit,setLimit]=useState(36),[matches,setMatches]=useState<{name:string;address:string;lat:number;lon:number}[]>([]),[custom,setCustom]=useState(false),[pick,setPick]=useState<[number,number]>(),[err,setErr]=useState(''),[busy,setBusy]=useState(false)
 const list=areas.filter(a=>(r==='All areas'||(r==='GBA wards'?a.id.startsWith('ward-'):a.region===r))&&(a.name+' '+a.aliases).toLowerCase().includes(q.trim().toLowerCase()))
 const visible=list.slice(0,limit)
 const lookup=async()=>{
   setBusy(true);setErr('');setMatches([])
   try{const found=await api<typeof matches>('/lookup?q='+encodeURIComponent(q.trim()));setMatches(found);if(!found.length)setErr('No matching places. Try an alternate spelling or add a study point.')}
   catch(error){setErr((error as Error).message)}finally{setBusy(false)}
 }
 const openMatch=async(match:typeof matches[number])=>{
   setBusy(true)
   try{const a=await api<Area>('/areas','POST',{name:match.name,lat:match.lat,lon:match.lon});reload();go(a.id)}
   catch(error){setErr((error as Error).message)}finally{setBusy(false)}
 }
 return <div className="shell section"><Kicker>CITY ATLAS</Kicker><h1 className="page-title">Explore Areas</h1><p className="lead">Browse Bengaluru’s neighbourhoods by region or choose a marker to open its area report.</p>
 <div className="toolbar"><input aria-label="Filter localities" placeholder="Filter by locality…" value={q} onChange={e=>{setQ(e.target.value);setLimit(36);setMatches([]);setErr('')}} onKeyDown={e=>{if(e.key==='Enter'&&q.trim().length>=3&&!busy)lookup()}}/><button className="secondary" disabled={busy||q.trim().length<3} onClick={lookup}>Search OpenStreetMap</button><button className="secondary" onClick={()=>{setCustom(!custom);setErr('')}}>{custom?'Close form':'+ Add study area'}</button></div>
 <div className="chips">{[...regions,'GBA wards','Mapped localities'].filter(x=>x!=='Custom'||areas.some(a=>a.region===x)).map(x=><button className={x===r?'selected':''} key={x} onClick={()=>{setR(x);setLimit(36)}}>{x}</button>)}</div>
 {custom&&<form className="panel custom" onSubmit={async e=>{e.preventDefault();const f=new FormData(e.currentTarget);setErr('');setBusy(true);try{const a=await api<Area>('/areas','POST',{name:f.get('name'),lat:Number(f.get('lat')),lon:Number(f.get('lon'))});reload();go(a.id)}catch(e){setErr((e as Error).message)}finally{setBusy(false)}}}>
 <h2>Add a study centre</h2><p className="muted">Click the map or enter coordinates for a Bengaluru layout. Its study radius will be 1.5 km.</p>
 <div className="toolbar"><input name="name" aria-label="Locality name" placeholder="Locality name" required maxLength={85}/><input key={'y'+pick?.[0]} name="lat" aria-label="Latitude" placeholder="Latitude" type="number" step="any" required defaultValue={pick?.[0].toFixed(6)}/><input key={'x'+pick?.[1]} name="lon" aria-label="Longitude" placeholder="Longitude" type="number" step="any" required defaultValue={pick?.[1].toFixed(6)}/><button className="primary" disabled={busy}>Add locality</button></div>{err&&<Alert>{err}</Alert>}</form>}
 {err&&!custom&&<Alert>{err}</Alert>}
 {matches.length>0&&<Section title="OpenStreetMap results"><div className="lookup-list">{matches.map(match=><button className="secondary" disabled={busy} key={match.lat+','+match.lon} onClick={()=>openMatch(match)}><b>{match.name}</b><small>{match.address}</small></button>)}</div></Section>}
 <GeoMap areas={visible.slice(0,60)} onArea={custom?undefined:go} onPick={custom?(y,x)=>setPick([y,x]):undefined} pick={custom?pick:undefined}/>
 <div className="result-head"><h2>{r==='All areas'?'Neighbourhoods':r+' Bengaluru'}</h2><span>{loading?'Loading…':list.length+' localities'}</span></div>
 {list.length?<div className="cards three">{visible.map(a=><a className="area-card" key={a.id} href={href('/area/'+a.id)}><small>{a.region.toUpperCase()} / BENGALURU</small><h3>{a.name}<span>↗</span></h3><p>{a.lat.toFixed(4)}° N · {a.lon.toFixed(4)}° E</p></a>)}</div>:<Empty>{loading?'Loading localities…':'No catalog matches. Search OpenStreetMap or add a study point.'}</Empty>}
 {list.length>limit&&<button className="secondary more" onClick={()=>setLimit(v=>v+36)}>Show more · {list.length-limit} remaining</button>}
 </div>
}
const indicators:{name:string;unit?:string;get:(d:Detail)=>number|null|undefined}[]=[
 {name:'Healthcare',get:d=>d.counts.Healthcare},{name:'Education',get:d=>d.counts.Education},{name:'Parks & play',get:d=>d.counts['Parks & play']},{name:'Bus stops',get:d=>d.counts['Bus stops']},{name:'Metro stations',get:d=>d.counts.Metro},
 {name:'Nearest metro',unit:' m',get:d=>d.infrastructure.metro},{name:'Road density',unit:' km/km²',get:d=>d.infrastructure.road_density},{name:'Water bodies',get:d=>d.environment.water},
 {name:'Unverified user reports',get:d=>d.issues.length},{name:'Published flood points within 1.5 km',get:d=>d.civic.flood_total?d.civic.flood.filter(p=>p.metres<=1500).length:null},{name:'Nearest mapped storm drain',unit:' m',get:d=>d.civic.drains[0]?.metres},{name:'Nearest mapped BWSSB water line',unit:' m',get:d=>d.civic.water[0]?.metres}]
function Compare({areas,mode}:{areas:Area[];mode:Mode}){
 const [ids,setIds]=useState(['whitefield','jayanagar','hsr-layout','']),[results,setResults]=useState<Detail[]>([]),[error,setError]=useState(''),[busy,setBusy]=useState(false)
 const chart=useMemo(()=>indicators.slice(0,5).map(x=>Object.assign({name:x.name},Object.fromEntries(results.map(d=>[d.area.name,x.get(d)])))),[results])
 return <div className="shell section"><Kicker>NEIGHBOURHOOD BENCHMARKS</Kicker><h1 className="page-title">Compare Localities</h1><p className="lead">Put up to four neighbourhoods side by side using the same study radius and data source.</p>
 <form className="panel" onSubmit={async e=>{e.preventDefault();setBusy(true);setError('');setResults([]);try{setResults(await api<Detail[]>('/compare?mode='+mode+'&ids='+encodeURIComponent(ids.filter(Boolean).join(','))))}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}>
 <div className="toolbar spread"><h2>Choose localities</h2></div>
 <div className="compare-inputs">{ids.map((id,j)=><label key={j}>Locality {j+1}{j>1?' (optional)':''}<select value={id} onChange={e=>setIds(ids.map((x,k)=>k===j?e.target.value:x))} required={j<2}><option value="">Choose a locality</option>{areas.filter(a=>a.id===id||!ids.includes(a.id)).map(a=><option key={a.id} value={a.id}>{a.name}</option>)}</select></label>)}</div>
 <button className="primary" disabled={busy||areas.length<2}>{busy?'Comparing…':'Compare localities →'}</button>{error&&<Alert>{error}</Alert>}</form>
 {results.length>0&&<>
 <div className={'source '+(mode==='demo'?'demo':'')}><div><b>{'OpenStreetMap snapshot comparison'}</b><span>{'Counts include named mapped features. Refresh each locality before comparing road metrics.'}</span></div></div>
 <div className="compare-grid"><Section title="Study areas"><GeoMap areas={results.map(d=>d.area)} details={results} compact/></Section>
 <Section title="Mapped facility counts">{results.some(d=>d.available)?<div className="chart"><ResponsiveContainer width="100%" height={310}><BarChart data={chart}><CartesianGrid stroke="#e6eeea" vertical={false}/><XAxis dataKey="name" tick={{fontSize:10}}/><YAxis allowDecimals={false} width={35}/><Tooltip/><Legend/>{results.map((d,j)=><Bar key={d.area.id} dataKey={d.area.name} fill={regionColors[j]} radius={[3,3,0,0]}/>)}</BarChart></ResponsiveContainer></div>:<Empty>No snapshots for the selected localities.</Empty>}</Section></div>
 <Section title="Comparison table"><div className="table-wrap"><table><thead><tr><th>Indicator</th>{results.map(d=><th key={d.area.id}><a href={href('/area/'+d.area.id)}>{d.area.name} ↗</a></th>)}</tr></thead><tbody>{indicators.map(x=><tr key={x.name}><th>{x.name}</th>{results.map(d=><td key={d.area.id}>{show(x.get(d),x.unit)}</td>)}</tr>)}</tbody></table></div></Section>
 <Section title="What stands out" sub="Comparisons use the selected areas with available counts."><div className="cards three">{results.map(d=>{
  const peers=results.filter(x=>x.area.id!==d.area.id&&x.available)
  const names=indicators.slice(0,5)
  const ahead=names.filter(x=>peers.length&&peers.every(p=>(x.get(d)??-1)>(x.get(p)??-1))).map(x=>x.name.toLowerCase())
  const behind=names.filter(x=>peers.length&&peers.every(p=>(x.get(d)??-1)<(x.get(p)??-1))).map(x=>x.name.toLowerCase())
  return <article className="takeaway" key={d.area.id}><h3>{d.area.name}</h3><p>{!d.available?'No snapshot available.':!peers.length?'No other selected locality has comparable counts.':(ahead.length?'Leads on '+ahead.join(', ')+'. ':'No outright lead on these counts. ')+(behind.length?'Trails on '+behind.join(', ')+'.':'')}</p></article>
 })}</div></Section>
 </>}
 </div>
}
function InsightsPage({mode}:{mode:Mode}){
 const {data,error,loading}=useLoad<Insights>('/insights?mode='+mode)
 return <div className="shell section"><div className="toolbar spread"><Kicker>URBAN OBSERVATORY</Kicker></div><h1 className="page-title">Urban Insights</h1><p className="lead">Screen for neighbourhoods worth a closer look. Rankings cover only localities with data in the selected mode.</p>
 <div className={'source '+(mode==='demo'?'demo':'')}><div><b>{'Bengaluru ward coverage'}</b><span>{data?data.available+' of '+data.total+' localities have data in this mode. ':''}{'Each ward is represented by its study point. Facility counts reflect mapped features.'}</span></div></div>
 {error&&<Alert>{error}</Alert>}{loading&&<Empty>Building city insights…</Empty>}
 <div className="cards three">{data?.items.map((item,j)=><Section key={item.title} title={item.title} sub={j===4?'Most published flood points within 1.5 km':'Lowest available counts or density'}>{item.areas.length?<ol className="rank">{item.areas.map(a=><li key={a.id}><a href={href('/area/'+a.id)}>{a.name}</a><b>{show(a.value,j===4?'/100':j===3?' km/km²':'')}</b></li>)}</ol>:<Empty>No data available for this indicator.</Empty>}</Section>)}</div>
 </div>
}
function About(){return <div className="shell section"><Kicker>ABOUT &amp; METHODOLOGY</Kicker><h1 className="page-title">Bengaluru urban intelligence, built for transparency.</h1><p className="lead">UrbanLens combines multi-source open civic datasets, real road-network routing, deterministic suitability &amp; risk scoring, and Spatial Block CV machine learning to support residential, commercial, and planning decisions across Bengaluru.</p>
 <div className="cards two">
  <Section title="1. Multi-Scale Spatial Architecture"><p>Evaluates any Bengaluru coordinate across <b>500 m, 1 km, and 1.5 km</b> catchments alongside a city-wide <b>714-cell 1 km² UTM (EPSG:32643)</b> grid spanning all <b>369 Greater Bengaluru Authority (GBA) wards</b>. Accessibility routes for walking, driving, and cycling are computed over OpenStreetMap road networks via <b>Valhalla &amp; OSRM</b> with persistent SQLite caching and explicit straight-line fallback when offline.</p></Section>
  <Section title="2. Multi-Source Civic &amp; Satellite Data"><p>Integrates bundled <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> features (<b>25,694</b> named POIs across 22 categories), <b>Copernicus GHS-POP 2025</b> (100 m gridded residential population, ~13.4M inside GBA) paired with <b>Census 2011</b> (literacy and matched-footprint 2011–2025 growth), <b>Copernicus GLO-30 DEM (30 m)</b> elevation and slope, <b>BBMP/KSRSAC</b> flood points and storm drains, <b>BWSSB</b> supply lines, and <b>CPCB/KSPCB</b> AQI stations.</p></Section>
  <Section title="3. Deterministic Scoring, Risk Caps &amp; Sensitivity"><p>Computes 0–10 weighted ratings for <b>Residential (8 parameters)</b> and <b>Commercial (12 business categories)</b> sites. Missing indicators are excluded via weight renormalisation—never imputed as zero. Hard <b>Risk Caps (4.0 / 6.0 / 8.5)</b> prevent strong amenities from masking severe flood or drainage hazards, paired with a separate <b>Data Confidence</b> score and <b>±10% weight sensitivity analysis</b>.</p></Section>
  <Section title="4. Hybrid Machine Learning &amp; SHAP Explainability"><p>Five ML models provide exploratory context strictly separate from deterministic ratings:<br/><b>Unsupervised:</b> <code>PCA + KMeans</code> (4 urban archetypes, silhouette <code>0.3687</code>), <code>IsolationForest</code> (36 anomalous cells), and cosine <code>NearestNeighbors</code> peer similarity.<br/><b>Supervised (5-Fold Spatial Block CV + TreeSHAP):</b> <code>XGBoost</code> <b>Flood Susceptibility</b> (ROC-AUC <code>0.7656</code>, PR-AUC <code>0.9384</code>) and <code>LightGBM</code> <b>Commercial Market-Gap</b> across 9 trained OSM targets covering all 12 business categories (log <i>R</i>² up to <code>0.8270</code>).</p></Section>
  <Section title="5. Transparency, Verification &amp; UrbanLens AI"><p>Strictly separates <i>observed civic evidence</i>, <i>modelled susceptibility/estimates</i>, and <i>manual legal verification</i>—with direct due-diligence links to Bhoomi, RERA Karnataka, BDA, e-Aasthi, and BWSSB. Includes the fact-grounded <b>UrbanLens AI</b> assistant and downloadable PDF/CSV reports with full Kannada font support.</p></Section>
  <Section title="6. SDG 11 &amp; Urban Planning Impact"><p>Designed around <b>UN SDG 11 (Sustainable Cities and Communities)</b> to make neighbourhood infrastructure access, flood exposure, and commercial supply gaps transparent, reproducible, and accessible for Bengaluru residents, researchers, small businesses, and urban planners.</p></Section>
 </div></div>}
function Auth({email,onClose,onEmail}:{email:string;onClose:()=>void;onEmail:(s:string)=>void}){
 const [action,setAction]=useState('login'),[error,setError]=useState(''),[busy,setBusy]=useState(false)
 useEffect(()=>{const k=(e:KeyboardEvent)=>{if(e.key==='Escape')onClose()};window.addEventListener('keydown',k);return()=>window.removeEventListener('keydown',k)},[])
 return <div className="modal-back" onClick={onClose}><section className="modal" role="dialog" aria-modal="true" aria-labelledby="account-title" onClick={e=>e.stopPropagation()}><button className="close" onClick={onClose} aria-label="Close account dialog">×</button><Kicker>URBANLENS ACCOUNT</Kicker><h2 id="account-title">{email?'Your account':action==='login'?'Welcome back':'Create an account'}</h2>
 {email?<><p>{email}</p><button className="secondary" onClick={async()=>{try{await api('/logout','POST');onEmail('');onClose()}catch(e){setError((e as Error).message)}}}>Sign out</button></>:<form className="stack" onSubmit={async e=>{e.preventDefault();setError('');setBusy(true);const f=new FormData(e.currentTarget);try{const d=await api<{email:string}>('/account/'+action,'POST',{email:f.get('email'),password:f.get('password')});onEmail(d.email);onClose()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}}><p className="muted">Accounts are stored on this UrbanLens installation.</p><label>Email<input name="email" autoFocus type="email" maxLength={254} required/></label><label>Password<input name="password" type="password" minLength={8} maxLength={128} required autoComplete={action==='login'?'current-password':'new-password'}/></label><button className="primary" disabled={busy}>{action==='login'?'Sign in':'Create account'}</button><button type="button" className="text-btn" onClick={()=>{setAction(action==='login'?'signup':'login');setError('')}}>{action==='login'?'Create a local account':'Already have an account? Sign in'}</button></form>}{error&&<Alert>{error}</Alert>}</section></div>
}
createRoot(document.getElementById('root')!).render(<App/>)
