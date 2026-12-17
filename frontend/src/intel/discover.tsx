import {useEffect,useMemo,useRef,useState} from 'react'
import {BarChart,Bar,XAxis,YAxis,Tooltip,ResponsiveContainer,CartesianGrid,RadarChart,Radar,PolarGrid,PolarAngleAxis,PolarRadiusAxis} from 'recharts'
import {api,DatasetDoc,fetchNearestAccess,MLCellInsight,MLCellsResponse,NearestAccessResponse,RoutingMode} from '../model'
import {Card,CategorySelect,ClusterBadge,ErrorBox,escapeHtml,FloodSusceptibilityCard,Hypothetical,IntelMap,Legend,Level,Loading,LocationPicker,ML_OUTLIER_COLOR,mlClusterStyle,Note,OutlierBadge,OverlayMarker,OverlayRoute,Page,Point,RoutingModeSelector,RoutingSourceBadge,ScoreTile,SimilarCellsList,download,fmtValue,metres,pickHandler,scoreColor,pill,ten,useApi,useStudy} from './shared'

const SERIES=['#257de0','#f47230','#00b894','#f2a600','#ee7fac']

// ---------------- Grid intelligence --------------------------------------------
const FLOOD=['#fbeee4','#f6d2b5','#eeac7e','#df7f45','#c85a26','#9c3d14']
const CELL_ROUTE_COLORS:Record<string,string>={metro:'#257de0',hospital:'#c44560',park:'#167b45'}
export function GridPage(){
 const {category,config,setPoint}=useStudy()
 const [name,setName]=useState('residential')
 const [cell,setCell]=useState<string|null>(()=>new URLSearchParams(location.hash.split('?')[1]||'').get('cell'))
 const [showOutliers,setShowOutliers]=useState(true)
 const [routeMode,setRouteMode]=useState<RoutingMode>('walk')
 const [cellRoutes,setCellRoutes]=useState<NearestAccessResponse|null>(null)
 const [routeBusy,setRouteBusy]=useState(false)
 const [routeErr,setRouteErr]=useState('')
 const routeAbort=useRef<AbortController|null>(null)
 const isMlMode=name==='ml_archetype'
 const layerApiName=isMlMode?'residential':name
 const lay=useApi<any>(`/grid-intelligence/layer?name=${layerApiName}&category=${category}`)
 const mlCells=useApi<MLCellsResponse>((isMlMode||showOutliers)?'/ml/cells':null)
 const mlCell=useApi<MLCellInsight>(cell?`/ml/cell/${encodeURIComponent(cell)}`:null)
 const det=useApi<any>(cell?`/grid-intelligence/cell/${encodeURIComponent(cell)}?category=${category}`:null)
 const best=useApi<any[]>(lay.data?`/grid-intelligence/best?field=${lay.data.field==='flood'?'residential_adjusted':lay.data.field}&category=${category}&limit=8`:null)

 useEffect(()=>{
  routeAbort.current?.abort()
  setCellRoutes(null)
  setRouteErr('')
  setRouteBusy(false)
  return ()=>{routeAbort.current?.abort()}
 },[cell])

 const plotCellRoutes=(lat:number,lon:number,m:RoutingMode)=>{
  routeAbort.current?.abort()
  const ac=new AbortController();routeAbort.current=ac
  setRouteBusy(true);setRouteErr('')
  fetchNearestAccess(lat,lon,m,['metro','hospital','park'],ac.signal)
   .then(res=>{if(!ac.signal.aborted)setCellRoutes(res)})
   .catch(e=>{if(!ac.signal.aborted&&(e as Error)?.name!=='AbortError')setRouteErr((e as Error).message)})
   .finally(()=>{if(!ac.signal.aborted)setRouteBusy(false)})
 }

 const mlById=useMemo(()=>{
  const map=new Map<string,MLCellsResponse['cells'][number]>()
  mlCells.data?.cells.forEach(c=>map.set(c.cell_id,c))
  return map
 },[mlCells.data])
 const color=useMemo(()=>{
  if(isMlMode)return (v:number|null)=>v==null?'#e7ecea':mlClusterStyle(v).swatch
  if(!lay.data)return()=> '#ccc';const {min,max}=lay.data.stats
  if(name==='flood_susceptibility')return (v:number|null)=>{if(v==null)return '#e7ecea';if(v>=0.75)return '#c23628';if(v>=0.5)return '#e2742b';if(v>=0.25)return '#f2be76';return '#b9dec9'}
  if(lay.data.scale==='0-10')return scoreColor
  if(name==='flood')return (v:number|null)=>v==null?'#e7ecea':FLOOD[Math.min(5,Math.floor(Math.sqrt(v/(max||1))*6))]
  return (v:number|null)=>v==null?'#e7ecea':scoreColor(10*Math.sqrt((v-min)/((max-min)||1)))
 },[lay.data,name,isMlMode])

 const overlay=useMemo(()=>{
  const routeMarkers:OverlayMarker[]=(cellRoutes?.facilities||[]).filter(f=>f.found&&f.lat!=null&&f.lon!=null).map(f=>({
   lat:f.lat!,lon:f.lon!,
   label:`${f.label}: ${f.name} · ${f.is_fallback?`Straight-line ${metres(f.straight_line_distance_m)}`:`${metres(f.road_distance_m)} (${f.travel_time_min} min)`}`,
   color:f.is_fallback?'#c67d23':(CELL_ROUTE_COLORS[f.key]||'#0a684f'),
   stroke:'#ffffff',weight:2,r:7
  }))
  const routes:OverlayRoute[]=(cellRoutes?.facilities||[]).filter(f=>f.found&&f.coordinates.length>=2).map(f=>({
   coordinates:f.coordinates,
   color:f.is_fallback?'#c67d23':(CELL_ROUTE_COLORS[f.key]||'#0a684f'),
   dashed:f.is_fallback,
   weight:4,
   label:`${f.label}: ${f.name} · ${f.is_fallback?`Straight-line ${metres(f.straight_line_distance_m)}`:`${metres(f.road_distance_m)} (${f.travel_time_min} min)`}`
  }))
  const outlierMarkers:OverlayMarker[]=showOutliers?(mlCells.data?.cells||[]).filter(c=>c.is_outlier).map(c=>({
   lat:c.lat,
   lon:c.lon,
   label:`Flagged outlier · ${c.ward} (${c.cell_id}) · score ${c.anomaly_score.toFixed(4)}`,
   color:ML_OUTLIER_COLOR,
   stroke:'#ffffff',
   weight:1.6,
   r:4,
   onClick:()=>setCell(c.cell_id)
  })):[]

  const formatMetric=(v:number|null,band?:string)=>{
   if(v==null)return 'Unavailable'
   if(!lay.data)return String(v)
   if(name==='flood_susceptibility')return `${(Number(v)*100).toFixed(1)}%${band?` (${band})`:''}`
   if(lay.data.scale==='0-10')return `${Number(v).toFixed(1)} / 10`
   if(name==='population')return `${fmtValue(Math.round(v),'/km²')}`
   if(name==='business_density')return `${fmtValue(v,'/km²')}`
   return fmtValue(v,'')
  }

  if(!lay.data)return {cells:undefined,colorFor:color,onCell:setCell,selectedCell:cell,markers:[...outlierMarkers,...routeMarkers],routes}

  const cells=lay.data.cells.map((c:any)=>{
   const info=mlById.get(c.id)
   const wardName=c.ward||info?.ward||'Bengaluru'
   const covPct=`${Math.round((c.coverage??0)*100)}%`
   if(isMlMode){
    const tip=`<strong>${escapeHtml(wardName)}</strong> <span class="tt-id">(${escapeHtml(c.id)})</span><br/>Archetype: <b>${escapeHtml(info?info.cluster_label:'Loading…')}</b><br/>Data coverage: <b>${escapeHtml(covPct)}</b>${info?.is_outlier?`<br/><span class="tt-warn">Outlier · ${info.anomaly_score.toFixed(4)}</span>`:''}`
    return {
     ...c,
     v:info?info.cluster_id:null,
     stroke:showOutliers&&info?.is_outlier?ML_OUTLIER_COLOR:'#ffffff',
     weight:showOutliers&&info?.is_outlier?2.1:.4,
     fillOpacity:info?(showOutliers&&info.is_outlier?.88:.74):.25,
     tooltipHtml:tip
    }
   }
   const tip=`<strong>${escapeHtml(wardName)}</strong> <span class="tt-id">(${escapeHtml(c.id)})</span><br/>${escapeHtml(lay.data.label)}: <b>${escapeHtml(formatMetric(c.v,c.band))}</b><br/>Data coverage: <b>${escapeHtml(covPct)}</b>${showOutliers&&info?.is_outlier?`<br/><span class="tt-warn">ML Outlier (${info.anomaly_score.toFixed(4)})</span>`:''}`
   return {
    ...c,
    stroke:showOutliers&&info?.is_outlier?ML_OUTLIER_COLOR:'#ffffff',
    weight:showOutliers&&info?.is_outlier?1.8:.4,
    tooltipHtml:tip
   }
  })
  return {cells,colorFor:color,onCell:setCell,selectedCell:cell,markers:[...outlierMarkers,...routeMarkers],routes}
 },[lay.data,color,cell,name,isMlMode,showOutliers,mlById,mlCells.data,cellRoutes])

 const topMlOutliers=useMemo(()=>{
  if(!mlCells.data)return []
  return [...mlCells.data.cells].filter(c=>c.is_outlier).sort((a,b)=>b.anomaly_score-a.anomaly_score).slice(0,10)
 },[mlCells.data])
 const d=det.data
 const outlierTotal=mlCells.data?.cells.filter(c=>c.is_outlier).length??36
 return <Page kicker="GRID INTELLIGENCE" title={`Micro-location analysis on a ${config?.grid_cell_m||1000} m grid`} lead="Square cells in UTM zone 43N (EPSG:32643), kept when the centre falls inside a GBA ward. Each cell is scored at its centroid with the same engine as point assessments."
  actions={<><a className="secondary" href={`/api/grid-intelligence/cells.csv?category=${category}`}>↓ Grid CSV</a><a className="primary" href={`/api/grid-intelligence/report.pdf?name=${layerApiName}&category=${category}`}>↓ Grid report PDF</a></>}>
  <div className="toolbar wrap"><div className="chips">{config&&Object.entries(config.grid_layers).map(([k,v])=><button key={k} className={k===name?'selected':''} onClick={()=>setName(k)}>{v}</button>)}<button key="ml_archetype" className={isMlMode?'selected':''} onClick={()=>{setName('ml_archetype');setShowOutliers(true)}}>ML Archetype</button><button type="button" className={'ml-outlier-toggle'+(showOutliers?' selected':'')} aria-pressed={showOutliers} onClick={()=>setShowOutliers(v=>!v)}>Outlier pins ({outlierTotal})</button></div>{['commercial','opportunity'].includes(name)&&<CategorySelect/>}</div>
  {lay.error&&<ErrorBox>{lay.error}</ErrorBox>}{(isMlMode||showOutliers)&&mlCells.error&&<ErrorBox>{mlCells.error}</ErrorBox>}
  {(lay.loading||(isMlMode&&mlCells.loading))&&<Loading>Loading grid (first build takes about 10 seconds)…</Loading>}
  <div className="layout-side wide-map"><div>
   <IntelMap height={560} overlay={overlay} focusCenter={d?[d.cell.lat,d.cell.lon]:null}/>
   {lay.data&&isMlMode&&mlCells.data&&<><Legend items={[...mlCells.data.clusters.map(c=>({color:mlClusterStyle(c.id).swatch,label:`${c.label} (${c.count})`})),...(showOutliers?[{color:ML_OUTLIER_COLOR,label:`Flagged outlier (${outlierTotal})`}]:[]),...(cellRoutes?[{color:'#257de0',label:'Route: Metro'},{color:'#c44560',label:'Route: Hospital'},{color:'#167b45',label:'Route: Park'}]:[])]}/>
    <Note>PCA(3) + KMeans urban archetypes across {mlCells.data.n_cells} cells. Hover any cell for ward, score, and coverage; click for full breakdown.</Note></>}
   {lay.data&&!isMlMode&&<><Legend items={[...(name==='flood_susceptibility'?[{color:'#b9dec9',label:'Low (<25%)'},{color:'#f2be76',label:'Moderate (25–50%)'},{color:'#e2742b',label:'Elevated (50–75%)'},{color:'#c23628',label:'High (≥75%)'},{color:'#e7ecea',label:'No data'}]:
     name==='flood'?[{color:FLOOD[0],label:'Low exposure'},{color:FLOOD[3],label:'Higher'},{color:FLOOD[5],label:'Highest'},{color:'#e7ecea',label:'No data'}]:
     lay.data.scale==='0-10'?[{color:scoreColor(1),label:'0–2.5'},{color:scoreColor(4),label:'2.5–5'},{color:scoreColor(6.5),label:'5–7.5'},{color:scoreColor(9.5),label:'7.5–10'},{color:'#e7ecea',label:'No data'}]:
     [{color:scoreColor(1),label:`Low (${fmtValue(lay.data.stats.min,'')})`},{color:scoreColor(9.5),label:`High (${fmtValue(lay.data.stats.max,'')})`},{color:'#e7ecea',label:'No data'}]),...(showOutliers?[{color:ML_OUTLIER_COLOR,label:`ML outlier (${outlierTotal})`}]:[]),...(cellRoutes?[{color:'#257de0',label:'Route: Metro'},{color:'#c44560',label:'Route: Hospital'},{color:'#167b45',label:'Route: Park'}]:[])]}/>
    <Note>{lay.data.label} · {lay.data.stats.count} cells with data, {lay.data.stats.missing} without. {name==='flood_susceptibility'&&'Model-based XGBoost Spatial Block CV susceptibility (0–1 probability). Separate from historical BBMP flood points and not a real-time forecast.'} {name==='opportunity'&&'Analytical opportunity indicator, not proven unmet demand.'} {name==='business_density'&&'Named businesses per km² (500 m circle around the centroid).'} {name==='population'&&'Copernicus GHS-POP 2025 (100 m, Gridded Estimate — R2023A), areal-weighted across all 714 GBA cells.'} Hover any cell for details or click to inspect.</Note></>}
  </div><div>
   {!cell&&!isMlMode&&<Card title={name==='flood_susceptibility'?'Highest susceptibility cells':'Best-scoring cells'}>{best.data?<ol className="rank">{best.data.map(r=><li key={r.id}><button className="link" onClick={()=>setCell(r.id)}>{r.ward} <small>({r.id})</small></button><b>{name==='flood_susceptibility'?`${((r.flood_susceptibility??0)*100).toFixed(1)}%`:ten(r[lay.data.field==='flood'?'residential_adjusted':lay.data.field]??null)}</b></li>)}</ol>:<Loading/>}</Card>}
   {!cell&&isMlMode&&<Card title="ML Archetype overview" sub="Click any flagged outlier below or click a grid cell on the map to inspect its cluster and similar areas.">
    {mlCells.data?<><div className="ml-cluster-pills">{mlCells.data.clusters.map(c=><div key={c.id} className="ml-mini-stat"><ClusterBadge clusterId={c.id} label={c.label}/><b>{c.count} cells</b></div>)}</div>
     <h3>Highest anomaly outliers</h3>
     <ol className="rank">{topMlOutliers.map(r=><li key={r.cell_id}><button className="link" onClick={()=>setCell(r.cell_id)}>{r.ward} <small>({r.cell_id})</small></button><b>{r.anomaly_score.toFixed(4)}</b></li>)}</ol>
     <div className="toolbar"><a className="text-btn" href="#/ml">Open full ML Intelligence view ↗</a></div></>:<Loading/>}
   </Card>}
   {det.loading&&<Loading/>}
   {d&&<>
    <Card title={`Cell ${d.cell.id} · ${d.cell.ward}`} sub={`${d.cell.corporation} corporation · centre ${d.cell.lat}, ${d.cell.lon}`}>
     <div className="kpis two">
      <ScoreTile label="Residential Suitability (risk-adjusted)" value={d.cell.residential_adjusted} sub={d.risk.cap_level?`Flood/drainage risk: ${d.risk.cap_level}`:undefined}/>
      <ScoreTile label={`Commercial · ${d.commercial.category_name}`} value={d.cell.commercial}/>
     </div>
     <div className="kpis two grid-conf-row">
      <ScoreTile label="Data Confidence (separate)" value={d.confidence?.score} sub={d.confidence?.level} tone="conf"/>
      <div className="score-tile">
       <small>DATA COVERAGE</small>
       <div className="score-line"><strong>{Math.round(d.residential.coverage*100)}</strong><span>%</span></div>
       <p>{d.observations?`${d.observations.available_indicators}/${d.observations.total_indicators} indicators · ${d.observations.scored_parameters}/${d.observations.total_parameters} params`:'of weighted indicators'}</p>
      </div>
     </div>
     {d.observations&&<div className="obs-strip" aria-label="Supporting observation counts">
      <div><small>POIs (500 m)</small><b>{fmtValue(d.observations.pois_500m,'')}</b></div>
      <div><small>Facilities (1.5 km)</small><b>{fmtValue(d.observations.facilities_1500m,'')}</b></div>
      <div><small>Flood records</small><b>{fmtValue(d.observations.flood_records,'')}</b></div>
      <div><small>Elevation (mean)</small><b>{d.observations.elevation_m!=null?`${d.observations.elevation_m.toFixed(1)} m`:'—'}</b></div>
      <div><small>Slope · 2011 ov.</small><b>{d.observations.slope_deg!=null?`${d.observations.slope_deg.toFixed(1)}°`:'—'} · {d.observations.census_coverage_pct}%</b></div>
     </div>}
     <div className="toolbar"><button className="secondary" onClick={()=>{setPoint({lat:d.cell.lat,lon:d.cell.lon,name:`${d.cell.ward} (cell ${d.cell.id})`});location.hash='/residential'}}>Full residential assessment →</button><button className="text-btn" onClick={()=>setCell(null)}>Back to {isMlMode?'ML overview':'best cells'}</button></div>
    </Card>

    <Card title="Why did this cell score this?" sub={d.residential_explanation.summary}>
     <div className="two-col">
      <div>
       <h3>Strongest positive factors</h3>
       {d.residential_explanation.positives.length?<ul className="facts good">{d.residential_explanation.positives.map((p:any)=><li key={p.key}><b>{p.name} ({ten(p.score)}/10)</b>{p.strongest&&<span>{p.strongest}</span>}</li>)}</ul>:<p className="muted">No parameter scores 7.0 or higher.</p>}
      </div>
      <div>
       <h3>Factors reducing the score</h3>
       {d.residential_explanation.negatives.length?<ul className="facts bad">{d.residential_explanation.negatives.map((p:any)=><li key={p.key}><b>{p.name} ({ten(p.score)}/10)</b>{p.weakest&&<span>{p.weakest}</span>}</li>)}</ul>:<p className="muted">No parameter scores below 5.0.</p>}
      </div>
     </div>
    </Card>

    <Card title="Road-network routes from this cell" sub="Plot actual road-following paths via Valhalla from this cell centroid to its nearest Metro, Hospital, and Park.">
     <div className="route-controls">
      <RoutingModeSelector mode={routeMode} onChange={m=>{setRouteMode(m);if(cellRoutes)plotCellRoutes(d.cell.lat,d.cell.lon,m)}} disabled={routeBusy}/>
      <button type="button" className="primary" disabled={routeBusy} onClick={()=>plotCellRoutes(d.cell.lat,d.cell.lon,routeMode)}>
       {routeBusy?'Computing routes…':'Plot routes to Metro, Hospital & Park'}
      </button>
      {cellRoutes&&<button type="button" className="text-btn" onClick={()=>setCellRoutes(null)}>Clear routes</button>}
     </div>
     {routeErr&&<ErrorBox>{routeErr}</ErrorBox>}
     {cellRoutes&&<div className="route-cell-results">
      <div className="route-status-bar">
       <RoutingSourceBadge source={cellRoutes.routing_source} isFallback={cellRoutes.is_fallback} cached={cellRoutes.facilities.some(f=>f.cached)}/>
       <span className="fine">{cellRoutes.note}</span>
      </div>
      <div className="route-access-list">
       {cellRoutes.facilities.map(f=><div key={f.key} className="route-access-item">
        <div>
         <small style={{color:CELL_ROUTE_COLORS[f.key]}}>{f.label}</small>
         <b>{f.found?f.name:'None within 8 km'}</b>
        </div>
        <span>{!f.found?'—':f.is_fallback?`${metres(f.straight_line_distance_m)} (straight-line · no time)`:`${metres(f.road_distance_m)} · ~${f.travel_time_min} min${f.cached?' (cached)':''}`}</span>
       </div>)}
      </div>
     </div>}
    </Card>

    <Card title="ML Profile" sub="Cluster archetype, IsolationForest outlier check, and clickable top 5 similar Bengaluru cells.">
     {mlCell.loading&&<p className="fine">Loading ML insights…</p>}
     {mlCell.error&&<p className="fine">ML insights unavailable ({mlCell.error}).</p>}
     {mlCell.data&&<>
      <div className="ml-badges-row"><ClusterBadge clusterId={mlCell.data.cluster_id} label={mlCell.data.cluster_label}/><OutlierBadge isOutlier={mlCell.data.is_outlier} anomalyScore={mlCell.data.anomaly_score}/></div>
      {mlCell.data.is_outlier&&mlCell.data.reason&&<p className="warn ml-reason-box"><b>Outlier driver:</b> {mlCell.data.reason}</p>}
      <h3>Top 5 similar cells</h3>
      <SimilarCellsList cells={mlCell.data.similar_cells} onSelect={s=>setCell(s.cell_id)} note="Click any similar cell to select and pan the map to it."/>
      <div className="toolbar"><a className="text-btn" href="#/ml">Explore ML Intelligence ↗</a></div>
     </>}
    </Card>

    {d.flood_susceptibility&&<FloodSusceptibilityCard lat={d.cell.lat} lon={d.cell.lon} preloaded={d.flood_susceptibility}/>}

    <Card title="Cell indicators"><div className="table-wrap"><table><tbody>{[['Healthcare access',d.cell.healthcare],['Education access',d.cell.education],['Transport access',d.cell.transport],['Environment',d.cell.environment],['Civic infrastructure',d.cell.infrastructure],['Market opportunity',d.cell.opportunity]].map(([k,v])=><tr key={k}><th>{k}</th><td>{ten(v as number)}/10</td></tr>)}
      <tr><th>Flood exposure index</th><td>{fmtValue(d.cell.flood,'')} · <Level level={d.cell.flood_level}/></td></tr><tr><th>Population in cell (GHS-POP 2025)</th><td>{fmtValue(d.cell.population,'')}</td></tr><tr><th>Elevation / Slope</th><td>{d.cell.elevation_m!=null?`${d.cell.elevation_m.toFixed(1)} m (${d.cell.slope_deg?.toFixed(2)}° slope)`:'—'}</td></tr><tr><th>Business density</th><td>{d.cell.business_density} per km²</td></tr><tr><th>Competitors ({d.commercial.category_name})</th><td>{d.cell.competitors??'unavailable'}</td></tr></tbody></table></div></Card>

    <Card title="Neighbouring cells" sub="The eight surrounding cells, where they fall inside GBA."><div className="table-wrap"><table><thead><tr><th>Cell</th><th>Residential</th><th>Commercial</th><th>Flood</th></tr></thead><tbody>
     <tr className="current"><th>This cell</th><td>{ten(d.cell.residential_adjusted)}</td><td>{ten(d.cell.commercial)}</td><td>{d.cell.flood_level}</td></tr>
     {d.neighbours.map((n:any)=><tr key={n.id}><th><button className="link" onClick={()=>setCell(n.id)}>{n.ward}</button></th><td>{ten(n.residential_adjusted)}</td><td>{ten(n.commercial)}</td><td>{n.flood_level||'—'}</td></tr>)}</tbody></table></div></Card>
    <Card title="Factor scores (residential)"><div className="chart"><ResponsiveContainer width="100%" height={230}><BarChart data={d.residential.parameters.map((p:any)=>({name:p.name.split(' ')[0],score:p.score??0,full:p.name}))} layout="vertical"><CartesianGrid horizontal={false} stroke="#e6eeea"/><XAxis type="number" domain={[0,10]}/><YAxis dataKey="name" type="category" width={100} tick={{fontSize:11}}/><Tooltip labelFormatter={(l:any,p:any)=>p?.[0]?.payload.full||l}/><Bar dataKey="score" fill="#23865e" radius={[0,4,4,0]}/></BarChart></ResponsiveContainer></div></Card>
   </>}
  </div></div>
 </Page>
}

// ---------------- What-If simulator --------------------------------------------
type Sc={type:string;[k:string]:any}
const DEFAULTS:Record<string,Sc>={new_hospital:{type:'new_hospital',distance_m:500,count:1},new_school:{type:'new_school',distance_m:400,count:1},transport:{type:'transport',metro_distance_m:700,bus_stops:2,bus_distance_m:300},
 drainage:{type:'drainage',level:1},flood_reduction:{type:'flood_reduction',percent:30},green_space:{type:'green_space',distance_m:300,count:1},water:{type:'water',distance_m:100},
 new_competitor:{type:'new_competitor',distance_m:200,count:1},road:{type:'road',arterial_m:30,road_density:15},catchment:{type:'catchment',percent:20},office_cluster:{type:'office_cluster',distance_m:600,count:2,daytime_workers:3000},parking:{type:'parking',distance_m:200,count:1}}
const FIELDS:Record<string,[string,string,number,number,number][]>={distance_m:[['distance_m','Distance (m)',0,8000,50]],count:[['count','How many',1,20,1]]}
function fieldsFor(s:Sc):[string,string,number,number,number][]{return Object.keys(s).filter(k=>k!=='type').map(k=>[k,{distance_m:'Distance (m)',count:'How many',metro_distance_m:'Metro station distance (m)',bus_stops:'New bus stops',bus_distance_m:'Bus stop distance (m)',level:'Upgrade level (0–1)',percent:'Change (%)',arterial_m:'Distance to arterial road (m)',road_density:'Road density (km/km²)',daytime_workers:'Daytime workers'}[k]||k,0,k==='level'?1:k==='percent'?100:k==='daytime_workers'?50000:8000,k==='level'?.1:1])}
export function Simulator(){
 const {point,setPoint,category,config}=useStudy()
 const [kind,setKind]=useState<'residential'|'commercial'>('residential'),[list,setList]=useState<Sc[]>([DEFAULTS.drainage]),[res,setRes]=useState<any>(null),[err,setErr]=useState(''),[busy,setBusy]=useState(false)
 const types=Object.entries(config?.scenario_types||{}).filter(([,v])=>v.kind===kind||v.kind==='both')
 const body=()=>({lat:point!.lat,lon:point!.lon,name:point!.name,kind,category,scenarios:list})
 const run=async(save=false)=>{setBusy(true);setErr('');try{setRes(await api('/scenarios/simulate','POST',{...body(),save}))}catch(e){setErr((e as Error).message)}finally{setBusy(false)}}
 useEffect(()=>{setRes(null);setList(kind==='residential'?[DEFAULTS.drainage]:[DEFAULTS.new_competitor])},[kind])
 const chart=res?res.original_parameters.map((p:any,i:number)=>({name:p.name.split(' ')[0],Original:p.score,Simulated:res.simulated_parameters[i].score,full:p.name})):[]
 return <Page kicker="WHAT-IF LOCATION SIMULATOR" title="Simulate infrastructure and market changes" lead="Scenarios change the raw indicators. The full model is then re-run; no points are added to the score directly.">
  <Hypothetical/>
  <div className="layout-side"><div><LocationPicker/><IntelMap point={point} onPick={pickHandler(setPoint)} height={280}/>
   <Card title="Scenario set">
    <div className="seg"><button className={kind==='residential'?'on':''} onClick={()=>setKind('residential')}>Residential</button><button className={kind==='commercial'?'on':''} onClick={()=>setKind('commercial')}>Commercial</button></div>
    {kind==='commercial'&&<CategorySelect/>}
    {list.map((s,i)=><div className="scenario" key={i}><div className="toolbar spread"><select value={s.type} onChange={e=>setList(list.map((x,j)=>j===i?DEFAULTS[e.target.value]:x))}>{types.map(([k,v])=><option key={k} value={k}>{v.label}</option>)}</select><button className="text-btn" aria-label="Remove scenario" onClick={()=>setList(list.filter((_,j)=>j!==i))}>Remove</button></div>
     <div className="scenario-fields">{fieldsFor(s).map(([k,label,min,max,step])=><label key={k}>{label}<input type="number" min={min} max={max} step={step} value={s[k]} onChange={e=>setList(list.map((x,j)=>j===i?{...x,[k]:Number(e.target.value)}:x))}/></label>)}</div></div>)}
    {list.length<8&&<button className="secondary" onClick={()=>setList([...list,DEFAULTS[types[0]?.[0]||'drainage']])}>+ Add scenario</button>}
    <div className="toolbar"><button className="primary" disabled={!point||!list.length||busy} onClick={()=>run(false)}>{busy?'Simulating…':'Run simulation'}</button><button className="secondary" disabled={!point||!list.length||busy} onClick={()=>run(true)}>Run & save</button></div>
    {!point&&<Note>Choose a location first.</Note>}{err&&<ErrorBox>{err}</ErrorBox>}</Card></div>
  <div>{!res&&<div className="empty">Configure scenarios and run the simulation.</div>}
   {res&&<>
    <div className="kpis"><ScoreTile label="Original rating" value={res.original.score}/><ScoreTile label="Simulated rating (hypothetical)" value={res.simulated.score} sub={`Change ${res.delta>0?'+':''}${res.delta??'—'}`}/><ScoreTile label="Original risk-adjusted" value={res.original.risk_adjusted}/><ScoreTile label="Simulated risk-adjusted" value={res.simulated.risk_adjusted} sub={`Change ${res.delta_adjusted>0?'+':''}${res.delta_adjusted??'—'}`}/></div>
    <Card title="Original vs simulated parameters" sub="Scores out of 10."><div className="chart"><ResponsiveContainer width="100%" height={280}><BarChart data={chart}><CartesianGrid vertical={false} stroke="#e6eeea"/><XAxis dataKey="name" tick={{fontSize:11}}/><YAxis domain={[0,10]} width={30}/><Tooltip labelFormatter={(l:any,p:any)=>p?.[0]?.payload.full||l}/><Bar dataKey="Original" fill="#257de0" radius={[4,4,0,0]}/><Bar dataKey="Simulated" fill="#f47230" radius={[4,4,0,0]}/></BarChart></ResponsiveContainer>
     <Legend items={[{color:'#257de0',label:'Original'},{color:'#f47230',label:'Simulated (hypothetical)'}]}/></div></Card>
    <Card title="What changed">{res.changes.length?<ul className="facts">{res.changes.map((c:any)=><li key={c.key}><b>{c.name}: {ten(c.original)} → {ten(c.simulated)} ({c.delta>0?'+':''}{c.delta??'newly scored'})</b><span>{c.indicators.map((i:any)=>`${i.label}: ${i.original??'n/a'} → ${i.simulated??'n/a'}`).join('; ')}</span></li>)}</ul>:<p className="muted">No parameter changed. The scenario may be outside saturation limits or data coverage.</p>}
     {res.notes.map((n:string)=><p className="warn" key={n}>{n}</p>)}{res.saved_id&&<Note>Saved as scenario #{res.saved_id}.</Note>}
     <button className="primary" onClick={()=>download('/scenarios/report.pdf',body(),'UrbanLens-scenario.pdf').catch(e=>setErr(e.message))}>↓ Scenario report PDF</button></Card>
    <details className="panel"><summary>Method</summary><pre className="method">{res.method}</pre></details>
   </>}</div></div>
 </Page>
}

// ---------------- Smart site selector ----------------------------------------------
export function SiteSelector(){
 const {config,category,setPoint}=useStudy()
 const [kind,setKind]=useState<'residential'|'commercial'>('residential'),[imp,setImp]=useState<Record<string,number>>({}),[maxRisk,setMaxRisk]=useState('Moderate'),[minCov,setMinCov]=useState(.6),[res,setRes]=useState<any>(null),[err,setErr]=useState(''),[busy,setBusy]=useState(false)
 const params=kind==='residential'?config?.residential||[]:config?.commercial||[]
 useEffect(()=>{setImp({});setRes(null)},[kind])
 const run=async()=>{setBusy(true);setErr('');try{setRes(await api('/recommendations','POST',{kind,category,importance:imp,max_risk:maxRisk||null,min_coverage:minCov}))}catch(e){setErr((e as Error).message)}finally{setBusy(false)}}
 return <Page kicker="SMART SITE SELECTOR" title="Tell us what matters. We find where." lead="Set importance from 0 (ignore) to 5 (critical) for each factor. Every 1 km grid cell is re-scored with your weights and the five best, at least 2 km apart, are returned.">
  <div className="layout-side"><div><Card title="Requirements">
   <div className="seg"><button className={kind==='residential'?'on':''} onClick={()=>setKind('residential')}>Residential</button><button className={kind==='commercial'?'on':''} onClick={()=>setKind('commercial')}>Commercial</button></div>
   {kind==='commercial'&&<CategorySelect/>}
   {params.map(p=><label className="slider" key={p.key}><span>{p.name}<b>{imp[p.key]??1}</b></span><input type="range" min={0} max={5} step={1} value={imp[p.key]??1} onChange={e=>setImp({...imp,[p.key]:Number(e.target.value)})}/></label>)}
   <label>Maximum acceptable flood/drainage risk<select value={maxRisk} onChange={e=>setMaxRisk(e.target.value)}>{['Very Low','Low','Moderate','High','Very High'].map(l=><option key={l}>{l}</option>)}</select></label>
   <label>Minimum data coverage<select value={minCov} onChange={e=>setMinCov(Number(e.target.value))}>{[.5,.6,.7,.8].map(v=><option key={v} value={v}>{v*100}%</option>)}</select></label>
   <button className="primary" disabled={busy} onClick={run}>{busy?'Ranking…':'Find top 5 locations'}</button>{err&&<ErrorBox>{err}</ErrorBox>}</Card></div>
  <div><IntelMap height={380} fit={res?.results.map((r:any)=>[r.lat,r.lon])} overlay={useMemo(()=>({rects:(res?.results||[]).map((r:any)=>({b:r.bounds,color:'#152d35',label:`#${r.rank} ${r.ward}`})),markers:(res?.results||[]).map((r:any)=>({lat:r.lat,lon:r.lon,label:`#${r.rank} ${r.ward} · ${r.score}/10`,color:'#f47230',r:9}))}),[res])}/>
   {res&&<><Note>{res.note} {res.eligible} of {res.total_cells} cells were eligible.</Note>
    {res.results.map((r:any)=><Card key={r.cell} className="result-card"><div className="toolbar spread"><h2>#{r.rank} · {r.ward}</h2><span className="pill big" style={pill(r.score)}>{ten(r.score)}/10</span></div>
     <p className="muted">{r.corporation} corporation · cell {r.cell} · {r.band.label} · coverage {Math.round(r.coverage*100)}% · risk <Level level={r.risk}/>{r.capped?` · capped from ${r.unadjusted}`:''}</p>
     <p>{r.explanation}</p><div className="two-col"><div><h3>Advantages</h3><ul className="plain">{r.advantages.map((x:string)=><li key={x}>{x}</li>)}</ul></div><div><h3>Limitations</h3><ul className="plain">{r.limitations.map((x:string)=><li key={x}>{x}</li>)}</ul></div></div>
     <button className="secondary" onClick={()=>{setPoint({lat:r.lat,lon:r.lon,name:`${r.ward} (cell ${r.cell})`});location.hash=kind==='residential'?'/residential':'/commercial'}}>Open full assessment →</button></Card>)}
    {!res.results.length&&<div className="empty">No cell meets these requirements. Relax the risk or coverage limits.</div>}</>}
  </div></div>
 </Page>
}

// ---------------- Comparison ----------------------------------------------------------
export function ComparePro(){
 const {areas,point,category}=useStudy()
 const [locs,setLocs]=useState<Point[]>(()=>point?[point]:[]),[text,setText]=useState(''),[res,setRes]=useState<any>(null),[err,setErr]=useState(''),[busy,setBusy]=useState(false),[mode,setMode]=useState('residential')
 const matches=text.trim().length<2?[]:areas.filter(a=>(a.name+' '+a.aliases).toLowerCase().includes(text.trim().toLowerCase())).slice(0,6)
 const body=()=>({locations:locs,category})
 const run=async()=>{setBusy(true);setErr('');try{setRes(await api('/comparison','POST',body()))}catch(e){setErr((e as Error).message)}finally{setBusy(false)}}
 const L=res?.locations||[]
 const rp=(a:any,key:string)=>a.result.parameters.find((p:any)=>p.key===key)?.score??null
 const radar=L.length?L[0].residential.result.parameters.map((p:any)=>Object.assign({param:p.name.split(' ')[0]},Object.fromEntries(L.map((l:any)=>[l.name,rp(l.residential,p.key)??0])))):[]
 const rows:[string,(l:any)=>any][]=[['Residential (risk-adjusted)',l=>ten(l.residential.risk_adjusted.score)],['Commercial (risk-adjusted)',l=>ten(l.commercial.risk_adjusted.score)],['Market opportunity',l=>ten(l.commercial.result.opportunity.score)],
  ['Connectivity',l=>ten(rp(l.commercial,'connectivity'))],['Healthcare',l=>ten(rp(l.residential,'healthcare'))],['Education',l=>ten(rp(l.residential,'education'))],['Environment',l=>ten(rp(l.residential,'environment'))],['Flood safety',l=>ten(rp(l.residential,'flood'))],
  ['Residents within 1 km (GHS-POP 2025)',l=>fmtValue(l.residential.features['pop.r1000'],'')],['Competitors',l=>l.commercial.result.competition_level.count??'unavailable'],['Competition level',l=>l.commercial.result.competition_level.level],['Overall risk',l=>l.residential.risk.overall||'—'],['Data confidence',l=>ten(l.residential.confidence.score)]]
 const winner=res?.winners[mode]
 return <Page kicker="LOCATION COMPARISON" title="Compare up to five locations" lead="Residential, commercial and risk results side by side, all out of 10."
  actions={res&&<><button className="secondary" onClick={()=>download('/comparison/export.csv',body(),'UrbanLens-comparison.csv').catch(e=>setErr(e.message))}>↓ CSV</button><button className="primary" onClick={()=>download('/comparison/report.pdf',body(),'UrbanLens-comparison.pdf').catch(e=>setErr(e.message))}>↓ Comparison PDF</button></>}>
  <Card title="Locations"><div className="chips">{locs.map((l,i)=><span className="chip-x" key={i} style={{borderColor:SERIES[i]}}>{l.name}<button aria-label={'Remove '+l.name} onClick={()=>setLocs(locs.filter((_,j)=>j!==i))}>×</button></span>)}</div>
   {locs.length<5&&<div className="search-wrap"><input placeholder="Add a locality…" value={text} onChange={e=>setText(e.target.value)}/>{matches.length>0&&<div className="suggestions">{matches.map(a=><button key={a.id} onClick={()=>{setLocs([...locs,{lat:a.lat,lon:a.lon,name:a.name}]);setText('')}}>{a.name}<small>{a.region}</small></button>)}</div>}</div>}
   {point&&!locs.some(l=>l.lat===point.lat&&l.lon===point.lon)&&locs.length<5&&<button className="text-btn" onClick={()=>setLocs([...locs,point])}>+ Add current study location ({point.name})</button>}
   <CategorySelect/><button className="primary" disabled={locs.length<2||busy} onClick={run}>{busy?'Comparing…':'Compare'}</button><Note>Choose 2–5 locations. <a href="#/compare-facilities">Classic facility-count comparison ↗</a></Note>{err&&<ErrorBox>{err}</ErrorBox>}</Card>
  {busy&&<Loading/>}
  {res&&<>
   <Card title="Comparison mode"><div className="chips">{Object.entries(res.winners).map(([k,w]:any)=><button key={k} className={k===mode?'selected':''} onClick={()=>setMode(k)}>{w.label}</button>)}</div>
    <p className="winner">{winner.winner?<>Highest: <b>{winner.winner}</b>{winner.tie&&' (tied)'}</>:'Not enough data for this mode.'}</p></Card>
   <div className="grid-2"><Card title="Residential profile" sub="Parameter scores out of 10."><div className="chart"><ResponsiveContainer width="100%" height={320}><RadarChart data={radar}><PolarGrid stroke="#dce8e1"/><PolarAngleAxis dataKey="param" tick={{fontSize:11}}/><PolarRadiusAxis domain={[0,10]} tick={{fontSize:9}}/>{L.map((l:any,i:number)=><Radar key={l.name} name={l.name} dataKey={l.name} stroke={SERIES[i]} fill={SERIES[i]} fillOpacity={.08} strokeWidth={2}/>)}<Tooltip/></RadarChart></ResponsiveContainer>
     <Legend items={L.map((l:any,i:number)=>({color:SERIES[i],label:l.name}))}/></div></Card>
    <Card title="Overall ratings"><div className="chart"><ResponsiveContainer width="100%" height={320}><BarChart data={[{k:'Residential',...Object.fromEntries(L.map((l:any)=>[l.name,l.residential.risk_adjusted.score]))},{k:'Commercial',...Object.fromEntries(L.map((l:any)=>[l.name,l.commercial.risk_adjusted.score]))},{k:'Confidence',...Object.fromEntries(L.map((l:any)=>[l.name,l.residential.confidence.score]))}]}><CartesianGrid vertical={false} stroke="#e6eeea"/><XAxis dataKey="k"/><YAxis domain={[0,10]} width={30}/><Tooltip/>{L.map((l:any,i:number)=><Bar key={l.name} dataKey={l.name} fill={SERIES[i]} radius={[4,4,0,0]}/>)}</BarChart></ResponsiveContainer>
     <Legend items={L.map((l:any,i:number)=>({color:SERIES[i],label:l.name}))}/></div></Card></div>
   <IntelMap height={300} fit={L.map((l:any)=>[l.lat,l.lon])} overlay={{markers:L.map((l:any,i:number)=>({lat:l.lat,lon:l.lon,label:l.name,color:SERIES[i],r:9}))}}/>
   <Card title="Comparison table"><div className="table-wrap"><table><thead><tr><th>Indicator</th>{L.map((l:any)=><th key={l.name}>{l.name}</th>)}</tr></thead><tbody>{rows.map(([k,fn])=><tr key={k}><th>{k}</th>{L.map((l:any)=><td key={l.name}>{fn(l)}</td>)}</tr>)}</tbody></table></div></Card>
  </>}
 </Page>
}

// ---------------- AI assistant ---------------------------------------------------------
export function Assistant(){
 const {point,category}=useStudy()
 const status=useApi<any>('/ai-assistant/status')
 const [msgs,setMsgs]=useState<{role:string;text:string;note?:string;facts?:any}[]>([]),[text,setText]=useState(''),[busy,setBusy]=useState(false)
 const end=useRef<HTMLDivElement>(null)
 useEffect(()=>{end.current?.scrollIntoView({block:'nearest'})},[msgs])
 const ask=async(question:string)=>{if(question.trim().length<3)return;setMsgs(m=>[...m,{role:'user',text:question}]);setText('');setBusy(true)
  try{const r=await api<any>('/ai-assistant/chat','POST',{question,context:point?{...point,category}:{category}});setMsgs(m=>[...m,{role:'ai',text:r.answer,note:r.note,facts:r.facts}])}
  catch(e){setMsgs(m=>[...m,{role:'ai',text:(e as Error).message,note:'Error'}])}finally{setBusy(false)}}
 const examples=['Is this location suitable for a family?','What are the major disadvantages of this locality?','Which locality is better for a restaurant, Indiranagar or Jayanagar?','Where should I open a pharmacy?','Why is the residential score low?','Which areas have lower flood vulnerability?','Which grid cells have the best commercial suitability?','What improvements could increase this location\'s suitability?']
 return <Page kicker="URBANLENS AI" title="Ask about any Bengaluru location" lead="Answers are grounded in UrbanLens analytical engines: RSS/CSS suitability, Copernicus GHS-POP 2025 vs Census 2011 growth, ML archetypes, XGBoost flood susceptibility, LightGBM market-gap, and Valhalla road routing. A language model, if configured, may only rephrase these facts.">
  <p className="fine">{status.data?.note} {point?`Context: ${point.name}.`:'Select a study location for questions about "this location".'}</p>
  <div className="chat panel">{!msgs.length&&<div className="chips">{examples.map(x=><button key={x} onClick={()=>ask(x)}>{x}</button>)}</div>}
   {msgs.map((m,i)=><div key={i} className={'msg '+m.role}><div className="bubble">{m.text.split('\n').map((l,j)=><p key={j}>{l}</p>)}</div>{m.note&&<small>{m.note}</small>}{m.facts&&<details><summary>Facts used</summary><pre className="method">{JSON.stringify(m.facts,null,1)}</pre></details>}</div>)}
   {busy&&<div className="msg ai"><div className="bubble">Analysing…</div></div>}<div ref={end}/>
   <form className="chat-input" onSubmit={e=>{e.preventDefault();ask(text)}}><input aria-label="Ask UrbanLens AI" placeholder="Ask a question…" value={text} maxLength={500} onChange={e=>setText(e.target.value)}/><button className="primary" disabled={busy||text.trim().length<3}>Ask</button></form></div>
 </Page>
}

// ---------------- Saved locations ---------------------------------------------------
export function Saved(){
 const {setPoint,setCategory}=useStudy()
 const [rows,setRows]=useState<any[]|null>(null),[err,setErr]=useState(''),[edit,setEdit]=useState<Record<number,string>>({})
 const load=()=>api<any[]>('/saved-locations').then(setRows).catch(e=>setErr(e.message))
 useEffect(()=>{load()},[])
 return <Page kicker="SAVED LOCATIONS" title="Your shortlist and research notes" lead="Saved on this installation against your account, or this browser if you are not signed in.">
  {err&&<ErrorBox>{err}</ErrorBox>}{!rows&&!err&&<Loading>Loading…</Loading>}
  {rows&&!rows.length&&<div className="empty">Nothing saved yet. Use “Save location” on the Residential or Commercial pages.</div>}
  {rows&&rows.length>0&&<><IntelMap height={300} fit={rows.map(r=>[r.lat,r.lon])} overlay={{markers:rows.map(r=>({lat:r.lat,lon:r.lon,label:r.name,color:'#257de0',r:8}))}}/>
   <div className="cards two">{rows.map(r=><Card key={r.id} title={r.name} sub={`${r.kind}${r.category?' · '+r.category:''} · ${r.lat.toFixed(5)}, ${r.lon.toFixed(5)} · saved ${new Date(r.created).toLocaleDateString('en-IN')}`}>
    <label>Research notes<textarea rows={4} maxLength={4000} value={edit[r.id]??r.notes??''} onChange={e=>setEdit({...edit,[r.id]:e.target.value})}/></label>
    <div className="toolbar"><button className="secondary" onClick={async()=>{try{await api('/saved-locations/'+r.id,'PUT',{notes:edit[r.id]??r.notes});load()}catch(e){setErr((e as Error).message)}}}>Save notes</button>
     <button className="secondary" onClick={()=>{setPoint({lat:r.lat,lon:r.lon,name:r.name});if(r.category)setCategory(r.category);location.hash=r.kind==='commercial'?'/commercial':'/residential'}}>Open assessment →</button>
     <button className="text-btn" onClick={async()=>{try{await api('/saved-locations/'+r.id,'DELETE');load()}catch(e){setErr((e as Error).message)}}}>Delete</button></div></Card>)}</div></>}
 </Page>
}

// ---------------- Reports & analytics ---------------------------------------------------
export function Reports({Insights}:{Insights:()=>any}){
 const {point,category}=useStudy()
 const ds=useApi<DatasetDoc[]>('/data-quality/datasets'),tr=useApi<any>('/trends')
 const p=point
 const dsList=ds.data||[]
 const counts=useMemo(()=>({
  active:dsList.filter(d=>d.status==='active').length,
  historical:dsList.filter(d=>d.status==='historical_baseline').length,
  warning:dsList.filter(d=>d.status==='outdated_warning').length,
  unavailable:dsList.filter(d=>d.status==='unavailable').length,
 }),[dsList])
 const ghs=dsList.find(d=>d.key==='ghs_pop_2025')
 const heat=dsList.find(d=>d.key==='heat')
 return <Page kicker="REPORTS AND ANALYTICS" title="Reports, Data Health &amp; Trends" lead="Download reports, audit full dataset provenance and limitations, and see which time-based analyses the data can support.">
  <Card title="Generate reports" sub={p?`For ${p.name}${category?' · category '+category:''}`:'Choose a study location on any page to enable location reports.'}>
   <div className="report-grid">
    {[['Residential Location Intelligence Report',p&&`/api/residential/report.pdf?lat=${p.lat}&lon=${p.lon}&name=${encodeURIComponent(p.name)}`],
      ['Commercial Location Intelligence Report',p&&`/api/commercial/report.pdf?lat=${p.lat}&lon=${p.lon}&name=${encodeURIComponent(p.name)}&category=${category}`],
      ['Business opportunity report',p&&`/api/business-opportunities/report.pdf?lat=${p.lat}&lon=${p.lon}&name=${encodeURIComponent(p.name)}`],
      ['Grid suitability report (PDF)',`/api/grid-intelligence/report.pdf?category=${category}`],['Grid cells (CSV)',`/api/grid-intelligence/cells.csv?category=${category}`]].map(([t,href])=>
      href?<a key={t as string} className="secondary" href={href as string}>↓ {t}</a>:<span key={t as string} className="secondary disabled">{t}</span>)}
    <a className="secondary" href="#/compare">Comparison report → Location Comparison</a><a className="secondary" href="#/simulator">Scenario report → What-If Simulator</a>
   </div><Note>Area buyer briefs and facility CSVs remain on each locality page in Explore Bengaluru.</Note></Card>
  <Card title="Data Health &amp; Provenance Dashboard" sub="Complete provenance, licence, resolution, status, and honest limitations for every active, historical, warning, and unavailable dataset.">
   {ds.data?<>
    <div className="kpis data-health-summary">
     <div className="score-tile"><small>ACTIVE DATASETS</small><div className="score-line"><strong>{counts.active}</strong></div><p>Bundled or live on-demand</p></div>
     <div className="score-tile"><small>HISTORICAL BASELINE</small><div className="score-line"><strong>{counts.historical}</strong></div><p>Census 2011 (15 yrs old)</p></div>
     <div className="score-tile"><small>OUTDATED / UNDATED</small><div className="score-line"><strong>{counts.warning}</strong></div><p>Undated flood/drains, stale AQI</p></div>
     <div className="score-tile"><small>UNAVAILABLE</small><div className="score-line"><strong>{counts.unavailable}</strong></div><p>Explicitly missing (never faked)</p></div>
    </div>
    <div className="data-health-alerts">
     <p className="warn"><b>Outdated &amp; undated sources:</b> Census 2011 is a 15-year-old historical baseline (retained only for literacy &amp; worker ratios). BBMP/KSRSAC flood points and KSRSAC storm drains are undated snapshots; CPCB/KSPCB AQI is a single 6–9 Nov 2026 station snapshot.</p>
     {heat&&<p className="warn"><b>Unavailable dataset ({heat.name}):</b> {heat.limitations} {heat.source}</p>}
     {ghs&&<p className="warn"><b>GHS-POP 2025 allocation caveat:</b> {ghs.limitations}</p>}
    </div>
    <div className="table-wrap" tabIndex={0} role="region" aria-label="Dataset health and provenance table">
     <table>
      <caption className="visually-hidden">UrbanLens dataset health, provenance, resolution, status, and limitations</caption>
      <thead><tr><th scope="col">Dataset &amp; Source</th><th scope="col">Status</th><th scope="col">Published</th><th scope="col">Licence</th><th scope="col">Coverage &amp; Resolution</th><th scope="col">Limitations</th><th scope="col">Confidence</th></tr></thead>
      <tbody>{ds.data.map(d=><tr key={d.key} className={!d.available?'ds-row-off':''}>
       <th scope="row">{d.url.startsWith('http')?<a href={d.url} target="_blank" rel="noreferrer">{d.name} ↗</a>:<a href="#/ml">{d.name} ↗</a>}<small><br/>{d.source}</small></th>
       <td><span className={`status-badge status-${d.status}`}>{d.status_label}</span></td>
       <td>{d.published||d.updated||'Undated'}</td>
       <td>{d.licence}</td>
       <td>{d.coverage}<small><br/>{d.resolution}</small></td>
       <td className="ds-limit-cell">{d.limitations}</td>
       <td>{d.available?ten(d.confidence.score)+'/10':'Unavailable'}</td>
      </tr>)}</tbody>
     </table>
    </div>
   </>:<Loading/>}</Card>
  <Card title="Time-based urban intelligence" sub="A single observation is never shown as a trend. No forecast is shown without a validated model.">
   {tr.data&&<ul className="facts">
    <li><b>Air quality: {tr.data.air[0]?.status}</b><span>{tr.data.air.length} stations, {tr.data.air.reduce((n:number,a:any)=>n+a.observations.length,0)} readings. Load more dated readings into environmental_observations to build trends.</span></li>
    <li><b>Commercial establishments: snapshot history</b><span>{tr.data.facilities.note}</span></li>
    <li><b>Population: {tr.data.population.status}</b><span>{tr.data.population.note}{tr.data.population.growth?` (${tr.data.population.growth.from_year}–${tr.data.population.growth.to_year}: ${tr.data.population.growth.percent_change>0?'+':''}${tr.data.population.growth.percent_change}%, CAGR ${tr.data.population.growth.cagr_pct>0?'+':''}${tr.data.population.growth.cagr_pct}%/yr)`:''}</span></li>
    <li><b>Flood observations: {tr.data.flood.status}</b><span>{tr.data.flood.note}</span></li>
    <li><b>Green cover: {tr.data.green_cover.status}</b><span>{tr.data.green_cover.note}</span></li>
    <li><b>Growth projections: not shown</b><span>{tr.data.forecast.note}</span></li></ul>}
   {tr.data&&<div className="chart"><ResponsiveContainer width="100%" height={240}><BarChart data={tr.data.air.map((a:any)=>({station:a.station,AQI:a.observations.at(-1).value,at:a.observations.at(-1).observed}))}><CartesianGrid vertical={false} stroke="#e6eeea"/><XAxis dataKey="station" tick={{fontSize:10}} interval={0} angle={-20} textAnchor="end" height={60}/><YAxis width={34}/><Tooltip formatter={(v:any,_n:any,p:any)=>[v+' at '+p.payload.at,'AQI']}/><Bar dataKey="AQI" fill="#5e6f8c" radius={[4,4,0,0]}/></BarChart></ResponsiveContainer><Note>Latest AQI per station: a snapshot comparison across stations, not a time trend.</Note></div>}
  </Card>
  <div className="embedded"><Insights/></div>
 </Page>
}
