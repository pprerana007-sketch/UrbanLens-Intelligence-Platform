import {useEffect,useRef,useState} from 'react'
import {GeoMap,MapRoute} from './Map'
import {Area,Detail,NearestAccessResponse,Point,RouteResponse,RoutingMode,api,fetchNearestAccess,fetchRoute,issueTypes,shortDate,show} from './model'

const tabs = ['Buyer brief','Facilities','Flood & drainage','Utilities & air','Plot checklist','Community reports']
const priority = ['Healthcare','Education','Metro','Bus stops','Groceries','Parks & play','Pharmacies','Rail stations','Employment hubs','Waste and sewage','Water bodies']
const money = new Intl.NumberFormat('en-IN',{maximumFractionDigits:0,style:'currency',currency:'INR'})
function mapUrl(lat:number,lon:number) {return 'https://www.openstreetmap.org/?mlat='+lat+'&mlon='+lon+'#map=18/'+lat+'/'+lon}
function distanceText(m?:number){return m==null?'Unavailable':m<1000?show(m,' m'):show(m/1000,' km')}
function Facility({point,onSelect}:{point:Point;onSelect:()=>void}){
 const [near,setNear]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false)
 const lookup=async()=>{
   setBusy(true);setError('')
   try {const d=await api<{address:string|null}>('/near-address?lat='+point.lat+'&lon='+point.lon);setNear(d.address||'No nearby address returned.')}
   catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 return <article className="directory-row">
   <div><small>{point.category}</small><h3>{point.name}</h3>
   <p>{point.address||('Mapped pin · '+point.lat.toFixed(5)+'° N, '+point.lon.toFixed(5)+'° E')}</p>
   {point.phone&&<p>Phone {point.phone}</p>}{point.hours&&<p>Hours listed by OSM · {point.hours}</p>}
   {near&&<p className="near-address"><b>Nearby address from OpenStreetMap</b> {near}</p>}
   {error&&<p role="alert" className="fine">{error}</p>}
   <div className="facility-actions"><button onClick={onSelect}>Show on map</button><a href={mapUrl(point.lat,point.lon)} target="_blank" rel="noreferrer">Open mapped location ↗</a>
   {!point.street&&!near&&<button disabled={busy} onClick={lookup}>{busy?'Looking up…':'Find nearby address'}</button>}</div></div>
   <b className="distance">{distanceText(point.metres)}</b>
 </article>
}
function MoneyWorksheet(){
 const [amounts,setAmounts]=useState({price:'',registration:'',works:'',monthly:''})
 const value=(key:keyof typeof amounts)=>Number(amounts[key])||0
 const first=value('price')+value('registration')+value('works')+value('monthly')*12
 return <section className="panel"><h2>First-year cost worksheet</h2><p className="sub">Enter your quoted amounts in rupees. Include the official registration and duty estimate for this property.</p>
 <div className="worksheet">{Object.entries({price:'Agreed purchase price',registration:'Duty, registration and legal costs',works:'Immediate works and connections',monthly:'Monthly maintenance and utilities'}).map(([key,label])=><label key={key}>{label}<input type="number" min="0" step="1" inputMode="numeric" placeholder="0" value={amounts[key as keyof typeof amounts]} onChange={e=>setAmounts({...amounts,[key]:e.target.value})}/></label>)}</div>
 <p className="worksheet-result"><span>Estimated first-year cash cost</span><strong>{money.format(first)}</strong></p></section>
}
type Destination = {name:string;address:string;lat:number;lon:number}
function Commute({area}:{area:Area}){
 const [query,setQuery]=useState(''),[matches,setMatches]=useState<Destination[]>([])
 const [destination,setDestination]=useState<Destination>(),[busy,setBusy]=useState(false),[status,setStatus]=useState('')
 const rad=(degrees:number)=>degrees*Math.PI/180
 function km(p:Destination){
   const a=Math.sin(rad(p.lat-area.lat)/2)**2+
     Math.cos(rad(area.lat))*Math.cos(rad(p.lat))*Math.sin(rad(p.lon-area.lon)/2)**2
   return 12742*Math.asin(Math.min(1,Math.sqrt(a)))
 }
 return <section className="panel"><h2>Test your commute</h2><p className="sub">Look up an office, school or other destination and open directions from this study point.</p>
 <form className="toolbar" onSubmit={async e=>{
   e.preventDefault();setBusy(true);setStatus('');setMatches([]);setDestination(undefined)
   try{const items=await api<Destination[]>('/lookup?q='+encodeURIComponent(query.trim()));setMatches(items);if(!items.length)setStatus('No matches. Try the destination name and locality.')}
   catch(err){setStatus((err as Error).message)}finally{setBusy(false)}
 }}><input aria-label="Commute destination" placeholder="Office, school or station" required minLength={3} maxLength={120} value={query} onChange={e=>setQuery(e.target.value)}/><button className="secondary" disabled={busy||query.trim().length<3}>{busy?'Searching…':'Find destination'}</button></form>
 {status&&<p className="fine" role="status">{status}</p>}
 {matches.length>0&&<div className="lookup-list more">{matches.map(p=><button className="secondary" key={p.lat+','+p.lon} onClick={()=>{setDestination(p);setMatches([])}}><b>{p.name}</b><small>{p.address}</small></button>)}</div>}
 {destination&&<div className="check-row"><b>{destination.name} · {show(km(destination),' km')} straight line</b><p>{destination.address}</p>
 {['driving','transit','walking'].map(mode=><a key={mode} target="_blank" rel="noreferrer" href={'https://www.google.com/maps/dir/?api=1&origin='+area.lat+','+area.lon+'&destination='+destination.lat+','+destination.lon+'&travelmode='+mode}>{mode[0].toUpperCase()+mode.slice(1)} directions ↗</a>)}</div>}</section>
}
export function BuyerDashboard({id,email,signIn}:{id:string;email:string;signIn:()=>void}){
 const path='/areas/'+encodeURIComponent(id)
 const [d,setD]=useState<Detail>(),[tab,setTab]=useState(tabs[0]),[category,setCategory]=useState('All categories')
 const [q,setQ]=useState(''),[limit,setLimit]=useState(18),[filterM,setFilterM]=useState(1500)
 const [error,setError]=useState(''),[busy,setBusy]=useState(false),[message,setMessage]=useState('')
 const [focused,setFocused]=useState<Point>(),[pick,setPick]=useState<[number,number]>()
 const [showWater,setShowWater]=useState(false)
 const [plotMode,setPlotMode]=useState(false),[showFlood,setShowFlood]=useState(true),[showDrains,setShowDrains]=useState(false)
 const [routeMode,setRouteMode]=useState<RoutingMode>('walk')
 const [activeRoute,setActiveRoute]=useState<RouteResponse|null>(null)
 const [nearestAccess,setNearestAccess]=useState<NearestAccessResponse|null>(null)
 const [routeBusy,setRouteBusy]=useState(false),[routeErr,setRouteErr]=useState('')
 const routeAbort=useRef<AbortController|null>(null)
 const [checked,setChecked]=useState<string[]>(()=>{try{return JSON.parse(localStorage.getItem('urbanlens-check-'+id)||'[]')}catch{return []}})
 useEffect(()=>{let active=true;api<Detail>(path).then(result=>{if(active)setD(result)}).catch(e=>{if(active)setError(e.message)});return()=>{active=false}},[path])
 useEffect(()=>()=>{routeAbort.current?.abort()},[])
 if(!d)return <div className="shell section"><a href="#/explore">← Explore Areas</a><div className={error?'alert':'empty'} role="status">{error||'Loading public datasets…'}</div></div>
 const {area,civic}=d
 const filtered=d.points.filter(p=>(category==='All categories'||p.category===category)&&(p.metres??0)<=filterM&&
   (p.name+' '+(p.address||'')).toLowerCase().includes(q.trim().toLowerCase()))
 const floodClose=civic.flood.filter(p=>p.metres<=1500)
 const refresh=async()=>{
   setBusy(true);setError('')
   try{setD(await api<Detail>(path+'/refresh','POST'));setMessage('OpenStreetMap snapshot is up to date.')}
   catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 function loadRouteTo(point:Point,mode:RoutingMode){
   routeAbort.current?.abort()
   const ac=new AbortController();routeAbort.current=ac
   setRouteBusy(true);setRouteErr('');setNearestAccess(null)
   fetchRoute(area.lat,area.lon,point.lat,point.lon,mode,ac.signal)
    .then(r=>{if(!ac.signal.aborted)setActiveRoute(r)})
    .catch(e=>{if(!ac.signal.aborted&&(e as Error)?.name!=='AbortError')setRouteErr((e as Error).message)})
    .finally(()=>{if(!ac.signal.aborted)setRouteBusy(false)})
 }
 function loadNearestRoutes(mode:RoutingMode){
   routeAbort.current?.abort()
   const ac=new AbortController();routeAbort.current=ac
   setRouteBusy(true);setRouteErr('');setActiveRoute(null)
   fetchNearestAccess(area.lat,area.lon,mode,undefined,ac.signal)
    .then(r=>{if(!ac.signal.aborted)setNearestAccess(r)})
    .catch(e=>{if(!ac.signal.aborted&&(e as Error)?.name!=='AbortError')setRouteErr((e as Error).message)})
    .finally(()=>{if(!ac.signal.aborted)setRouteBusy(false)})
 }
 function changeTab(next:string){
   setTab(next);setPick(undefined);setFocused(undefined);setPlotMode(false);setMessage('')
   setActiveRoute(null);setNearestAccess(null)
   if(next==='Flood & drainage'){setShowFlood(true);setShowDrains(true)}
   if(next==='Utilities & air')setShowWater(true)
 }
 function showFacility(point:Point){
   setFocused(point)
   loadRouteTo(point,routeMode)
   document.getElementById('study-map')?.scrollIntoView({block:'nearest',behavior:'smooth'})
 }
 function changeRouteMode(next:RoutingMode){
   setRouteMode(next)
   if(focused)loadRouteTo(focused,next)
   else if(nearestAccess)loadNearestRoutes(next)
 }
 const mapRoutes:MapRoute[]=activeRoute?[
   {coordinates:activeRoute.coordinates,color:activeRoute.is_fallback?'#c67d23':'#0a684f',dashed:activeRoute.is_fallback,
    label:`${focused?.name||'Facility'} · ${activeRoute.is_fallback?`Straight-line ${distanceText(activeRoute.straight_line_distance_m)}`:`${distanceText(activeRoute.road_distance_m??undefined)} (${activeRoute.travel_time_min} min ${activeRoute.mode})`}`}
 ]:nearestAccess?nearestAccess.facilities.filter(f=>f.found&&f.coordinates.length>=2).map((f,idx)=>({
   coordinates:f.coordinates,color:f.is_fallback?'#c67d23':['#0a684f','#247fac','#725aa4','#b36a28','#934d78','#445575'][idx%6],dashed:f.is_fallback,
   label:`${f.label}: ${f.name} · ${f.is_fallback?`Straight-line ${distanceText(f.straight_line_distance_m??undefined)}`:`${distanceText(f.road_distance_m??undefined)} (${f.travel_time_min} min)`}`
 })):[]
 const routePoints:Point[]=nearestAccess?nearestAccess.facilities.filter(f=>f.found&&f.lat!=null&&f.lon!=null).map(f=>({
   name:f.name||f.label,category:f.category,lat:f.lat!,lon:f.lon!,address:f.address,metres:f.road_distance_m??f.straight_line_distance_m??undefined
 })):[]
 return <div className="shell section">
 <a href="#/explore" className="back">← Explore Areas</a>
 <div className="dashboard-head"><div><p className="kicker">BENGALURU / HOME BUYER BRIEF</p><h1 className="page-title">{area.name}</h1>
 <p className="lead">{civic.ward?civic.ward.corporation+' corporation · Ward '+civic.ward.number+' · '+civic.ward.name:'Bengaluru study point'} · {area.lat.toFixed(5)}° N, {area.lon.toFixed(5)}° E</p></div>
 <div className="toolbar"><a className="secondary" href={'/api'+path+'/facilities.csv'}>↓ Facilities CSV</a><a className="primary" href={'/api'+path+'/report.pdf'}>↓ Buyer report PDF</a></div></div>
 <div className="source"><div><b>{d.source}</b><span>{d.source_date?'OSM snapshot '+shortDate(d.source_date)+' · ':''}Named places within 1.5 km of this point. Distances are straight line.</span></div>
 <button className="secondary" disabled={busy} onClick={refresh}>{busy?'Fetching…':'Refresh from OpenStreetMap'}</button></div>
 {error&&<p role="alert" className="alert">{error}</p>}{message&&<p role="status" className="fine">{message}</p>}
 <div className="buyer-stats">
 {[[d.available?show(d.points.length):'—','Named places'],[distanceText(d.infrastructure.metro??undefined),'Nearest metro within 5 km'],[civic.flood_total?show(floodClose.length):'—','Published flood points within 1.5 km'],[distanceText(civic.drains[0]?.metres),'Nearest mapped storm drain']].map(([value,label])=><div className="panel" key={label}><small>{label}</small><strong>{value}</strong></div>)}
 </div>
 <div className="tabs buyer-tabs" aria-label="Buyer dashboard">{tabs.map(t=><button key={t} className={tab===t?'active':''} onClick={()=>changeTab(t)}>{t}</button>)}</div>
 <div className="dash-grid buyer-grid">
 <aside className="dash-map" id="study-map"><section className="panel map-panel">
 <div className="toolbar spread"><h2>Study map</h2><button className="secondary" onClick={()=>{setPlotMode(!plotMode);setPick(undefined)}}>{plotMode?'Cancel pin':'Assess a plot pin'}</button></div>
 {plotMode&&<p className="fine">Click the map or enter the plot coordinates. The report will recalculate around that point.</p>}
 <div className="checks"><label><input type="checkbox" checked={showFlood} onChange={e=>setShowFlood(e.target.checked)}/>Published flood points</label><label><input type="checkbox" checked={showDrains} onChange={e=>setShowDrains(e.target.checked)}/>Storm drains</label><label><input type="checkbox" checked={showWater} onChange={e=>setShowWater(e.target.checked)}/>BWSSB water lines</label></div>
 <div className="route-controls">
  <div className="seg route-mode-seg" role="group" aria-label="Road routing mode">
   {([['walk','Walk'],['drive','Drive'],['bicycle','Cycle']] as [RoutingMode,string][]).map(([m,lbl])=><button key={m} type="button" className={routeMode===m?'on':''} aria-pressed={routeMode===m} disabled={routeBusy} onClick={()=>changeRouteMode(m)}>{lbl}</button>)}
  </div>
  <button type="button" className="secondary" disabled={routeBusy} onClick={()=>loadNearestRoutes(routeMode)}>{routeBusy?'Routing…':'Nearest access routes'}</button>
  {(activeRoute||nearestAccess)&&<button type="button" className="text-btn" onClick={()=>{setActiveRoute(null);setNearestAccess(null);setFocused(undefined)}}>Clear route</button>}
 </div>
 {routeErr&&<p role="alert" className="fine">{routeErr}</p>}
 {(activeRoute||nearestAccess)&&<div className="route-status-bar">
  <span className={'route-badge '+((activeRoute?.is_fallback||nearestAccess?.is_fallback)?'route-badge-fallback':'route-badge-network')} role="status">
   <i className="ml-swatch" style={{background:(activeRoute?.is_fallback||nearestAccess?.is_fallback)?'#c67d23':'#0f7b58'}} aria-hidden="true"/>
   {(activeRoute?.is_fallback||nearestAccess?.is_fallback)?'Straight-Line Fallback (Offline)':'Road Network (OSM/Valhalla)'}
  </span>
  {activeRoute&&<span className="fine">{activeRoute.is_fallback?`Straight-line ${distanceText(activeRoute.straight_line_distance_m)} · offline fallback (no travel time)`:`${distanceText(activeRoute.road_distance_m??undefined)} road · ${activeRoute.travel_time_min} min (${activeRoute.mode})${activeRoute.cached?' · cached':''}`}</span>}
  {nearestAccess&&<span className="fine">{nearestAccess.facilities.filter(f=>f.found).length} nearest facilities routed ({nearestAccess.mode})</span>}
 </div>}
 <GeoMap areas={[area]} details={[d]} points={nearestAccess?routePoints:tab==='Facilities'?filtered:tab==='Buyer brief'?d.points.filter(p=>priority.includes(p.category)).slice(0,35):[]}
  flood={showFlood?civic.flood:[]} drains={[...(showDrains?civic.drains:[]),...(showWater?civic.water:[])]} routes={mapRoutes} issues={tab==='Community reports'?d.issues:[]} focused={focused}
  onPointSelect={p=>showFacility(p)} pick={pick} onPick={plotMode||(tab==='Community reports'&&!!email)?(lat,lon)=>setPick([lat,lon]):undefined}/>
 <p className="fine">Dashed circle shows the study radius. Orange points identify published flood and low-lying locations. Blue lines show drains. Teal lines show the BWSSB water network.</p>
 {plotMode&&<form className="stack plot-form" onSubmit={async ev=>{
   ev.preventDefault();const f=new FormData(ev.currentTarget);setBusy(true);setError('')
   try{const next=await api<Area>('/areas','POST',{name:f.get('name'),lat:Number(f.get('lat')),lon:Number(f.get('lon'))});location.hash='/area/'+next.id}
   catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }}>
 <label>Study point name<input name="name" maxLength={85} required defaultValue={(area.name+' plot').slice(0,85)}/></label>
 <div className="worksheet"><label>Latitude<input name="lat" key={'lat'+pick?.[0]} defaultValue={pick?.[0].toFixed(6)} type="number" step="any" required/></label>
 <label>Longitude<input name="lon" key={'lon'+pick?.[1]} defaultValue={pick?.[1].toFixed(6)} type="number" step="any" required/></label></div>
 <button className="primary" disabled={busy}>Open plot brief →</button></form>}
 </section></aside>
 <div className="dash-detail">
 {tab==='Buyer brief'&&<>
 <section className="panel"><h2>Everyday access</h2><p className="sub">Closest named places inside 1.5 km, with essential services and transit searched up to 5 km.</p>
 <div className="nearest-list">{priority.map(cat=>{
   const point=d.points.find(p=>p.category===cat)||d.access[cat]
   return <div key={cat}><small>{cat}</small>{point?<><button onClick={()=>showFacility(point)}>{point.name}</button><span>{distanceText(point.metres)}</span>{point.address&&<p>{point.address}</p>}</>:<span>No named place in the search radius</span>}</div>
 })}</div><button className="secondary more" onClick={()=>changeTab('Facilities')}>Browse the full facility directory →</button></section>
 <section className="panel"><h2>Access and local conditions</h2><dl>
 <dt>Mapped road length</dt><dd>{d.infrastructure.road_km==null?'Refresh OpenStreetMap to retrieve road geometry':show(d.infrastructure.road_km,' km')}</dd>
 <dt>Named parks and water bodies</dt><dd>{show(d.counts['Parks & play'])} parks / play areas · {show(d.counts['Water bodies'])} water bodies</dd>
 <dt>Nearest published flood point</dt><dd>{civic.flood[0]?civic.flood[0].name+' · '+distanceText(civic.flood[0].metres):'No published match within 3 km'}</dd>
 <dt>Ward and corporation</dt><dd>{civic.ward?<a href={civic.ward.url} target="_blank" rel="noreferrer">{civic.ward.name}, {civic.ward.corporation} ↗</a>:'Study point outside the bundled ward polygons'}</dd>
 </dl><p className="fine">Walk the approach roads, test commute routes, and request site-specific utility and planning records.</p>
 <button className="secondary more" onClick={()=>changeTab('Plot checklist')}>Open plot verification checklist →</button></section><Commute area={area}/></>}
 {tab==='Facilities'&&<section className="panel"><h2>Facility directory</h2><p className="sub">Search names and published addresses, filter by category, or narrow the radius.</p>
 <div className="directory-filter"><input aria-label="Filter by name or address" placeholder="Name or address" value={q} onChange={e=>{setQ(e.target.value);setLimit(18)}}/>
 <select aria-label="Facility category" value={category} onChange={e=>{setCategory(e.target.value);setLimit(18)}}><option>All categories</option>{Object.entries(d.counts).map(([cat,n])=><option key={cat} value={cat}>{cat} ({show(n)})</option>)}</select>
 <select aria-label="Distance from study point" value={filterM} onChange={e=>{setFilterM(Number(e.target.value));setLimit(18)}}><option value={1500}>Within 1.5 km</option><option value={1000}>Within 1 km</option><option value={500}>Within 500 m</option></select></div>
 <p className="fine">{filtered.length} matching mapped places · nearest first</p>
 {filtered.slice(0,limit).map(p=><Facility key={p.osm_id||p.name+p.lat} point={p} onSelect={()=>showFacility(p)}/>)}
 {!filtered.length&&<p className="empty">No named places match these filters.</p>}
 {filtered.length>limit&&<button className="secondary more" onClick={()=>setLimit(limit+18)}>Show more places</button>}</section>}
 {tab==='Flood & drainage'&&<>
 <section className="panel"><h2>Published flood and low-lying locations</h2><p className="sub">Showing BBMP / KSRSAC dataset points within 3 km, sorted by distance. Point proximity is a screening measure. The layers cover reported and identified locations.</p>
 {civic.flood.length?civic.flood.map((p,i)=><article className="directory-row" key={p.lat+','+p.lon+'-'+i}><div><small>{p.category}</small><h3>{p.name}</h3><a href={mapUrl(p.lat,p.lon)} target="_blank" rel="noreferrer">View recorded location ↗</a></div><b className="distance">{distanceText(p.metres)}</b></article>):<p className="empty">No point in the published dataset falls within 3 km. Check the street after rain and ask for current site-level records.</p>}
 <p className="fine"><a href={civic.flood_url} target="_blank" rel="noreferrer">BBMP / KSRSAC source dataset ↗</a></p></section>
 <section className="panel"><h2>Mapped storm drains</h2><p className="sub">Distance from the study point to the nearest segment of each mapped drain. Request a survey-level plan for setback and buffer verification.</p>
 <dl><dt>Nearest primary drain</dt><dd>{distanceText(civic.drains.find(x=>x.kind==='primary')?.metres)}</dd><dt>Nearest secondary drain</dt><dd>{distanceText(civic.drains.find(x=>x.kind==='secondary')?.metres)}</dd></dl>
 <p className="fine"><a href={civic.drain_url} target="_blank" rel="noreferrer">KSRSAC storm-drain data and source notes ↗</a></p></section>
 </>}
 {tab==='Utilities & air'&&<>
 <section className="panel"><h2>BWSSB water supply lines</h2>
 <p className="sub">Distance from the study point to the nearest segment in the simplified public pipeline map.</p>
 <dl><dt>Closest mapped water line</dt><dd>{distanceText(civic.water[0]?.metres)}</dd><dt>Property connection and supply</dt><dd><b>Unverified — requires BWSSB / site confirmation.</b> Ask BWSSB for connection status, supply schedule, and groundwater details, then compare recent bills with the seller's account.</dd></dl>
 <p className="fine"><a href={civic.water_url} target="_blank" rel="noreferrer">BWSSB water supply maps ↗</a></p></section>
 <section className="panel"><h2>Nearest air monitoring stations</h2><p className="sub">Historical CPCB and KSPCB readings. AQI varies by time and location.</p>
 {civic.air.map(a=><article className="directory-row" key={a.name}><div><small>{a.agency} · {a.observed}</small><h3>{a.name}</h3><p>AQI {a.aqi} at station</p></div><b className="distance">{distanceText(a.metres)}</b></article>)}
 <p className="fine"><a href={civic.air_url} target="_blank" rel="noreferrer">Bengaluru Smart City source feed ↗</a></p></section>
 </>}
 {tab==='Plot checklist'&&<>
 <section className="panel"><h2>Verify the exact property</h2><p className="sub">{checked.length} of {d.buyer.length} checks marked reviewed on this browser. Use the survey number, plot number, or project ID when opening the records.</p>
 {d.buyer.map(check=><article className="check-row" key={check.title}><label><input type="checkbox" checked={checked.includes(check.title)} onChange={e=>{
   const next=e.target.checked?[...checked,check.title]:checked.filter(x=>x!==check.title);setChecked(next);localStorage.setItem('urbanlens-check-'+id,JSON.stringify(next))
 }}/><b>{check.title}</b></label><p>{check.task}</p><a href={check.url} target="_blank" rel="noreferrer">{check.agency} ↗</a>{check.secondary&&<a href={check.secondary} target="_blank" rel="noreferrer">Second official portal ↗</a>}</article>)}</section>
 <MoneyWorksheet/></>}
 {tab==='Community reports'&&<section className="panel"><h2>Community reports</h2><p className="sub">Reports entered on this installation are unverified. See Flood & drainage for the public records.</p>
 {d.issues.map(p=><article className="issue" key={p.id}><b>{p.category}</b><small>{shortDate(p.created)}</small><p>{p.description}</p></article>)}
 {!d.issues.length&&<p className="empty">No community reports have been submitted.</p>}
 {email?<form className="stack plot-form" onSubmit={async ev=>{
  ev.preventDefault();if(!pick){setMessage('Choose a point on the map before submitting.');return}
  const form=ev.currentTarget;const f=new FormData(form);setBusy(true);setError('')
  try{await api(path+'/issues','POST',{category:f.get('category'),description:f.get('description'),lat:pick[0],lon:pick[1]});setD(await api<Detail>(path));form.reset();setPick(undefined);setMessage('Saved as an unverified local report.')}
  catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }}><label>Category<select name="category">{issueTypes.map(x=><option key={x}>{x}</option>)}</select></label><label>Observation<textarea name="description" required minLength={8} maxLength={500} rows={3}/></label><small>{pick?pick.map(n=>n.toFixed(5)).join(', '):'Choose a point within the study radius.'}</small><button className="primary" disabled={busy}>Submit report</button></form>:<button className="secondary" onClick={signIn}>Sign in to report a problem</button>}</section>}
 </div></div></div>
}
