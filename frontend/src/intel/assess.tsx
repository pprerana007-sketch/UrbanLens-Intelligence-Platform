import {useEffect,useMemo,useRef,useState} from 'react'
import {BarChart,Bar,XAxis,YAxis,Tooltip,ResponsiveContainer,CartesianGrid,Cell} from 'recharts'
import {api,fetchNearestAccess,fetchRoute,MLPointInsight,NearestAccessResponse,RouteResponse,RoutingMode} from '../model'
import {Assessment,Card,CategorySelect,ClusterBadge,CommercialGapCard,ConfidencePanel,DueDiligenceCard,ErrorBox,FloodSusceptibilityCard,IntelMap,Legend,Level,Loading,LocationPicker,Note,OutlierBadge,OverlayRoute,Page,ParameterTable,PopulationProvenanceBadges,RiskList,RoutingModeSelector,RoutingSourceBadge,ScoreTile,ScoringTransparencyPanel,SimilarCellsList,WaterInfrastructureCard,WhyThisScore,fmtValue,metres,pickHandler,q,riskColor,scoreColor,pill,ten,useApi,useStudy} from './shared'

const go=(p:string)=>{location.hash=p}
const ROUTE_COLORS=['#0a684f','#257de0','#725aa4','#b36a28','#934d78','#445575']

function SaveButton({kind}:{kind:'residential'|'commercial'}){
 const {point,category}=useStudy(),[msg,setMsg]=useState('')
 if(!point)return null
 return <><button className="secondary" onClick={async()=>{try{await api('/saved-locations','POST',{name:point.name,lat:point.lat,lon:point.lon,kind,category:kind==='commercial'?category:null,notes:''});setMsg('Saved')}catch(e){setMsg((e as Error).message)}}}>☆ Save location</button>{msg&&<span className="fine">{msg}</span>}</>
}

function usePointRouting(lat?:number,lon?:number){
 const [mode,setMode]=useState<RoutingMode>('walk')
 const [target,setTarget]=useState<{lat:number;lon:number;name:string;category?:string}|null>(null)
 const [singleRoute,setSingleRoute]=useState<RouteResponse|null>(null)
 const [nearestAccess,setNearestAccess]=useState<NearestAccessResponse|null>(null)
 const [busy,setBusy]=useState(false)
 const [err,setErr]=useState('')
 const abortRef=useRef<AbortController|null>(null)

 useEffect(()=>{
  abortRef.current?.abort()
  setTarget(null)
  setSingleRoute(null)
  setNearestAccess(null)
  setErr('')
  setBusy(false)
  return ()=>{abortRef.current?.abort()}
 },[lat,lon])

 const runSingle=(dest:{lat:number;lon:number;name:string;category?:string},m:RoutingMode)=>{
  if(lat==null||lon==null)return
  abortRef.current?.abort()
  const ac=new AbortController();abortRef.current=ac
  setBusy(true);setErr('');setTarget(dest);setNearestAccess(null)
  fetchRoute(lat,lon,dest.lat,dest.lon,m,ac.signal)
   .then(r=>{if(!ac.signal.aborted)setSingleRoute(r)})
   .catch(e=>{if(!ac.signal.aborted&&(e as Error)?.name!=='AbortError')setErr((e as Error).message)})
   .finally(()=>{if(!ac.signal.aborted)setBusy(false)})
 }

 const runNearest=(m:RoutingMode)=>{
  if(lat==null||lon==null)return
  abortRef.current?.abort()
  const ac=new AbortController();abortRef.current=ac
  setBusy(true);setErr('');setTarget(null);setSingleRoute(null)
  fetchNearestAccess(lat,lon,m,undefined,ac.signal)
   .then(r=>{if(!ac.signal.aborted)setNearestAccess(r)})
   .catch(e=>{if(!ac.signal.aborted&&(e as Error)?.name!=='AbortError')setErr((e as Error).message)})
   .finally(()=>{if(!ac.signal.aborted)setBusy(false)})
 }

 const changeMode=(next:RoutingMode)=>{
  setMode(next)
  if(target)runSingle(target,next)
  else if(nearestAccess)runNearest(next)
 }

 const clear=()=>{
  abortRef.current?.abort()
  setTarget(null);setSingleRoute(null);setNearestAccess(null);setErr('');setBusy(false)
 }

 const routes:OverlayRoute[]=useMemo(()=>{
  if(singleRoute){
   return [{
    coordinates:singleRoute.coordinates,
    color:singleRoute.is_fallback?'#c67d23':'#0a684f',
    dashed:singleRoute.is_fallback,
    label:`${target?.name||'Facility'} · ${singleRoute.is_fallback?`Straight-line ${metres(singleRoute.straight_line_distance_m)}`:`${metres(singleRoute.road_distance_m)} (${singleRoute.travel_time_min} min ${singleRoute.mode})`}`,
   }]
  }
  if(nearestAccess){
   return nearestAccess.facilities.filter(f=>f.found&&f.coordinates.length>=2).map((f,i)=>({
    coordinates:f.coordinates,
    color:f.is_fallback?'#c67d23':ROUTE_COLORS[i%ROUTE_COLORS.length],
    dashed:f.is_fallback,
    label:`${f.label}: ${f.name} · ${f.is_fallback?`Straight-line ${metres(f.straight_line_distance_m)}`:`${metres(f.road_distance_m)} (${f.travel_time_min} min)`}`,
   }))
  }
  return []
 },[singleRoute,nearestAccess,target])

 return {mode,changeMode,target,singleRoute,nearestAccess,busy,err,routes,runSingle,runNearest,clear}
}

function RoutingPanel({routing}:{routing:ReturnType<typeof usePointRouting>}){
 const activeSource=routing.singleRoute?.routing_source??routing.nearestAccess?.routing_source
 const isFallback=Boolean(routing.singleRoute?.is_fallback??routing.nearestAccess?.is_fallback)
 const cached=Boolean(routing.singleRoute?.cached)
 return <div className="route-panel">
  <div className="route-controls">
   <RoutingModeSelector mode={routing.mode} onChange={routing.changeMode} disabled={routing.busy}/>
   <button type="button" className="secondary" disabled={routing.busy} onClick={()=>routing.runNearest(routing.mode)}>
    {routing.busy?'Routing…':'Plot nearest access routes'}
   </button>
   {(routing.singleRoute||routing.nearestAccess)&&<button type="button" className="text-btn" onClick={routing.clear}>Clear routes</button>}
  </div>
  {routing.err&&<ErrorBox>{routing.err}</ErrorBox>}
  {activeSource&&<div className="route-status-bar">
   <RoutingSourceBadge source={activeSource} isFallback={isFallback} cached={cached}/>
   {routing.singleRoute&&<span className="fine">
    {routing.target?.name}:{' '}
    {routing.singleRoute.is_fallback
     ?`Straight-line ${metres(routing.singleRoute.straight_line_distance_m)} · offline approximation (travel time unavailable)`
     :`${metres(routing.singleRoute.road_distance_m)} by road · ~${routing.singleRoute.travel_time_min} min (${routing.singleRoute.mode})`}
   </span>}
  </div>}
  {routing.nearestAccess&&<div className="route-access-list">
   {routing.nearestAccess.facilities.filter(f=>f.found).map(f=><div key={f.key} className="route-access-item">
    <div><small>{f.label}</small><b>{f.name}</b></div>
    <span>{f.is_fallback?`${metres(f.straight_line_distance_m)} (straight-line)`:`${metres(f.road_distance_m)} · ${f.travel_time_min} min`}</span>
   </div>)}
  </div>}
 </div>
}

function Headline({a,kind}:{a:Assessment;kind:string}){
 const adj=a.risk_adjusted
 return <div className="headline">
  <ScoreTile label={kind==='residential'?'Residential Suitability (risk-adjusted)':'Commercial Suitability (risk-adjusted)'} value={adj.score} sub={a.band.label+(adj.capped?` · capped from ${ten(a.score)}`:'')}/>
  <ScoreTile label="Data Confidence (separate)" value={a.confidence.score} sub={a.confidence.level} tone="conf"/>
  <div className="score-tile"><small>DATA COVERAGE</small><div className="score-line"><strong>{Math.round(a.result.coverage*100)}</strong><span>%</span></div><p>{a.result.provisional?'Provisional: limited data':'of weighted indicators have data'}</p></div>
  <div className="score-tile"><small>OVERALL RISK SCREENING</small><div className="score-line"><Level level={a.risk.overall}/></div><p>{adj.reason||'No risk cap applied'}</p></div>
 </div>
}

function NearbyList({items,onRoute,activeName}:{items:{category:string;name:string;metres:number;lat:number;lon:number}[];onRoute?:(item:{category:string;name:string;lat:number;lon:number})=>void;activeName?:string}){
 return <div className="near-grid">{items.slice(0,18).map(n=><div key={n.category} className={activeName===n.name?'near-active':''}>
  <small>{n.category}</small>
  <b>{n.name}</b>
  <span>{metres(n.metres)} straight-line</span>
  {onRoute&&<button type="button" className="link near-route-btn" onClick={()=>onRoute(n)}>Plot road route →</button>}
 </div>)}</div>
}

function MLContextCard({lat,lon}:{lat:number;lon:number}){
 const {setPoint}=useStudy()
 const ml=useApi<MLPointInsight>(`/ml/point?lat=${encodeURIComponent(String(lat))}&lon=${encodeURIComponent(String(lon))}`)
 return <Card title="ML Context" sub="Nearest 1 km grid cell in the unsupervised ML layer (exploratory context only; does not alter RSS/CSS ratings)." className="ml-context-card">
  {ml.loading&&<p className="fine">Loading ML context…</p>}
  {ml.error&&<p className="fine">ML context unavailable for this coordinate ({ml.error}).</p>}
  {ml.data&&<>
   <p className="muted ml-snap-meta">Cell <b>{ml.data.cell_id}</b> · {ml.data.ward} ({ml.data.corporation}) · <b>{metres(ml.data.distance_m)}</b> to centroid</p>
   <div className="ml-badges-row"><ClusterBadge clusterId={ml.data.cluster_id} label={ml.data.cluster_label}/><OutlierBadge isOutlier={ml.data.is_outlier} anomalyScore={ml.data.anomaly_score}/></div>
   {ml.data.is_outlier&&ml.data.reason&&<p className="warn ml-reason-box"><b>Outlier driver:</b> {ml.data.reason}</p>}
   <details className="ml-context-similar">
    <summary>Top 5 similar Bengaluru areas ({ml.data.similar_cells[0]?.ward}…)</summary>
    <SimilarCellsList cells={ml.data.similar_cells} onSelect={s=>setPoint({lat:s.lat,lon:s.lon,name:`${s.ward} (cell ${s.cell_id})`})} note="Click any similar area to switch your active assessment point."/>
   </details>
   <div className="toolbar"><a className="text-btn" href="#/ml">Open ML Intelligence ↗</a></div>
  </>}
 </Card>
}

function PopulationContextCard({a}:{a:Assessment}){
 const prov=a.population_provenance??a.evidence.population_provenance
 const pop1k=a.features['pop.r1000']
 const density=a.features['pop.density']
 const literacy=a.features['pop.literacy']
 const growth=a.features['pop.growth_2011_2025']
 return <Card title="Population & Demographic Context" sub="Copernicus GHS-POP 2025 residential catchment & GBA ward density; Census 2011 retained for literacy and matched-footprint growth.">
  <div className="kpis three pop-kpis">
   <div className="score-tile compact-num"><small>RESIDENTS (1 KM · {prov?.year||2025})</small><div className="score-line"><strong>{fmtValue(pop1k,'')}</strong></div><p>{prov?.coverage_pct??0}% circle overlap{growth!=null?` · ${growth>0?'+':''}${growth.toFixed(1)}% vs 2011`:''}</p></div>
   <div className="score-tile compact-num"><small>WARD DENSITY ({prov?.year||2025})</small><div className="score-line"><strong>{fmtValue(density,'')}</strong></div><p>persons per km²</p></div>
   <div className="score-tile compact-num"><small>LITERACY RATE (2011)</small><div className="score-line"><strong>{literacy==null?'—':literacy.toFixed(1)}</strong><span>{literacy==null?'':'%'}</span></div><p>Census 2011 baseline</p></div>
  </div>
  <PopulationProvenanceBadges prov={prov}/>
 </Card>
}

export function Overview(){
 const {data,error,loading}=useApi<any>('/overview')
 const {setPoint}=useStudy()
 return <Page kicker="OVERVIEW DASHBOARD" title="Bengaluru urban decision intelligence" lead="City-wide scores from the 1 km analysis grid, dataset health and quick entry points. All suitability ratings are out of 10.">
  {error&&<ErrorBox>{error}</ErrorBox>}{loading&&<Loading>Building the city grid (first run takes about 10 seconds)…</Loading>}
  {data&&<>
   <div className="kpis"><ScoreTile label="Mean residential score (grid)" value={data.mean_residential} sub={`${data.cells} cells of ${data.cell_m} m`}/>
    <div className="score-tile"><small>ASSESSMENTS RUN</small><div className="score-line"><strong>{data.assessments_run}</strong></div><p>Stored with factor breakdowns</p></div>
    <div className="score-tile"><small>SAVED LOCATIONS</small><div className="score-line"><strong>{data.saved_locations}</strong></div><p>On this installation</p></div>
    <div className="score-tile"><small>FLOOD SCREENING (CELLS)</small><div className="mini-levels">{Object.entries(data.flood_levels).map(([k,v])=><span key={k}><Level level={k==='Unavailable'?null:k}/> {String(v)}</span>)}</div></div></div>
   <div className="grid-2">
    <Card title="Distribution of residential scores" sub="Number of 1 km grid cells in each score band (risk-adjusted).">
     <div className="chart"><ResponsiveContainer width="100%" height={240}><BarChart data={data.residential_histogram}><CartesianGrid vertical={false} stroke="#e6eeea"/><XAxis dataKey="range" tick={{fontSize:11}}/><YAxis allowDecimals={false} width={34} tick={{fontSize:11}}/><Tooltip formatter={(v:any)=>[v+' cells','Cells']}/><Bar dataKey="cells" radius={[4,4,0,0]}>{data.residential_histogram.map((r:any,i:number)=><Cell key={i} fill={scoreColor(i+0.5)}/>)}</Bar></BarChart></ResponsiveContainer></div></Card>
    <Card title="Highest residential cells"><ol className="rank">{data.best_residential.map((r:any)=><li key={r.id}><button className="link" onClick={()=>{setPoint({lat:r.lat,lon:r.lon,name:r.ward+' (cell '+r.id+')'});go('/residential')}}>{r.ward}</button><b>{ten(r.residential_adjusted)}/10</b></li>)}</ol>
     <h3>Pharmacy opportunity cells</h3><ol className="rank">{data.best_opportunity_pharmacy.map((r:any)=><li key={r.id}><button className="link" onClick={()=>{setPoint({lat:r.lat,lon:r.lon,name:r.ward+' (cell '+r.id+')'});go('/commercial')}}>{r.ward}</button><b>{ten(r.opportunity)}/10</b></li>)}</ol></Card>
   </div>
   <Card title="Datasets" sub="Confidence of each source, out of 10. See Reports &amp; Analytics for full provenance."><div className="ds-grid">{data.datasets.filter((d:any)=>d.available&&d.key!=='heat').map((d:any)=><div key={d.key}><b>{d.name}</b><span>{`${ten(d.confidence)}/10 · ${d.key==='census2011'?'Baseline (2011)':'Active'} · ${d.published||d.updated||'undated'}`}</span></div>)}</div></Card>
   <div className="cards three">{[['Residential Intelligence','/residential','Rate a home location out of 10 with reasons.'],['Commercial Intelligence','/commercial','Score a site for a specific business.'],['Smart Site Selector','/site-selector','Find the best places from your requirements.']].map(([t,p,d])=><a key={p} className="feature" href={'#'+p}><h3>{t}</h3><p>{d}</p><b>Open ↗</b></a>)}</div>
  </>}
 </Page>
}

export function Residential(){
 const {point,setPoint}=useStudy()
 const {data:a,error,loading}=useApi<Assessment>(point?'/residential/assess?'+q(point):null)
 const routing=usePointRouting(point?.lat,point?.lon)
 const overlay=useMemo(()=>{
  const accessMarkers=(routing.nearestAccess?.facilities||[]).filter(f=>f.found&&f.lat!=null&&f.lon!=null).map(f=>({
   lat:f.lat!,lon:f.lon!,label:`${f.label}: ${f.name} · ${f.is_fallback?`Straight-line ${metres(f.straight_line_distance_m)}`:`${metres(f.road_distance_m)} (${f.travel_time_min} min)`}`,color:'#0a684f',r:6,
   onClick:()=>routing.runSingle({lat:f.lat!,lon:f.lon!,name:f.name||f.label,category:f.category},routing.mode)
  }))
  return {
   routes:routing.routes,
   markers:[
    ...(a?.nearby||[]).slice(0,20).map(n=>({
     lat:n.lat,lon:n.lon,label:`${n.name} · ${n.category} · click to route`,color:'#257de0',r:5,
     onClick:()=>routing.runSingle({lat:n.lat,lon:n.lon,name:n.name,category:n.category},routing.mode)
    })),
    ...(a?.evidence.flood||[]).filter(f=>f.metres<=1500).map(f=>({lat:f.lat,lon:f.lon,label:`${f.name} · ${f.category}`,color:'#f47230',r:6})),
    ...accessMarkers,
   ],
  }
 },[a,routing.routes,routing.nearestAccess,routing.mode])

 return <Page kicker="RESIDENTIAL INTELLIGENCE" title="Residential Suitability Score" lead="Eight weighted parameters, each normalised to 0–10. Serious risks cap the rating so they cannot be hidden by good amenities."
  actions={point&&<><SaveButton kind="residential"/><a className="primary" href={'/api/residential/report.pdf?'+q(point)}>↓ Residential report PDF</a></>}>
  <div className="layout-side"><div><LocationPicker/><IntelMap point={point} onPick={pickHandler(setPoint)} height={360} overlay={overlay}/>
   <Legend items={[{color:'#152d35',label:'Study location'},{color:'#257de0',label:'Nearest facilities (click to route)'},{color:'#0a684f',label:'Road route'},{color:'#f47230',label:'Published flood records'}]}/>
   {point&&<RoutingPanel routing={routing}/>}</div>
  <div>{!point&&<div className="empty">Choose a locality, click the map, or enter coordinates.</div>}{error&&<ErrorBox>{error}</ErrorBox>}{loading&&<Loading/>}
   {a&&<AssessmentBody a={a} kind="residential" onRoute={n=>routing.runSingle({lat:n.lat,lon:n.lon,name:n.name,category:n.category},routing.mode)} activeRouteName={routing.target?.name}/>}</div></div>
 </Page>
}

function AssessmentBody({a,kind,onRoute,activeRouteName}:{a:Assessment;kind:string;onRoute?:(n:{category:string;name:string;lat:number;lon:number})=>void;activeRouteName?:string}){
 return <>
  <Headline a={a} kind={kind}/>
  {a.location.ward&&<Note>Ward {a.location.ward.number} · {a.location.ward.name} ({a.location.ward.corporation} corporation){a.location.census_ward?` · Census 2011 ward ${a.location.census_ward.ward_no} ${a.location.census_ward.name}`:''}{a.live.used?' · uses live OSM snapshot':''}</Note>}
  <div className="grid-2">
   <PopulationContextCard a={a}/>
   <MLContextCard lat={a.location.lat} lon={a.location.lon}/>
  </div>
  <WhyThisScore a={a}/>
  <ScoringTransparencyPanel s={a.sensitivity_analysis} confidenceScore={a.confidence.score}/>
  <ParameterTable r={a.result}/>
  <FloodSusceptibilityCard lat={a.location.lat} lon={a.location.lon}/>
  <WaterInfrastructureCard water={a.water_infrastructure}/>
  <Card title="Risk warnings and screening (Historical BBMP/KSRSAC & Proximity Evidence)" sub="Strictly separate from the ML susceptibility model above; uses distance to historical flood points and mapped drains."><RiskList risk={a.risk}/></Card>
  <Card title="Recommended precautions"><ul className="facts">{a.precautions.map(p=><li key={p}><span>{p}</span></li>)}</ul></Card>
  <DueDiligenceCard lat={a.location.lat} lon={a.location.lon}/>
  <Card title="Nearest facilities" sub="Straight-line screening distances used in scoring. Click 'Plot road route' to display actual Valhalla road paths on the map."><NearbyList items={a.nearby} onRoute={onRoute} activeName={activeRouteName}/></Card>
  <ConfidencePanel c={a.confidence}/>
  <Catchments kind={kind}/>
 </>
}

function Catchments({kind}:{kind:string}){
 const {point}=useStudy(),[show,setShow]=useState(false)
 const {data,error,loading}=useApi<any>(show&&point?`/catchment?lat=${point.lat}&lon=${point.lon}&kind=${kind}`:null)
 const keys=['Healthcare','Education','Groceries','Bus stops','Metro','Food & drink','Pharmacies','Parks & play']
 return <Card title="Catchment analysis" sub="Facilities and Copernicus GHS-POP 2025 population (Census 2011 fallback) inside walking and driving catchments.">
  {!show?<button className="secondary" onClick={()=>setShow(true)}>Calculate catchments</button>:<>
  {error&&<ErrorBox>{error}</ErrorBox>}{loading&&<Loading>Requesting routing service…</Loading>}
  {data&&<>{data.method!=='network'&&<p className="warn">{data.note}</p>}{data.method==='network'&&<Note>{data.note}</Note>}
   <IntelMap point={point} height={320} fit={data.catchments.at(-1).polygon[0].map(([x,y]:number[])=>[y,x])} overlay={{polygons:data.catchments.map((c:any,i:number)=>({rings:c.polygon,label:c.label,color:['#257de0','#00b894','#6a4ce2','#f47230'][i]}))}}/>
   <Legend items={data.catchments.map((c:any,i:number)=>({color:['#257de0','#00b894','#6a4ce2','#f47230'][i],label:c.label}))}/>
   <div className="table-wrap"><table><thead><tr><th>Catchment</th><th>Area</th><th>Population ({data.catchments[0]?.population_year??2025})</th>{keys.map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>
    {data.catchments.map((c:any)=><tr key={c.label}><th>{c.label}</th><td>{c.area_km2} km²</td><td>{c.population==null?'unavailable':c.population.toLocaleString('en-IN')}</td>{keys.map(k=><td key={k}>{c.counts[k]}</td>)}</tr>)}</tbody></table></div></>}</>}
 </Card>
}

export function Commercial(){
 const {point,setPoint,category,config}=useStudy()
 const {data:a,error,loading}=useApi<Assessment>(point?`/commercial/assess?${q(point)}&category=${category}`:null)
 const routing=usePointRouting(point?.lat,point?.lon)
 const cat=config?.categories.find(c=>c.key===category)
 const comp=a?.competitors_nearby
 const prov=a?.population_provenance??a?.evidence.population_provenance
 const overlay=useMemo(()=>({
  routes:routing.routes,
  markers:[
   ...(comp?.competitors||[]).map(c=>({
    lat:c.lat,lon:c.lon,label:`Competitor: ${c.name} · ${metres(c.metres)} · click to route`,color:'#ec4647',r:5,
    onClick:()=>routing.runSingle({lat:c.lat,lon:c.lon,name:c.name,category:c.category},routing.mode)
   })),
   ...(comp?.complementary||[]).map(c=>({
    lat:c.lat,lon:c.lon,label:`Complementary: ${c.name} (${c.category}) · click to route`,color:'#257de0',r:5,
    onClick:()=>routing.runSingle({lat:c.lat,lon:c.lon,name:c.name,category:c.category},routing.mode)
   })),
   ...(routing.nearestAccess?.facilities||[]).filter(f=>f.found&&f.lat!=null&&f.lon!=null).map(f=>({
    lat:f.lat!,lon:f.lon!,label:`${f.label}: ${f.name}`,color:'#0a684f',r:6,
   })),
  ]
 }),[comp,routing.routes,routing.nearestAccess,routing.mode])

 return <Page kicker="COMMERCIAL INTELLIGENCE" title="Commercial Suitability Score" lead="An independent engine with weights for each business category. It does not estimate revenue, customer counts or the chance of success."
  actions={point&&<><SaveButton kind="commercial"/><a className="primary" href={`/api/commercial/report.pdf?${q(point)}&category=${category}`}>↓ Commercial report PDF</a></>}>
  <div className="layout-side"><div><LocationPicker/><CategorySelect/>
   {cat&&<Note>Weights: {Object.entries(cat.weights).map(([k,v])=>`${k} ${v}%`).join(' · ')}. Competitors: {cat.competitors.join(', ')||'none defined'}.{cat.notes?' '+cat.notes:''}</Note>}
   <IntelMap point={point} onPick={pickHandler(setPoint)} height={360} overlay={overlay}/>
   <Legend items={[{color:'#ec4647',label:'Competitors (click to route)'},{color:'#257de0',label:'Complementary (click to route)'},{color:'#0a684f',label:'Road route'}]}/>
   {point&&<RoutingPanel routing={routing}/>}</div>
  <div>{!point&&<div className="empty">Choose a location and a business category.</div>}{error&&<ErrorBox>{error}</ErrorBox>}{loading&&<Loading/>}
   {a&&<>
    <Headline a={a} kind="commercial"/>
    <div className="kpis three">
     <ScoreTile label="Market opportunity indicator" value={a.result.opportunity?.score} sub={a.result.opportunity?.label}/>
     <div className="score-tile"><small>COMPETITION LEVEL</small><div className="score-line"><strong className="word">{a.result.competition_level?.level}</strong></div><p>{a.result.competition_level?.note}</p></div>
     <div className="score-tile compact-num">
      <small>CUSTOMER CATCHMENT ({prov?.year||2025})</small>
      <div className="score-line"><strong>{fmtValue(a.features['pop.r1000'],'')}</strong></div>
      <p>residents within 1 km · {fmtValue(a.features['workers.r1000'],'')} workers (2011 ratio)</p>
      <PopulationProvenanceBadges prov={prov}/>
     </div>
    </div>
    <Note>{a.result.opportunity?.note}</Note>
    <div className="grid-2">
     <CommercialGapCard lat={a.location.lat} lon={a.location.lon} category={category}/>
     <MLContextCard lat={a.location.lat} lon={a.location.lon}/>
    </div>
    <WhyThisScore a={a}/>
    <ScoringTransparencyPanel s={a.sensitivity_analysis} confidenceScore={a.confidence.score}/>
    <ParameterTable r={a.result}/>
    <div className="grid-2"><Card title="Nearest competitors">{comp?.competitors.length?<ul className="plain">{comp.competitors.slice(0,12).map(c=><li key={c.name+c.lat}><button type="button" className="link" onClick={()=>routing.runSingle({lat:c.lat,lon:c.lon,name:c.name,category:c.category},routing.mode)}>{c.name}</button><span>{c.category} · {metres(c.metres)}</span></li>)}</ul>:<p className="muted">{a.result.category_features?.['comp.count']==null?'Competitor data is not available for this category in the bundled extract. Refresh the locality from OpenStreetMap to add live tags.':'No mapped competitors within 1 km.'}</p>}</Card>
     <Card title="Complementary businesses (500 m)">{comp?.complementary.length?<ul className="plain">{comp.complementary.slice(0,12).map(c=><li key={c.name+c.lat}><button type="button" className="link" onClick={()=>routing.runSingle({lat:c.lat,lon:c.lon,name:c.name,category:c.category},routing.mode)}>{c.name}</button><span>{c.category} · {metres(c.metres)}</span></li>)}</ul>:<p className="muted">None mapped within 500 m.</p>}</Card></div>
    <Card title="Infrastructure limitations and risk"><RiskList risk={a.risk}/></Card>
    <Card title="Recommended checks"><ul className="facts">{a.precautions.map(p=><li key={p}><span>{p}</span></li>)}</ul></Card>
    <DueDiligenceCard lat={a.location.lat} lon={a.location.lon}/>
    <ConfidencePanel c={a.confidence}/><Catchments kind="commercial"/>
   </>}</div></div>
 </Page>
}

export function Opportunities(){
 const {point,setPoint,setCategory}=useStudy()
 const {data,error,loading}=useApi<any>(point?`/business-opportunities?lat=${point.lat}&lon=${point.lon}`:null)
 const chart=data?.top.map((r:any)=>({name:r.name,Suitability:r.risk_adjusted,Opportunity:r.opportunity.score??0}))
 return <Page kicker="BUSINESS OPPORTUNITY FINDER" title="Which businesses suit this location?" lead="Every category is scored with its own weights. Categories without enough competitor data are not ranked."
  actions={point&&<a className="primary" href={`/api/business-opportunities/report.pdf?lat=${point.lat}&lon=${point.lon}&name=${encodeURIComponent(point.name)}`}>↓ Opportunity report PDF</a>}>
  <div className="layout-side"><div><LocationPicker/>
   <IntelMap point={point} onPick={pickHandler(setPoint)} height={380} overlay={useMemo(()=>({rects:(data?.zones||[]).map((z:any)=>({b:z.bounds,color:'#6a4ce2',label:`Opportunity zone · ${z.ward} · ${z.opportunity}/10`}))}),[data])}/>
   {data&&<><Legend items={[{color:'#6a4ce2',label:`Top nearby opportunity cells for ${data.top[0]?.name||'the leading category'}`}]}/></>}</div>
  <div>{!point&&<div className="empty">Choose a location.</div>}{error&&<ErrorBox>{error}</ErrorBox>}{loading&&<Loading/>}
   {data&&<>
    <Card title="Top five business categories" sub={data.note}>
     <div className="table-wrap"><table><thead><tr><th>#</th><th>Business</th><th>Suitability</th><th>Market opportunity</th><th>Competition</th><th>Coverage</th><th></th></tr></thead><tbody>
      {data.top.map((r:any,i:number)=><tr key={r.category}><td>{i+1}</td><th>{r.name}</th><td><span className="pill" style={pill(r.risk_adjusted)}>{ten(r.risk_adjusted)}/10</span></td><td>{ten(r.opportunity.score)}/10</td><td>{r.competition.level}</td><td>{Math.round(r.coverage*100)}%</td><td><button className="link" onClick={()=>{setCategory(r.category);location.hash='/commercial'}}>Details →</button></td></tr>)}</tbody></table></div>
     <div className="chart"><ResponsiveContainer width="100%" height={260}><BarChart data={chart} barGap={2}><CartesianGrid vertical={false} stroke="#e6eeea"/><XAxis dataKey="name" tick={{fontSize:11}}/><YAxis domain={[0,10]} width={30}/><Tooltip/><Bar dataKey="Suitability" fill="#257de0" radius={[4,4,0,0]}/><Bar dataKey="Opportunity" fill="#f47230" radius={[4,4,0,0]}/></BarChart></ResponsiveContainer>
      <Legend items={[{color:'#257de0',label:'Suitability (risk-adjusted)'},{color:'#f47230',label:'Market opportunity indicator'}]}/></div></Card>
    {data.insufficient.length>0&&<Card title="Not ranked: insufficient data"><ul className="facts">{data.insufficient.map((r:any)=><li key={r.category}><b>{r.name}</b><span>{Math.round(r.coverage*100)}% coverage · missing {r.insufficient.join(', ')}</span></li>)}</ul></Card>}
    {data.ranked.length>5&&<Card title="All ranked categories"><ol className="rank">{data.ranked.map((r:any)=><li key={r.category}><span>{r.name}</span><b>{ten(r.risk_adjusted)}/10</b></li>)}</ol></Card>}
   </>}</div></div>
 </Page>
}

export function RiskPage(){
 const {point,setPoint}=useStudy()
 const {data,error,loading}=useApi<any>(point?`/risk-analysis?lat=${point.lat}&lon=${point.lon}`:null)
 const lay=useApi<any>('/grid-intelligence/layer?name=flood')
 const max=lay.data?.stats.max||1
 const flood=(v:number|null)=>{if(v==null)return '#e7ecea';const r=['#fbeee4','#f6d2b5','#eeac7e','#df7f45','#c85a26','#9c3d14'];return r[Math.min(5,Math.floor(Math.sqrt(v/max)*6))]}
 return <Page kicker="RISK INTELLIGENCE" title="Urban risk screening" lead="Risk levels from Very Low to Very High, each labelled as proximity screening, historical observation, model prediction or validated forecast.">
  <div className="layout-side"><div><LocationPicker/>
   <IntelMap point={point} onPick={pickHandler(setPoint)} height={420} overlay={useMemo(()=>({cells:lay.data?.cells,colorFor:flood,markers:(data?.flood_records||[]).map((f:any)=>({lat:f.lat,lon:f.lon,label:`${f.name} · ${f.category} · ${metres(f.metres)}`,color:'#9c3d14',r:5}))}),[lay.data,data])}/>
   <Legend items={[{color:'#fbeee4',label:'Low exposure'},{color:'#df7f45',label:'Higher exposure'},{color:'#9c3d14',label:'Highest / flood record'},{color:'#e7ecea',label:'Outside coverage'}]}/>
   <Note>City layer: distance-weighted published flood records per 1 km cell (square-root scale).</Note></div>
  <div>{!point&&<div className="empty">Choose a location to screen.</div>}{error&&<ErrorBox>{error}</ErrorBox>}{loading&&<Loading/>}
   {data&&<>
    <div className="kpis three"><div className="score-tile"><small>OVERALL RISK</small><div className="score-line"><Level level={data.risk.overall}/></div><p>Highest level among available indicators</p></div>
     <ScoreTile label="Residential suitability" value={data.residential}/><ScoreTile label="Risk-adjusted rating" value={data.risk_adjusted.score} sub={data.risk_adjusted.reason||'No cap applied'}/></div>
    {point&&<FloodSusceptibilityCard lat={point.lat} lon={point.lon}/>}
    <WaterInfrastructureCard water={data.water_infrastructure}/>
    <Card title="Historical BBMP/KSRSAC Flood Evidence & Proximity Screening" sub="Deterministic screening from mapped drains, AQI stations, and BBMP flood records (separate from the ML susceptibility model above)."><RiskList risk={data.risk}/></Card>
    <Card title="Risk-adjusted rating rule" sub="The rating is limited by the worst flood, waterlogging or drainage level so serious risks are never averaged away.">
     <ul className="facts">{Object.entries(data.caps).filter(([k])=>!k.startsWith('_')).map(([k,v])=><li key={k}><b>{k}</b><span>rating capped at {String(v)}/10</span></li>)}</ul></Card>
    <Card title="Evidence types used"><ul className="facts">{Object.entries(data.evidence_types).map(([k,v])=><li key={k}><b>{String(v)}</b><span>{k==='model_prediction'?'Used separately in the Model-Based Flood Susceptibility (XGBoost + SHAP) card; deterministic risk caps do not use ML.':k==='validated_forecast'?'Not implemented: real-time flood forecasting is not installed.':k==='unavailable'?'Shown when a dataset is missing.':'Used where marked.'}</span></li>)}</ul></Card>
    <Card title="Historical BBMP/KSRSAC flood records within 3 km">{data.flood_records.length?<ul className="plain">{data.flood_records.map((f:any,i:number)=><li key={i}><b>{f.name}</b><span>{f.category} · {metres(f.metres)}</span></li>)}</ul>:<p className="muted">None in the published dataset nearby. Absence of a record is not evidence of safety.</p>}</Card>
   </>}</div></div>
 </Page>
}
export {riskColor}
