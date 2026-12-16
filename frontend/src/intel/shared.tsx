import {createContext,useContext,useEffect,useMemo,useRef,useState,ReactNode} from 'react'
import {BarChart,Bar,XAxis,YAxis,Tooltip,ResponsiveContainer,Cell,CartesianGrid,ReferenceLine} from 'recharts'
import {api,Area,city} from '../model'

// ---------- types ---------------------------------------------------------------
export type Indicator={feature:string;label:string;unit:string;value:number|null;score:number|null;weight:number;available:boolean}
export type Param={key:string;name:string;score:number|null;coverage:number;status:string;weight:number;effective_weight:number;contribution:number|null;points_lost:number|null;indicators:Indicator[];band:{label:string;tone:string}}
export type RiskItem={key:string;name:string;value:number|null;level:string|null;available:boolean;basis:string;basis_label:string;evidence:string}
export type Risk={items:RiskItem[];overall:string|null;cap_level:string|null;unavailable:string[];note:string}
export type Conf={score:number|null;level:string;parameters:{key:string;name:string;coverage:number;dataset_confidence:number;confidence:number}[];datasets:Record<string,{score:number;components:Record<string,number>}>;outdated:{key:string;name:string;updated:string;recency:number}[];incomplete:{key:string;name:string}[];note:string}
export type Result={score:number|null;band:{label:string;tone:string};coverage:number;provisional:boolean;parameters:Param[];insufficient:string[];label:string;kind:string;category?:string;category_name?:string;opportunity?:{score:number|null;label:string;note:string;components?:Record<string,number>};competition_level?:{level:string;count:number|null;note:string};category_features?:Record<string,number|null>;notes?:string|null}
export type Explanation={summary:string;positives:{key:string;name:string;score:number;strongest:string|null}[];negatives:{key:string;name:string;score:number;weakest:string|null}[];insufficient:{key:string;name:string;missing:string[]}[];partial:{key:string;name:string;missing:string[]}[];improvements:{key:string;name:string;change:string|null;delta:number|null;note:string}[];contributions:{key:string;name:string;contribution:number|null;points_lost:number|null;score:number|null;weight:number;effective_weight:number}[];method:string}
export type Near={category:string;name:string;metres:number;lat:number;lon:number;address?:string}
export type Assessment={location:{lat:number;lon:number;name:string;ward:{name:string;number:string;corporation:string}|null;census_ward:{ward_no:number;name:string}|null};kind:string;result:Result;score:number|null;band:{label:string;tone:string};risk:Risk;risk_adjusted:{score:number|null;capped:boolean;reason:string|null;cap:number|null};confidence:Conf;explanation:Explanation;precautions:string[];nearby:Near[];evidence:{flood:{name:string;category:string;metres:number;lat:number;lon:number}[];air:any;population:any};features:Record<string,number|null>;live:{used:boolean};competitors_nearby?:{competitors:Near[];complementary:Near[]}}
export type Category={key:string;name:string;weights:Record<string,number>;competitors:string[];complementary:string[];notes:string|null}
export type ScoringConfig={version:string;bands:{min:number;label:string}[];residential:{key:string;name:string;weight:number}[];commercial:{key:string;name:string}[];categories:Category[];risk_levels:string[];scenario_types:Record<string,{kind:string;label:string}>;grid_layers:Record<string,string>;grid_cell_m:number}
export type Point={lat:number;lon:number;name:string}

// ---------- shared state -------------------------------------------------------------
type Ctx={point:Point|null;setPoint:(p:Point)=>void;category:string;setCategory:(c:string)=>void;config:ScoringConfig|null;areas:Area[]}
const StudyContext=createContext<Ctx>(null as any)
export function StudyProvider({children,areas}:{children:ReactNode;areas:Area[]}){
 const read=(k:string)=>{try{return JSON.parse(localStorage.getItem(k)||'null')}catch{return null}}
 const [point,setP]=useState<Point|null>(()=>read('urbanlens-point'))
 const [category,setC]=useState<string>(()=>read('urbanlens-category')||'pharmacy')
 const [config,setConfig]=useState<ScoringConfig|null>(null)
 useEffect(()=>{api<ScoringConfig>('/config/scoring').then(setConfig).catch(()=>{})},[])
 const setPoint=(p:Point)=>{setP(p);try{localStorage.setItem('urbanlens-point',JSON.stringify(p))}catch{}}
 const setCategory=(c:string)=>{setC(c);try{localStorage.setItem('urbanlens-category',JSON.stringify(c))}catch{}}
 return <StudyContext.Provider value={{point,setPoint,category,setCategory,config,areas}}>{children}</StudyContext.Provider>
}
export const useStudy=()=>useContext(StudyContext)
export const q=(p:Point,extra='')=>`lat=${p.lat}&lon=${p.lon}&name=${encodeURIComponent(p.name)}${extra}`

export function useApi<T>(path:string|null){
 const [data,setData]=useState<T|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(false)
 useEffect(()=>{if(!path){setData(null);return}let live=true;setLoading(true);setError('')
  api<T>(path).then(d=>{if(live)setData(d)}).catch(e=>{if(live){setError(e.message);setData(null)}}).finally(()=>{if(live)setLoading(false)})
  return()=>{live=false}},[path])
 return {data,error,loading}
}

// ---------- formatting -----------------------------------------------------------
export const ten=(v:number|null|undefined)=>v==null?'—':v.toFixed(1)
export const metres=(m:number|null|undefined)=>m==null?'—':m>=1000?(m/1000).toFixed(1)+' km':Math.round(m)+' m'
export function fmtValue(v:number|null,unit:string){if(v==null)return 'unavailable';if(unit==='m')return metres(v);return new Intl.NumberFormat('en-IN',{maximumFractionDigits:v<10?2:0}).format(v)+(unit?' '+unit:'')}
// sequential single-hue ramp (light→dark green) for scores; text label always accompanies
const RAMP=['#e3f1ea','#c5e3d3','#9fd1b8','#72ba99','#46a07a','#23865e','#0d6c4a','#07553a']
export function scoreColor(v:number|null|undefined){if(v==null)return '#e7ecea';return RAMP[Math.min(RAMP.length-1,Math.floor(v/10*RAMP.length))]}
export const pill=(v:number|null|undefined)=>({background:scoreColor(v),color:v!=null&&v>=6.25?'#fff':'#0c2f25'})
const RISK_RAMP:Record<string,string>={'Very Low':'#eef3f1','Low':'#f6e3c9','Moderate':'#f0bd84','High':'#df7f45','Very High':'#b4441f'}
export const riskColor=(l:string|null)=>l?RISK_RAMP[l]:'#e7ecea'

// ---------- components -------------------------------------------------------------
export function Page({kicker,title,lead,children,actions}:{kicker:string;title:string;lead?:string;children:ReactNode;actions?:ReactNode}){
 return <div className="intel-page"><div className="intel-head"><div><p className="kicker"><i/>{kicker}</p><h1 className="page-title">{title}</h1>{lead&&<p className="lead">{lead}</p>}</div>{actions&&<div className="toolbar">{actions}</div>}</div>{children}</div>
}
export function Card({title,sub,children,className=''}:{title?:string;sub?:string;children:ReactNode;className?:string}){
 return <section className={'panel '+className}>{title&&<h2>{title}</h2>}{sub&&<p className="sub muted">{sub}</p>}{children}</section>
}
export const Note=({children}:{children:ReactNode})=><p className="fine">{children}</p>
export const Loading=({children='Running analysis…'}:{children?:ReactNode})=><div className="empty" role="status">{children}</div>
export const ErrorBox=({children}:{children:ReactNode})=><p className="alert" role="alert">{children}</p>
export function Hypothetical(){return <div className="hypo" role="note"><b>HYPOTHETICAL</b> Simulated results re-run the scoring model with changed inputs. They are not predictions.</div>}

export function ScoreTile({label,value,sub,tone}:{label:string;value:number|null|undefined;sub?:string;tone?:'score'|'conf'}){
 return <div className={'score-tile '+(tone||'score')}><small>{label}</small><div className="score-line"><strong>{ten(value)}</strong><span>/10</span></div>
  <div className="meter" aria-hidden="true"><i style={{width:(value??0)*10+'%',background:tone==='conf'?'#5e6f8c':scoreColor(value)}}/></div>{sub&&<p>{sub}</p>}</div>
}
export function Level({level}:{level:string|null}){return <span className="level" style={{background:riskColor(level),color:level==='Very High'||level==='High'?'#fff':'#3d2a1a'}}>{level||'Unavailable'}</span>}

export function ContributionChart({exp}:{exp:Explanation}){
 const rows=exp.contributions.filter(c=>c.score!=null).map(c=>({name:c.name.replace(' and ',' & '),Contribution:c.contribution,'Points lost':c.points_lost,score:c.score,weight:c.effective_weight}))
 return <div className="chart"><ResponsiveContainer width="100%" height={Math.max(220,rows.length*36)}>
  <BarChart data={rows} layout="vertical" margin={{left:8,right:16}} barCategoryGap={6}>
   <CartesianGrid horizontal={false} stroke="#e6eeea"/><XAxis type="number" domain={[0,2.5]} tick={{fontSize:11}}/><YAxis dataKey="name" type="category" width={190} tick={{fontSize:11}}/>
   <Tooltip formatter={(v:any,n:any)=>[Number(v).toFixed(2)+' pts',n]} labelFormatter={(l:any)=>{const r=rows.find(x=>x.name===l);return `${l} · score ${r?.score}/10 · weight ${r?.weight}%`}}/>
   <Bar dataKey="Contribution" stackId="a" fill="#23865e" radius={[0,0,0,0]}/>
   <Bar dataKey="Points lost" stackId="a" fill="#d9e3df" radius={[0,4,4,0]}/>
  </BarChart></ResponsiveContainer>
  <p className="fine">Dark segment = points contributed to the overall score (effective weight × score). Light segment = points lost against a perfect 10. Hover for values.</p></div>
}

export function WhyThisScore({a}:{a:Assessment}){
 const e=a.explanation
 return <Card title="Why this score?" sub={e.summary}>
  <ContributionChart exp={e}/>
  <div className="two-col">
   <div><h3>Contributing positively</h3>{e.positives.length?<ul className="facts good">{e.positives.map(p=><li key={p.key}><b>{p.name} {ten(p.score)}</b>{p.strongest&&<span>{p.strongest}</span>}</li>)}</ul>:<p className="muted">No parameter scores 7 or more.</p>}</div>
   <div><h3>Reducing the rating</h3>{e.negatives.length?<ul className="facts bad">{e.negatives.map(p=><li key={p.key}><b>{p.name} {ten(p.score)}</b>{p.weakest&&<span>{p.weakest}</span>}</li>)}</ul>:<p className="muted">No parameter scores below 5.</p>}</div>
  </div>
  {(e.insufficient.length>0||e.partial.length>0)&&<><h3>Insufficient or partial data</h3><ul className="facts">{e.insufficient.map(p=><li key={p.key}><b>{p.name}: not scored</b><span>Missing {p.missing.join(', ')}. Its weight was redistributed, not counted as zero.</span></li>)}{e.partial.map(p=><li key={p.key}><b>{p.name}: partial</b><span>Scored without {p.missing.join(', ')}</span></li>)}</ul></>}
  {e.improvements.length>0&&<><h3>What could improve suitability</h3><ul className="facts">{e.improvements.map(i=><li key={i.key}><b>{i.name}</b><span>{i.change?`${i.change} → ${i.note}`:i.note}</span></li>)}</ul><Note>Each estimate re-runs the same model with that single hypothetical change.</Note></>}
  <Note>{e.method}</Note>
 </Card>
}

export function ParameterTable({r}:{r:Result}){
 return <Card title="Parameter breakdown" sub="Scores out of 10. Effective weight is the configured weight after redistributing parameters without data.">
  <div className="table-wrap"><table><thead><tr><th>Parameter</th><th>Score</th><th>Weight</th><th>Coverage</th><th>Indicators</th></tr></thead><tbody>
  {r.parameters.map(p=><tr key={p.key}><th>{p.name}</th><td><span className="pill" style={pill(p.score)}>{ten(p.score)}</span>{p.score==null&&<small> insufficient data</small>}</td><td>{p.weight}%{p.effective_weight!==p.weight&&p.score!=null?` → ${p.effective_weight}%`:''}</td><td>{Math.round(p.coverage*100)}%</td>
   <td><details><summary>{p.indicators.length} indicators</summary><ul className="ind">{p.indicators.map(i=><li key={i.feature}>{i.label}: <b>{fmtValue(i.value,i.unit)}</b> → {i.score==null?'no data':i.score+'/10'}</li>)}</ul></details></td></tr>)}
  </tbody></table></div></Card>
}

export function RiskList({risk}:{risk:Risk}){
 return <div className="risk-list">{risk.items.map(i=><div className="risk-row" key={i.key}><div><b>{i.name}</b><small>{i.basis_label}</small></div><Level level={i.level}/><p>{i.evidence}</p></div>)}<Note>{risk.note}</Note></div>
}

export function ConfidencePanel({c}:{c:Conf}){
 return <Card title="Data confidence" sub={c.note}>
  <ScoreTile label="Data Confidence Score" value={c.score} sub={c.level} tone="conf"/>
  <div className="table-wrap"><table><thead><tr><th>Dataset</th><th>Confidence</th><th>Completeness</th><th>Reliability</th><th>Recency</th><th>Positional</th><th>Coverage here</th></tr></thead><tbody>
   {Object.entries(c.datasets).map(([k,d])=><tr key={k}><th>{k}</th><td>{ten(d.score)}</td>{['completeness','reliability','recency','positional','coverage'].map(x=><td key={x}>{Math.round(d.components[x]*100)}%</td>)}</tr>)}
  </tbody></table></div>
  {c.outdated.length>0&&<p className="warn">Outdated: {c.outdated.map(d=>`${d.name} (updated ${d.updated})`).join('; ')}</p>}
  {c.incomplete.length>0&&<p className="warn">Incomplete here: {c.incomplete.map(d=>d.name).join('; ')}</p>}
 </Card>
}

// ---------- map -----------------------------------------------------------------------
declare global{interface Window{L:any}}
export type Overlay={cells?:{id:string;b:[[number,number],[number,number]];v:number|null}[];colorFor?:(v:number|null)=>string;onCell?:(id:string)=>void;selectedCell?:string|null;
 markers?:{lat:number;lon:number;label:string;color?:string;r?:number}[];polygons?:{rings:number[][][];color:string;label:string}[];rects?:{b:[[number,number],[number,number]];color:string;label:string}[]}
export function IntelMap({point,onPick,overlay={},height=430,fit}:{point?:Point|null;onPick?:(lat:number,lon:number)=>void;overlay?:Overlay;height?:number;fit?:[number,number][]}){
 const host=useRef<HTMLDivElement>(null),map=useRef<any>(null),layer=useRef<any>(null),pick=useRef(onPick),[tileErr,setTileErr]=useState(false)
 pick.current=onPick
 useEffect(()=>{const L=window.L;if(!L||!host.current)return
  const m=L.map(host.current,{scrollWheelZoom:false,preferCanvas:true}).setView(point?[point.lat,point.lon]:city,point?13:11)
  const t=L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; OpenStreetMap contributors'}).addTo(m)
  t.on('tileerror',()=>setTileErr(true));t.on('tileload',()=>setTileErr(false))
  m.on('click',(e:any)=>pick.current?.(e.latlng.lat,e.latlng.lng))
  layer.current=L.layerGroup().addTo(m);map.current=m
  const ro=new ResizeObserver(()=>m.invalidateSize());ro.observe(host.current)
  return()=>{ro.disconnect();m.remove()}},[])
 useEffect(()=>{const L=window.L,g=layer.current;if(!L||!g)return;g.clearLayers()
  const renderer=L.canvas({padding:.3})
  overlay.cells?.forEach(c=>{const sel=c.id===overlay.selectedCell
   L.rectangle(c.b,{renderer,weight:sel?2.5:.4,color:sel?'#152d35':'#ffffff',fillColor:overlay.colorFor?overlay.colorFor(c.v):'#ccc',fillOpacity:c.v==null?.25:.72})
    .bindTooltip(c.v==null?'No data':String(c.v)).on('click',(e:any)=>{L.DomEvent.stopPropagation(e);overlay.onCell?.(c.id)}).addTo(g)})
  overlay.rects?.forEach(r=>L.rectangle(r.b,{weight:2,color:r.color,fillOpacity:.15}).bindTooltip(r.label).addTo(g))
  overlay.polygons?.forEach(p=>L.polygon(p.rings.map(r=>r.map(([x,y])=>[y,x])),{weight:2,color:p.color,fillOpacity:.06}).bindTooltip(p.label).addTo(g))
  overlay.markers?.forEach(mk=>L.circleMarker([mk.lat,mk.lon],{radius:mk.r||6,color:'#fff',weight:2,fillColor:mk.color||'#0d6f57',fillOpacity:.95}).bindTooltip(mk.label).addTo(g))
  if(point)L.circleMarker([point.lat,point.lon],{radius:9,color:'#fff',weight:3,fillColor:'#152d35',fillOpacity:1}).bindTooltip(point.name).addTo(g)
 },[overlay,point])
 useEffect(()=>{if(map.current&&point)map.current.setView([point.lat,point.lon],Math.max(map.current.getZoom(),13))},[point?.lat,point?.lon])
 useEffect(()=>{if(map.current&&fit&&fit.length>1)map.current.fitBounds(fit,{padding:[30,30],maxZoom:14})},[JSON.stringify(fit)])
 if(!window.L)return <div className="empty">Map library unavailable. Enter coordinates instead.</div>
 return <div className="intel-map" style={{height}}><div ref={host} className="leaflet-host"/>{tileErr&&<span className="map-note">BASEMAP UNAVAILABLE · OVERLAYS ACTIVE</span>}</div>
}

export function Legend({items}:{items:{color:string;label:string}[]}){return <div className="legend">{items.map(i=><span key={i.label}><i style={{background:i.color}}/>{i.label}</span>)}</div>}

// ---------- location picker -----------------------------------------------------------
export function LocationPicker({compact}:{compact?:boolean}){
 const {point,setPoint,areas}=useStudy()
 const [text,setText]=useState(''),[open,setOpen]=useState(false),[lat,setLat]=useState(''),[lon,setLon]=useState(''),[err,setErr]=useState('')
 const matches=useMemo(()=>{const n=text.trim().toLowerCase();return n.length<2?[]:areas.filter(a=>(a.name+' '+a.aliases).toLowerCase().includes(n)).slice(0,8)},[text,areas])
 return <div className={'picker '+(compact?'compact':'')}>
  <div className="picker-current"><small>STUDY LOCATION</small><b>{point?point.name:'None selected'}</b>{point&&<span>{point.lat.toFixed(5)}° N, {point.lon.toFixed(5)}° E</span>}</div>
  <div className="search-wrap"><input aria-label="Search a locality" placeholder="Search a locality or ward…" value={text} onFocus={()=>setOpen(true)} onBlur={()=>setTimeout(()=>setOpen(false),150)} onChange={e=>{setText(e.target.value);setOpen(true)}}/>
   {open&&matches.length>0&&<div className="suggestions">{matches.map(a=><button key={a.id} onMouseDown={e=>e.preventDefault()} onClick={()=>{setPoint({lat:a.lat,lon:a.lon,name:a.name});setText('');setOpen(false)}}>{a.name}<small>{a.region}</small></button>)}</div>}</div>
  <form className="coords" onSubmit={e=>{e.preventDefault();const y=Number(lat),x=Number(lon);if(!(y>=12.72&&y<=13.23&&x>=77.38&&x<=77.95)){setErr('Enter coordinates inside Bengaluru (12.72–13.23 N, 77.38–77.95 E).');return}setErr('');setPoint({lat:y,lon:x,name:`Pin ${y.toFixed(4)}, ${x.toFixed(4)}`})}}>
   <input aria-label="Latitude" placeholder="Lat" value={lat} onChange={e=>setLat(e.target.value)} inputMode="decimal"/><input aria-label="Longitude" placeholder="Lon" value={lon} onChange={e=>setLon(e.target.value)} inputMode="decimal"/><button className="secondary">Use pin</button></form>
  {err&&<ErrorBox>{err}</ErrorBox>}<Note>Or click anywhere on the map.</Note>
 </div>
}
export function CategorySelect(){
 const {category,setCategory,config}=useStudy()
 return <label className="cat-select">Business category<select value={category} onChange={e=>setCategory(e.target.value)}>{config?.categories.map(c=><option key={c.key} value={c.key}>{c.name}</option>)}</select></label>
}
export function pickHandler(setPoint:(p:Point)=>void){return (lat:number,lon:number)=>{if(lat>=12.72&&lat<=13.23&&lon>=77.38&&lon<=77.95)setPoint({lat,lon,name:`Pin ${lat.toFixed(4)}, ${lon.toFixed(4)}`})}}
export async function download(path:string,body:unknown,name:string){
 const res=await fetch('/api'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
 if(!res.ok)throw new Error('Report could not be generated.')
 const url=URL.createObjectURL(await res.blob()),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),2000)
}
