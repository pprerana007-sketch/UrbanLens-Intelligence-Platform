import {useEffect,useMemo,useRef,useState} from 'react'
import {BarChart,Bar,XAxis,YAxis,Tooltip,ResponsiveContainer,CartesianGrid,RadarChart,Radar,PolarGrid,PolarAngleAxis,PolarRadiusAxis} from 'recharts'
import {api} from '../model'
import {Card,CategorySelect,ErrorBox,Hypothetical,IntelMap,Legend,Level,Loading,LocationPicker,Note,Page,Point,ScoreTile,download,fmtValue,metres,pickHandler,scoreColor,pill,ten,useApi,useStudy} from './shared'

const SERIES=['#257de0','#f47230','#00b894','#f2a600','#ee7fac']

// ---------------- Grid intelligence --------------------------------------------
const FLOOD=['#fbeee4','#f6d2b5','#eeac7e','#df7f45','#c85a26','#9c3d14']
export function GridPage(){
 const {category,config,setPoint}=useStudy()
 const [name,setName]=useState('residential'),[cell,setCell]=useState<string|null>(null)
 const lay=useApi<any>(`/grid-intelligence/layer?name=${name}&category=${category}`)
 const det=useApi<any>(cell?`/grid-intelligence/cell/${cell}?category=${category}`:null)
 const best=useApi<any[]>(lay.data?`/grid-intelligence/best?field=${lay.data.field==='flood'?'residential_adjusted':lay.data.field}&category=${category}&limit=8`:null)
 const color=useMemo(()=>{if(!lay.data)return()=> '#ccc';const {min,max}=lay.data.stats
  if(lay.data.scale==='0-10')return scoreColor
  if(name==='flood')return (v:number|null)=>v==null?'#e7ecea':FLOOD[Math.min(5,Math.floor(Math.sqrt(v/(max||1))*6))]
  return (v:number|null)=>v==null?'#e7ecea':scoreColor(10*Math.sqrt((v-min)/((max-min)||1)))},[lay.data,name])
 const overlay=useMemo(()=>({cells:lay.data?.cells,colorFor:color,onCell:setCell,selectedCell:cell}),[lay.data,color,cell])
 const d=det.data
 return <Page kicker="GRID INTELLIGENCE" title={`Micro-location analysis on a ${config?.grid_cell_m||1000} m grid`} lead="Square cells in UTM zone 43N (EPSG:32643), kept when the centre falls inside a GBA ward. Each cell is scored at its centroid with the same engine as point assessments."
  actions={<><a className="secondary" href={`/api/grid-intelligence/cells.csv?category=${category}`}>↓ Grid CSV</a><a className="primary" href={`/api/grid-intelligence/report.pdf?name=${name}&category=${category}`}>↓ Grid report PDF</a></>}>
  <div className="toolbar wrap"><div className="chips">{config&&Object.entries(config.grid_layers).map(([k,v])=><button key={k} className={k===name?'selected':''} onClick={()=>setName(k)}>{v}</button>)}</div>{['commercial','opportunity'].includes(name)&&<CategorySelect/>}</div>
  {lay.error&&<ErrorBox>{lay.error}</ErrorBox>}{lay.loading&&<Loading>Loading grid (first build takes about 10 seconds)…</Loading>}
  <div className="layout-side wide-map"><div>
   <IntelMap height={560} overlay={overlay}/>
   {lay.data&&<><Legend items={name==='flood'?[{color:FLOOD[0],label:'Low exposure'},{color:FLOOD[3],label:'Higher'},{color:FLOOD[5],label:'Highest'},{color:'#e7ecea',label:'No data'}]:
     lay.data.scale==='0-10'?[{color:scoreColor(1),label:'0–2.5'},{color:scoreColor(4),label:'2.5–5'},{color:scoreColor(6.5),label:'5–7.5'},{color:scoreColor(9.5),label:'7.5–10'},{color:'#e7ecea',label:'No data'}]:
     [{color:scoreColor(1),label:`Low (${fmtValue(lay.data.stats.min,'')})`},{color:scoreColor(9.5),label:`High (${fmtValue(lay.data.stats.max,'')})`},{color:'#e7ecea',label:'No data'}]}/>
    <Note>{lay.data.label} · {lay.data.stats.count} cells with data, {lay.data.stats.missing} without. {name==='opportunity'&&'Analytical opportunity indicator, not proven unmet demand.'} {name==='business_density'&&'Named businesses per km² (500 m circle around the centroid).'} {name==='population'&&'Census 2011, areal-weighted. Cells outside the 2011 BBMP limit have no data.'} Click a cell for details.</Note></>}
  </div><div>
   {!cell&&<Card title="Best-scoring cells">{best.data?<ol className="rank">{best.data.map(r=><li key={r.id}><button className="link" onClick={()=>setCell(r.id)}>{r.ward} <small>({r.id})</small></button><b>{ten(r[lay.data.field==='flood'?'residential_adjusted':lay.data.field]??null)}</b></li>)}</ol>:<Loading/>}</Card>}
   {det.loading&&<Loading/>}
   {d&&<>
    <Card title={`Cell ${d.cell.id} · ${d.cell.ward}`} sub={`${d.cell.corporation} corporation · centre ${d.cell.lat}, ${d.cell.lon}`}>
     <div className="kpis two"><ScoreTile label="Residential (risk-adjusted)" value={d.cell.residential_adjusted}/><ScoreTile label={`Commercial · ${d.commercial.category_name}`} value={d.cell.commercial}/></div>
     <div className="table-wrap"><table><tbody>{[['Healthcare access',d.cell.healthcare],['Education access',d.cell.education],['Transport access',d.cell.transport],['Environment',d.cell.environment],['Civic infrastructure',d.cell.infrastructure],['Market opportunity',d.cell.opportunity]].map(([k,v])=><tr key={k}><th>{k}</th><td>{ten(v as number)}/10</td></tr>)}
      <tr><th>Flood exposure index</th><td>{fmtValue(d.cell.flood,'')} · <Level level={d.cell.flood_level}/></td></tr><tr><th>Population in cell (2011)</th><td>{fmtValue(d.cell.population,'')}</td></tr><tr><th>Business density</th><td>{d.cell.business_density} per km²</td></tr><tr><th>Competitors ({d.commercial.category_name})</th><td>{d.cell.competitors??'unavailable'}</td></tr></tbody></table></div>
     <div className="toolbar"><button className="secondary" onClick={()=>{setPoint({lat:d.cell.lat,lon:d.cell.lon,name:`${d.cell.ward} (cell ${d.cell.id})`});location.hash='/residential'}}>Full residential assessment →</button><button className="text-btn" onClick={()=>setCell(null)}>Back to best cells</button></div></Card>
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
  ['Residents within 1 km (2011)',l=>fmtValue(l.residential.features['pop.r1000'],'')],['Competitors',l=>l.commercial.result.competition_level.count??'unavailable'],['Competition level',l=>l.commercial.result.competition_level.level],['Overall risk',l=>l.residential.risk.overall||'—'],['Data confidence',l=>ten(l.residential.confidence.score)]]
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
 return <Page kicker="URBANLENS AI" title="Ask about any Bengaluru location" lead="Answers come from the same analytical APIs as the rest of the app. A language model, if configured, may only rephrase those facts, and every number it uses is checked.">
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
 const ds=useApi<any[]>('/data-quality/datasets'),tr=useApi<any>('/trends')
 const p=point
 return <Page kicker="REPORTS AND ANALYTICS" title="Reports, datasets and trends" lead="Download reports, review data provenance and see which time-based analyses the data can support.">
  <Card title="Generate reports" sub={p?`For ${p.name}${category?' · category '+category:''}`:'Choose a study location on any page to enable location reports.'}>
   <div className="report-grid">
    {[['Residential Location Intelligence Report',p&&`/api/residential/report.pdf?lat=${p.lat}&lon=${p.lon}&name=${encodeURIComponent(p.name)}`],
      ['Commercial Location Intelligence Report',p&&`/api/commercial/report.pdf?lat=${p.lat}&lon=${p.lon}&name=${encodeURIComponent(p.name)}&category=${category}`],
      ['Business opportunity report',p&&`/api/business-opportunities/report.pdf?lat=${p.lat}&lon=${p.lon}&name=${encodeURIComponent(p.name)}`],
      ['Grid suitability report (PDF)',`/api/grid-intelligence/report.pdf?category=${category}`],['Grid cells (CSV)',`/api/grid-intelligence/cells.csv?category=${category}`]].map(([t,href])=>
      href?<a key={t as string} className="secondary" href={href as string}>↓ {t}</a>:<span key={t as string} className="secondary disabled">{t}</span>)}
    <a className="secondary" href="#/compare">Comparison report → Location Comparison</a><a className="secondary" href="#/simulator">Scenario report → What-If Simulator</a>
   </div><Note>Area buyer briefs and facility CSVs remain on each locality page in Explore Bengaluru.</Note></Card>
  <Card title="Dataset documentation" sub="Source, dates, coverage, limitations and confidence components. Recency is calculated from today's date.">
   {ds.data?<div className="table-wrap"><table><thead><tr><th>Dataset</th><th>Updated</th><th>Coverage</th><th>Limitations</th><th>Confidence</th></tr></thead><tbody>{ds.data.map(d=><tr key={d.key}><th><a href={d.url} target="_blank" rel="noreferrer">{d.name} ↗</a><small><br/>{d.source}</small></th><td>{d.updated||'undated'}</td><td>{d.coverage}</td><td>{d.limitations}</td><td>{d.available?ten(d.confidence.score)+'/10':'Unavailable'}</td></tr>)}</tbody></table></div>:<Loading/>}</Card>
  <Card title="Time-based urban intelligence" sub="A single observation is never shown as a trend. No forecast is shown without a validated model.">
   {tr.data&&<ul className="facts">
    <li><b>Air quality: {tr.data.air[0]?.status}</b><span>{tr.data.air.length} stations, {tr.data.air.reduce((n:number,a:any)=>n+a.observations.length,0)} readings. Load more dated readings into environmental_observations to build trends.</span></li>
    <li><b>Commercial establishments: snapshot history</b><span>{tr.data.facilities.note}</span></li>
    <li><b>Population: {tr.data.population.status}</b><span>{tr.data.population.note}</span></li>
    <li><b>Flood observations: {tr.data.flood.status}</b><span>{tr.data.flood.note}</span></li>
    <li><b>Green cover: {tr.data.green_cover.status}</b><span>{tr.data.green_cover.note}</span></li>
    <li><b>Growth projections: not shown</b><span>{tr.data.forecast.note}</span></li></ul>}
   {tr.data&&<div className="chart"><ResponsiveContainer width="100%" height={240}><BarChart data={tr.data.air.map((a:any)=>({station:a.station,AQI:a.observations.at(-1).value,at:a.observations.at(-1).observed}))}><CartesianGrid vertical={false} stroke="#e6eeea"/><XAxis dataKey="station" tick={{fontSize:10}} interval={0} angle={-20} textAnchor="end" height={60}/><YAxis width={34}/><Tooltip formatter={(v:any,_n:any,p:any)=>[v+' at '+p.payload.at,'AQI']}/><Bar dataKey="AQI" fill="#5e6f8c" radius={[4,4,0,0]}/></BarChart></ResponsiveContainer><Note>Latest AQI per station: a snapshot comparison across stations, not a time trend.</Note></div>}
  </Card>
  <div className="embedded"><Insights/></div>
 </Page>
}
