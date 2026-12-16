import {useEffect,useMemo,useState} from 'react'
import {BarChart,Bar,XAxis,YAxis,Tooltip,ResponsiveContainer,CartesianGrid,Cell} from 'recharts'
import {api} from '../model'
import {Assessment,Card,CategorySelect,ConfidencePanel,ErrorBox,IntelMap,Legend,Level,Loading,LocationPicker,Note,Page,ParameterTable,RiskList,ScoreTile,WhyThisScore,fmtValue,metres,pickHandler,q,riskColor,scoreColor,pill,ten,useApi,useStudy} from './shared'

const go=(p:string)=>{location.hash=p}

function SaveButton({kind}:{kind:'residential'|'commercial'}){
 const {point,category}=useStudy(),[msg,setMsg]=useState('')
 if(!point)return null
 return <><button className="secondary" onClick={async()=>{try{await api('/saved-locations','POST',{name:point.name,lat:point.lat,lon:point.lon,kind,category:kind==='commercial'?category:null,notes:''});setMsg('Saved')}catch(e){setMsg((e as Error).message)}}}>☆ Save location</button>{msg&&<span className="fine">{msg}</span>}</>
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

function NearbyList({items}:{items:{category:string;name:string;metres:number}[]}){
 return <div className="near-grid">{items.slice(0,18).map(n=><div key={n.category}><small>{n.category}</small><b>{n.name}</b><span>{metres(n.metres)}</span></div>)}</div>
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
   <Card title="Datasets" sub="Confidence of each source, out of 10. See Reports & Analytics for full documentation."><div className="ds-grid">{data.datasets.map((d:any)=><div key={d.key} className={d.available?'':'off'}><b>{d.name}</b><span>{d.available?`${ten(d.confidence)}/10 · updated ${d.updated||'undated'}`:'Not available'}</span></div>)}</div></Card>
   <div className="cards three">{[['Residential Intelligence','/residential','Rate a home location out of 10 with reasons.'],['Commercial Intelligence','/commercial','Score a site for a specific business.'],['Smart Site Selector','/site-selector','Find the best places from your requirements.']].map(([t,p,d])=><a key={p} className="feature" href={'#'+p}><h3>{t}</h3><p>{d}</p><b>Open ↗</b></a>)}</div>
  </>}
 </Page>
}

export function Residential(){
 const {point,setPoint}=useStudy()
 const {data:a,error,loading}=useApi<Assessment>(point?'/residential/assess?'+q(point):null)
 return <Page kicker="RESIDENTIAL INTELLIGENCE" title="Residential Suitability Score" lead="Eight weighted parameters, each normalised to 0–10. Serious risks cap the rating so they cannot be hidden by good amenities."
  actions={point&&<><SaveButton kind="residential"/><a className="primary" href={'/api/residential/report.pdf?'+q(point)}>↓ Residential report PDF</a></>}>
  <div className="layout-side"><div><LocationPicker/><IntelMap point={point} onPick={pickHandler(setPoint)} height={360}
   overlay={useMemo(()=>({markers:[...(a?.nearby||[]).slice(0,20).map(n=>({lat:n.lat,lon:n.lon,label:`${n.name} · ${n.category} · ${metres(n.metres)}`,color:'#257de0',r:5})),...(a?.evidence.flood||[]).filter(f=>f.metres<=1500).map(f=>({lat:f.lat,lon:f.lon,label:`${f.name} · ${f.category}`,color:'#f47230',r:6}))]}),[a])}/>
   <Legend items={[{color:'#152d35',label:'Study location'},{color:'#257de0',label:'Nearest facilities'},{color:'#f47230',label:'Published flood records'}]}/></div>
  <div>{!point&&<div className="empty">Choose a locality, click the map, or enter coordinates.</div>}{error&&<ErrorBox>{error}</ErrorBox>}{loading&&<Loading/>}
   {a&&<AssessmentBody a={a} kind="residential"/>}</div></div>
 </Page>
}

function AssessmentBody({a,kind}:{a:Assessment;kind:string}){
 return <>
  <Headline a={a} kind={kind}/>
  {a.location.ward&&<Note>Ward {a.location.ward.number} · {a.location.ward.name} ({a.location.ward.corporation} corporation){a.location.census_ward?` · Census 2011 ward ${a.location.census_ward.ward_no} ${a.location.census_ward.name}`:''}{a.live.used?' · uses live OSM snapshot':''}</Note>}
  <WhyThisScore a={a}/>
  <ParameterTable r={a.result}/>
  <Card title="Risk warnings and screening"><RiskList risk={a.risk}/></Card>
  <Card title="Recommended precautions"><ul className="facts">{a.precautions.map(p=><li key={p}><span>{p}</span></li>)}</ul></Card>
  <Card title="Nearest facilities" sub="Straight-line distance to the nearest named place in each category."><NearbyList items={a.nearby}/></Card>
  <ConfidencePanel c={a.confidence}/>
  <Catchments kind={kind}/>
 </>
}

function Catchments({kind}:{kind:string}){
 const {point}=useStudy(),[show,setShow]=useState(false)
 const {data,error,loading}=useApi<any>(show&&point?`/catchment?lat=${point.lat}&lon=${point.lon}&kind=${kind}`:null)
 const keys=['Healthcare','Education','Groceries','Bus stops','Metro','Food & drink','Pharmacies','Parks & play']
 return <Card title="Catchment analysis" sub="Facilities and Census 2011 population inside walking and driving catchments.">
  {!show?<button className="secondary" onClick={()=>setShow(true)}>Calculate catchments</button>:<>
  {error&&<ErrorBox>{error}</ErrorBox>}{loading&&<Loading>Requesting routing service…</Loading>}
  {data&&<>{data.method!=='network'&&<p className="warn">{data.note}</p>}{data.method==='network'&&<Note>{data.note}</Note>}
   <IntelMap point={point} height={320} fit={data.catchments.at(-1).polygon[0].map(([x,y]:number[])=>[y,x])} overlay={{polygons:data.catchments.map((c:any,i:number)=>({rings:c.polygon,label:c.label,color:['#257de0','#00b894','#6a4ce2','#f47230'][i]}))}}/>
   <Legend items={data.catchments.map((c:any,i:number)=>({color:['#257de0','#00b894','#6a4ce2','#f47230'][i],label:c.label}))}/>
   <div className="table-wrap"><table><thead><tr><th>Catchment</th><th>Area</th><th>Population (2011)</th>{keys.map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>
    {data.catchments.map((c:any)=><tr key={c.label}><th>{c.label}</th><td>{c.area_km2} km²</td><td>{c.population==null?'unavailable':c.population.toLocaleString('en-IN')}</td>{keys.map(k=><td key={k}>{c.counts[k]}</td>)}</tr>)}</tbody></table></div></>}</>}
 </Card>
}

export function Commercial(){
 const {point,setPoint,category,config}=useStudy()
 const {data:a,error,loading}=useApi<Assessment>(point?`/commercial/assess?${q(point)}&category=${category}`:null)
 const cat=config?.categories.find(c=>c.key===category)
 const comp=a?.competitors_nearby
 return <Page kicker="COMMERCIAL INTELLIGENCE" title="Commercial Suitability Score" lead="An independent engine with weights for each business category. It does not estimate revenue, customer counts or the chance of success."
  actions={point&&<><SaveButton kind="commercial"/><a className="primary" href={`/api/commercial/report.pdf?${q(point)}&category=${category}`}>↓ Commercial report PDF</a></>}>
  <div className="layout-side"><div><LocationPicker/><CategorySelect/>
   {cat&&<Note>Weights: {Object.entries(cat.weights).map(([k,v])=>`${k} ${v}%`).join(' · ')}. Competitors: {cat.competitors.join(', ')||'none defined'}.{cat.notes?' '+cat.notes:''}</Note>}
   <IntelMap point={point} onPick={pickHandler(setPoint)} height={360} overlay={useMemo(()=>({markers:[...(comp?.competitors||[]).map(c=>({lat:c.lat,lon:c.lon,label:`Competitor: ${c.name} · ${metres(c.metres)}`,color:'#ec4647',r:5})),...(comp?.complementary||[]).map(c=>({lat:c.lat,lon:c.lon,label:`Complementary: ${c.name} (${c.category})`,color:'#257de0',r:5}))]}),[comp])}/>
   <Legend items={[{color:'#ec4647',label:'Competitors'},{color:'#257de0',label:'Complementary businesses'}]}/></div>
  <div>{!point&&<div className="empty">Choose a location and a business category.</div>}{error&&<ErrorBox>{error}</ErrorBox>}{loading&&<Loading/>}
   {a&&<>
    <Headline a={a} kind="commercial"/>
    <div className="kpis three">
     <ScoreTile label="Market opportunity indicator" value={a.result.opportunity?.score} sub={a.result.opportunity?.label}/>
     <div className="score-tile"><small>COMPETITION LEVEL</small><div className="score-line"><strong className="word">{a.result.competition_level?.level}</strong></div><p>{a.result.competition_level?.note}</p></div>
     <div className="score-tile"><small>CUSTOMER CATCHMENT (CENSUS 2011)</small><div className="score-line"><strong>{fmtValue(a.features['pop.r1000'],'')}</strong></div><p>residents within 1 km · {fmtValue(a.features['workers.r1000'],'')} workers</p></div></div>
    <Note>{a.result.opportunity?.note}</Note>
    <WhyThisScore a={a}/><ParameterTable r={a.result}/>
    <div className="grid-2"><Card title="Nearest competitors">{comp?.competitors.length?<ul className="plain">{comp.competitors.slice(0,12).map(c=><li key={c.name+c.lat}><b>{c.name}</b><span>{c.category} · {metres(c.metres)}</span></li>)}</ul>:<p className="muted">{a.result.category_features?.['comp.count']==null?'Competitor data is not available for this category in the bundled extract. Refresh the locality from OpenStreetMap to add live tags.':'No mapped competitors within 1 km.'}</p>}</Card>
     <Card title="Complementary businesses (500 m)">{comp?.complementary.length?<ul className="plain">{comp.complementary.slice(0,12).map(c=><li key={c.name+c.lat}><b>{c.name}</b><span>{c.category} · {metres(c.metres)}</span></li>)}</ul>:<p className="muted">None mapped within 500 m.</p>}</Card></div>
    <Card title="Infrastructure limitations and risk"><RiskList risk={a.risk}/></Card>
    <Card title="Recommended checks"><ul className="facts">{a.precautions.map(p=><li key={p}><span>{p}</span></li>)}</ul></Card>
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
    <Card title="Risk indicators"><RiskList risk={data.risk}/></Card>
    <Card title="Risk-adjusted rating rule" sub="The rating is limited by the worst flood, waterlogging or drainage level so serious risks are never averaged away.">
     <ul className="facts">{Object.entries(data.caps).filter(([k])=>!k.startsWith('_')).map(([k,v])=><li key={k}><b>{k}</b><span>rating capped at {String(v)}/10</span></li>)}</ul></Card>
    <Card title="Evidence types used"><ul className="facts">{Object.entries(data.evidence_types).map(([k,v])=><li key={k}><b>{String(v)}</b><span>{k==='model_prediction'||k==='validated_forecast'?'Not used: no validated model is installed.':k==='unavailable'?'Shown when a dataset is missing.':'Used where marked.'}</span></li>)}</ul></Card>
    <Card title="Published flood records within 3 km">{data.flood_records.length?<ul className="plain">{data.flood_records.map((f:any,i:number)=><li key={i}><b>{f.name}</b><span>{f.category} · {metres(f.metres)}</span></li>)}</ul>:<p className="muted">None in the published dataset nearby. Absence of a record is not evidence of safety.</p>}</Card>
   </>}</div></div>
 </Page>
}
export {riskColor}
