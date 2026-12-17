import {createContext,useContext,useEffect,useMemo,useRef,useState,ReactNode} from 'react'
import {BarChart,Bar,XAxis,YAxis,Tooltip,ResponsiveContainer,Cell,CartesianGrid,ReferenceLine} from 'recharts'
import {api,Area,city,DueDiligenceChecklist,MLCommercialGap,MLFloodSusceptibility,MLShapDriver,MLSimilarCell,PopulationProvenance,RoutingMode,RoutingSource,SensitivityAnalysis,WaterInfrastructureStatus} from '../model'

// ---------- types ---------------------------------------------------------------
export type Indicator={feature:string;label:string;unit:string;value:number|null;score:number|null;weight:number;available:boolean}
export type Param={key:string;name:string;score:number|null;coverage:number;status:string;weight:number;effective_weight:number;contribution:number|null;points_lost:number|null;indicators:Indicator[];band:{label:string;tone:string}}
export type RiskItem={key:string;name:string;value:number|null;level:string|null;available:boolean;basis:string;basis_label:string;evidence:string}
export type Risk={items:RiskItem[];overall:string|null;cap_level:string|null;unavailable:string[];note:string}
export type Conf={score:number|null;level:string;parameters:{key:string;name:string;coverage:number;dataset_confidence:number;confidence:number}[];datasets:Record<string,{score:number;components:Record<string,number>}>;outdated:{key:string;name:string;updated:string;recency:number}[];incomplete:{key:string;name:string}[];note:string}
export type Result={score:number|null;band:{label:string;tone:string};coverage:number;provisional:boolean;parameters:Param[];insufficient:string[];label:string;kind:string;category?:string;category_name?:string;opportunity?:{score:number|null;label:string;note:string;components?:Record<string,number>};competition_level?:{level:string;count:number|null;note:string};category_features?:Record<string,number|null>;notes?:string|null}
export type Explanation={summary:string;positives:{key:string;name:string;score:number;strongest:string|null}[];negatives:{key:string;name:string;score:number;weakest:string|null}[];insufficient:{key:string;name:string;missing:string[]}[];partial:{key:string;name:string;missing:string[]}[];improvements:{key:string;name:string;change:string|null;delta:number|null;note:string}[];contributions:{key:string;name:string;contribution:number|null;points_lost:number|null;score:number|null;weight:number;effective_weight:number}[];method:string}
export type Near={category:string;name:string;metres:number;lat:number;lon:number;address?:string}
export type Assessment={location:{lat:number;lon:number;name:string;ward:{name:string;number:string;corporation:string}|null;census_ward:{ward_no:number;name:string}|null};kind:string;result:Result;score:number|null;band:{label:string;tone:string};risk:Risk;risk_adjusted:{score:number|null;capped:boolean;reason:string|null;cap:number|null};confidence:Conf;explanation:Explanation;sensitivity_analysis?:SensitivityAnalysis;water_infrastructure?:WaterInfrastructureStatus;config_version?:string;assessed_at?:string;precautions:string[];nearby:Near[];evidence:{flood:{name:string;category:string;metres:number;lat:number;lon:number}[];air:any;population:any;population_provenance?:PopulationProvenance};population_provenance?:PopulationProvenance;features:Record<string,number|null>;live:{used:boolean};competitors_nearby?:{competitors:Near[];complementary:Near[]}}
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
 useEffect(()=>{
  if(!path){setData(null);setError('');setLoading(false);return}
  const ac=new AbortController()
  setLoading(true);setError('')
  api<T>(path,'GET',undefined,ac.signal)
   .then(d=>{if(!ac.signal.aborted)setData(d)})
   .catch(e=>{if(!ac.signal.aborted&&(e as Error)?.name!=='AbortError'){setError((e as Error).message);setData(null)}})
   .finally(()=>{if(!ac.signal.aborted)setLoading(false)})
  return()=>ac.abort()
 },[path])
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

export function ScoringTransparencyPanel({s,confidenceScore}:{s?:SensitivityAnalysis;confidenceScore?:number|null}){
 if(!s)return null
 const impactMap=new Map(s.parameter_impacts.map(i=>[i.key,i]))
 return <details className="panel transparency-details">
  <summary>
   <span className="disclosure-title">Scoring Transparency &amp; Sensitivity</span>
   <span className="disclosure-meta">
    v{s.scoring_version} · ±{s.perturbation_pct}% weight range {s.min_score!=null?`${ten(s.min_score)}–${ten(s.max_score)}/10`:'—'}
    {s.max_delta!=null?` (max Δ ±${s.max_delta.toFixed(2)})`:''}
   </span>
  </summary>
  <div className="transparency-body">
   <div className="terrain-strip">
    <div><small>SCORING VERSION</small><b>v{s.scoring_version}</b></div>
    <div><small>ASSESSED (UTC)</small><b>{new Date(s.assessed_at).toLocaleString('en-IN',{dateStyle:'medium',timeStyle:'short',timeZone:'UTC'})} UTC</b></div>
    <div><small>±{s.perturbation_pct}% WEIGHT RANGE</small><b>{s.min_score!=null?`${ten(s.min_score)} – ${ten(s.max_score)}/10`:'—'}</b></div>
    <div><small>DATA CONFIDENCE (SEPARATE)</small><b>{ten(confidenceScore)}/10</b></div>
   </div>
   <div className="table-wrap" tabIndex={0} role="region" aria-label="Effective parameter weights and ±10% sensitivity">
    <table>
     <caption className="visually-hidden">Configured baseline weights vs missing-data renormalised effective weights</caption>
     <thead>
      <tr>
       <th scope="col">Parameter</th>
       <th scope="col">Baseline</th>
       <th scope="col">Effective</th>
       <th scope="col">Score</th>
       <th scope="col">±{s.perturbation_pct}% range</th>
      </tr>
     </thead>
     <tbody>
      {s.weights.map(w=>{
       const imp=impactMap.get(w.key)
       return <tr key={w.key}>
        <th scope="row">{w.name}</th>
        <td>{w.baseline_weight}%</td>
        <td>{w.scored?`${w.effective_weight}%`:'0% (excluded)'}</td>
        <td>{w.score!=null?`${ten(w.score)}/10`:'insufficient'}</td>
        <td>{imp?`${ten(imp.minus_10_score)} – ${ten(imp.plus_10_score)}`:'—'}</td>
       </tr>
      })}
     </tbody>
    </table>
   </div>
   <p className="fine">Effective weights sum to {s.effective_weight_sum}% across scored parameters (baseline {s.baseline_weight_sum}%).</p>
   <div className="two-col">
    <div>
     <h3>Strongest positive indicators</h3>
     {s.strongest_positive_indicators.length
      ?<ul className="facts good">{s.strongest_positive_indicators.map(i=><li key={i.feature}><b>{i.label} ({ten(i.score)}/10)</b><span>{i.parameter} · {fmtValue(i.value??null,i.unit||'')}</span></li>)}</ul>
      :<p className="muted">No individual indicator scores 7.0 or above.</p>}
    </div>
    <div>
     <h3>Strongest negative indicators</h3>
     {s.strongest_negative_indicators.length
      ?<ul className="facts bad">{s.strongest_negative_indicators.map(i=><li key={i.feature}><b>{i.label} ({ten(i.score)}/10)</b><span>{i.parameter} · {fmtValue(i.value??null,i.unit||'')}</span></li>)}</ul>
      :<p className="muted">No individual indicator scores below 5.0.</p>}
    </div>
   </div>
   {s.missing_indicators.length>0&&<>
    <h3>Missing indicators (excluded, never counted as zero)</h3>
    <ul className="facts">{s.missing_indicators.map(i=><li key={i.feature}><b>{i.label}</b><span>{i.parameter} ({i.parameter_status})</span></li>)}</ul>
   </>}
   <p className="fine">{s.confidence_separation_note}</p>
  </div>
 </details>
}

export function WaterInfrastructureCard({water}:{water?:WaterInfrastructureStatus}){
 if(!water)return null
 return <Card title="Water Infrastructure: Mapped Proximity vs Verified Supply" sub="Distinguishes simplified BWSSB pipeline geometry from verified household water connections.">
  <div className="water-grid">
   <div className="water-item">
    <div className="water-item-head">
     <b>Mapped BWSSB Pipeline Proximity</b>
     <span className="status-badge status-active">Proximity Screening</span>
    </div>
    <p>{water.mapped_pipeline_status}</p>
   </div>
   <div className="water-item">
    <div className="water-item-head">
     <b>Household Water Supply / Connection</b>
     <span className="status-badge status-unverified">{water.household_connection_status}</span>
    </div>
    <p>Supply schedule: <b>{water.supply_schedule_status}</b> · Groundwater: <b>{water.groundwater_status}</b></p>
   </div>
  </div>
  <p className="warn ml-notice-box">{water.note} <a href={water.official_portal} target="_blank" rel="noreferrer">BWSSB official portal ↗</a></p>
 </Card>
}

export function DueDiligenceCard({lat,lon}:{lat:number;lon:number}){
 const {data,error,loading}=useApi<DueDiligenceChecklist>(`/due-diligence/checklist?lat=${encodeURIComponent(String(lat))}&lon=${encodeURIComponent(String(lon))}`)
 return <Card title="Property Due-Diligence Checklist" sub="UrbanLens does NOT verify legal ownership, title clearance, khata authenticity, zoning, or building approvals.">
  {loading&&<p className="fine">Loading property due-diligence checklist…</p>}
  {error&&<ErrorBox>{error}</ErrorBox>}
  {data&&<>
   <p className="warn">{data.disclaimer}</p>
   <ul className="dd-list">
    {data.items.map(item=><li key={item.key} className="dd-item">
     <div className="dd-head">
      <div>
       <b>{item.title}</b>
       <small>{item.authority}</small>
      </div>
      <span className="status-badge status-manual">{item.status}</span>
     </div>
     <p>{item.guidance}</p>
     <a href={item.url} target="_blank" rel="noreferrer">Open {item.authority} ↗</a>
    </li>)}
   </ul>
  </>}
 </Card>
}

// ---------- ML shared badges & widgets ------------------------------------------------
const CLUSTER_PALETTE=[
 {swatch:'#4d7084',bg:'#edf2f5',border:'#c3d3dc',text:'#243b4a'},
 {swatch:'#236bc4',bg:'#eaf2fc',border:'#bdd5f4',text:'#144278'},
 {swatch:'#0f7b58',bg:'#e5f4ec',border:'#b3dec7',text:'#084e38'},
 {swatch:'#cb651c',bg:'#fdf1e6',border:'#f0cba8',text:'#7d3b0b'},
 {swatch:'#725aa4',bg:'#f1eef8',border:'#d2c8e8',text:'#3e2d68'},
 {swatch:'#167b45',bg:'#eaf6ee',border:'#bcdccd',text:'#0b4d2a'},
]
export const ML_OUTLIER_COLOR='#c23628'
export function mlClusterStyle(clusterId:number){
 return CLUSTER_PALETTE[Math.abs(clusterId)%CLUSTER_PALETTE.length]
}

export function ClusterBadge({clusterId,label}:{clusterId:number;label:string}){
 const st=mlClusterStyle(clusterId)
 return <span className="ml-badge" style={{background:st.bg,borderColor:st.border,color:st.text}}>
  <i className="ml-swatch" style={{background:st.swatch}} aria-hidden="true"/>{label}
 </span>
}

export function OutlierBadge({isOutlier,anomalyScore}:{isOutlier:boolean;anomalyScore?:number|null}){
 const scoreText=anomalyScore!=null?` · anomaly ${anomalyScore.toFixed(4)}`:''
 if(isOutlier){
  return <span className="ml-badge ml-badge-outlier">
   <i className="ml-swatch" style={{background:ML_OUTLIER_COLOR}} aria-hidden="true"/>Flagged outlier{scoreText}
  </span>
 }
 return <span className="ml-badge ml-badge-normal">Typical profile{scoreText}</span>
}

export function SimilarCellsList({cells,activeCellId,onSelect,note}:{cells:MLSimilarCell[];activeCellId?:string;onSelect?:(cell:MLSimilarCell)=>void;note?:string}){
 if(!cells.length)return <p className="muted">No similar cells returned.</p>
 return <div className="ml-sim-list">
  {note&&<p className="fine">{note}</p>}
  <ul>
   {cells.map(c=>{
    const pct=Math.max(0,Math.min(100,c.similarity*100))
    const active=activeCellId===c.cell_id
    return <li key={c.cell_id} className={active?'active':''}>
     {onSelect?<button type="button" className="ml-sim-btn" onClick={()=>onSelect(c)}>
      <div className="ml-sim-main"><b>{c.ward}</b><small>Cell {c.cell_id} · {c.corporation}</small></div>
      <div className="ml-sim-score"><span>{pct.toFixed(1)}% match</span><div className="meter" aria-hidden="true"><i style={{width:pct+'%',background:'#0f7b58'}}/></div></div>
     </button>:<div className="ml-sim-row">
      <div className="ml-sim-main"><b>{c.ward}</b><small>Cell {c.cell_id} · {c.corporation}</small></div>
      <div className="ml-sim-score"><span>{pct.toFixed(1)}% match</span><div className="meter" aria-hidden="true"><i style={{width:pct+'%',background:'#0f7b58'}}/></div></div>
     </div>}
    </li>
   })}
  </ul>
 </div>
}

// ---------- Routing & Population Provenance shared widgets ----------------------------
export function RoutingModeSelector({mode,onChange,disabled}:{mode:RoutingMode;onChange:(m:RoutingMode)=>void;disabled?:boolean}){
 const modes:[RoutingMode,string][]=[['walk','Walk'],['drive','Drive'],['bicycle','Cycle']]
 return <div className="seg route-mode-seg" role="group" aria-label="Routing travel mode">
  {modes.map(([m,label])=><button key={m} type="button" className={mode===m?'on':''} aria-pressed={mode===m} disabled={disabled} onClick={()=>onChange(m)}>{label}</button>)}
 </div>
}

export function RoutingSourceBadge({source,isFallback,cached}:{source:RoutingSource|string|null|undefined;isFallback?:boolean;cached?:boolean}){
 if(!source)return null
 const fallback=isFallback||source==='straight_line_fallback'||source==='mixed'
 if(fallback){
  return <span className="route-badge route-badge-fallback" role="status">
   <i className="ml-swatch" style={{background:'#c67d23'}} aria-hidden="true"/>Straight-Line Fallback (Offline)
  </span>
 }
 return <span className="route-badge route-badge-network" role="status">
  <i className="ml-swatch" style={{background:'#0f7b58'}} aria-hidden="true"/>Road Network (OSM/Valhalla){cached?' · cached':''}
 </span>
}

export function PopulationProvenanceBadges({prov}:{prov?:PopulationProvenance|null}){
 if(!prov)return null
 const c11=prov.epochs?.find(e=>e.dataset_key==='census2011')
 const epNum=prov.epoch??prov.year
 return <div className="pop-prov-block">
  <div className="ml-badges-row">
   <span className={'pop-badge '+(prov.is_estimated?'pop-badge-est':'pop-badge-obs')}>
    <i className="ml-swatch" style={{background:prov.is_estimated?'#cb651c':'#0f7b58'}} aria-hidden="true"/>
    {prov.observed_vs_estimated}
   </span>
   {epNum&&<span className="pop-badge pop-badge-year">epoch: {epNum}</span>}
   {prov.published&&<span className="pop-badge pop-badge-label">published: {prov.published}</span>}
   <span className="pop-badge pop-badge-label">{prov.provenance_label}</span>
   {c11&&prov.dataset_key!=='census2011'&&<span className="pop-badge pop-badge-obs">{c11.provenance_label}</span>}
  </div>
  <p className="fine pop-prov-meta">{prov.note}{prov.growth?` · Matched-footprint growth (${prov.growth.from_year}–${prov.growth.to_year}): ${prov.growth.percent_change>0?'+':''}${prov.growth.percent_change}% (CAGR ${prov.growth.cagr_pct>0?'+':''}${prov.growth.cagr_pct}%/yr)`:''}</p>
 </div>
}

const FLOOD_BAND_STYLE:Record<string,{bg:string;border:string;text:string}>={
 Low:{bg:'#e5f4ec',border:'#b3dec7',text:'#084e38'},
 Moderate:{bg:'#fdf1e6',border:'#f0cba8',text:'#7d3b0b'},
 Elevated:{bg:'#fce7d6',border:'#e8a878',text:'#8a3908'},
 High:{bg:'#fdeceb',border:'#f1b8b2',text:'#8c2319'},
}
const GAP_STATUS_STYLE:Record<string,{bg:string;border:string;text:string}>={
 'Underserved Opportunity':{bg:'#e5f4ec',border:'#b3dec7',text:'#084e38'},
 'Balanced Market':{bg:'#eef3f8',border:'#c8d8e8',text:'#1c3d5e'},
 Saturated:{bg:'#fdf1e6',border:'#f0cba8',text:'#7d3b0b'},
 unsupported:{bg:'#f4f6f5',border:'#d2dcd7',text:'#4b625d'},
}

function ShapDriversList({drivers,posLabel,negLabel}:{drivers:MLShapDriver[];posLabel:string;negLabel:string}){
 if(!drivers.length)return null
 const maxAbs=Math.max(...drivers.map(d=>Math.abs(d.shap_impact)),0.01)
 return <ul className="shap-list">
  {drivers.map(d=>{
   const pos=d.shap_impact>=0
   const widthPct=Math.min(100,Math.max(8,Math.abs(d.shap_impact)/maxAbs*100))
   return <li key={d.feature} className="shap-row">
    <div className="shap-head">
     <b>{d.label}{d.value!=null?`: ${new Intl.NumberFormat('en-IN',{maximumFractionDigits:2}).format(d.value)}`:''}</b>
     <span className={'shap-val '+(pos?'pos':'neg')}>{pos?'+':''}{d.shap_impact.toFixed(3)} · {pos?posLabel:negLabel}</span>
    </div>
    <div className="shap-track" aria-hidden="true"><i className={pos?'pos':'neg'} style={{width:widthPct+'%'}}/></div>
   </li>
  })}
 </ul>
}

export function FloodSusceptibilityCard({lat,lon,preloaded}:{lat:number;lon:number;preloaded?:MLFloodSusceptibility|null}){
 const apiRes=useApi<MLFloodSusceptibility>(preloaded?null:`/ml/flood-susceptibility?lat=${encodeURIComponent(String(lat))}&lon=${encodeURIComponent(String(lon))}`)
 const data=preloaded??apiRes.data
 const st=FLOOD_BAND_STYLE[data?.band||'Moderate']||FLOOD_BAND_STYLE.Moderate
 return <Card title="Model-Based Flood Susceptibility (XGBoost + SHAP)" sub="Spatial susceptibility from Copernicus GLO-30 terrain, storm drains, and urbanization. Strictly separate from Historical BBMP/KSRSAC Flood Evidence." className="ml-supervised-card">
  {!preloaded&&apiRes.loading&&<p className="fine">Loading flood susceptibility model…</p>}
  {!preloaded&&apiRes.error&&<p className="fine">Flood susceptibility unavailable ({apiRes.error}).</p>}
  {data&&<>
   <div className="ml-badges-row">
    <span className="ml-badge" style={{background:st.bg,borderColor:st.border,color:st.text}}>
     <i className="ml-swatch" style={{background:st.text}} aria-hidden="true"/>
     {data.band} susceptibility · {data.probability_pct.toFixed(1)}%
    </span>
    <span className="pop-badge pop-badge-year">Spatial CV ROC-AUC {data.cv_metrics.roc_auc.toFixed(3)}</span>
    <span className="pop-badge pop-badge-label">PR-AUC {data.cv_metrics.pr_auc.toFixed(3)}</span>
    <span className="pop-badge pop-badge-label">Cell {data.cell_id}</span>
   </div>
   <div className="terrain-strip" aria-label="Copernicus GLO-30 terrain summary">
    <div><small>Mean elevation</small><b>{data.terrain.elevation_m!=null?`${data.terrain.elevation_m.toFixed(1)} m`:'—'}</b></div>
    <div><small>Min elevation</small><b>{data.terrain.elevation_min_m!=null?`${data.terrain.elevation_min_m.toFixed(1)} m`:'—'}</b></div>
    <div><small>Terrain slope</small><b>{data.terrain.slope_deg!=null?`${data.terrain.slope_deg.toFixed(2)}°`:'—'}</b></div>
    <div><small>Vs 3×3 neighbours</small><b>{data.terrain.relative_elevation_m!=null?`${data.terrain.relative_elevation_m>0?'+':''}${data.terrain.relative_elevation_m.toFixed(2)} m`:'—'}</b></div>
   </div>
   <h3>Top 3 SHAP susceptibility drivers</h3>
   <ShapDriversList drivers={data.top_drivers} posLabel="increases susceptibility" negLabel="decreases susceptibility"/>
   <p className="warn ml-notice-box"><b>Model scope &amp; limits:</b> {data.forecast_note} {data.limitations}</p>
  </>}
 </Card>
}

export function CommercialGapCard({lat,lon,category}:{lat:number;lon:number;category:string}){
 const {data,error,loading}=useApi<MLCommercialGap>(`/ml/commercial-gap?lat=${encodeURIComponent(String(lat))}&lon=${encodeURIComponent(String(lon))}&category=${encodeURIComponent(category)}`)
 const st=GAP_STATUS_STYLE[data?.status||'Balanced Market']||GAP_STATUS_STYLE['Balanced Market']
 return <Card title="ML Market-Gap Indicator (LightGBM + SHAP)" sub="Out-of-fold Spatial Block CV comparison of expected vs mapped 1 km OSM outlets. Structural indicator only—never guaranteed revenue, profit, or proven unmet demand." className="ml-supervised-card">
  {loading&&<p className="fine">Loading commercial market-gap model…</p>}
  {error&&<p className="fine">Commercial market-gap unavailable ({error}).</p>}
  {data&&!data.supported&&<>
   <div className="ml-badges-row">
    <span className="ml-badge" style={{background:st.bg,borderColor:st.border,color:st.text}}>No direct trained proxy ({data.category})</span>
   </div>
   <p className="warn ml-notice-box">{data.disclaimer}</p>
  </>}
  {data&&data.supported&&<>
   <div className="ml-badges-row">
    <span className="ml-badge" style={{background:st.bg,borderColor:st.border,color:st.text}}>
     <i className="ml-swatch" style={{background:st.text}} aria-hidden="true"/>{data.status}
    </span>
    {data.cv_metrics&&<span className="pop-badge pop-badge-year">Spatial CV R² {data.cv_metrics.r2.toFixed(3)} · MAE {data.cv_metrics.mae.toFixed(2)}</span>}
    <span className="pop-badge pop-badge-label">Model: {data.mapped_category}{data.proxy_type!=='direct'?` (${data.proxy_type.replace('_',' ')})`:''}</span>
   </div>
   <div className="terrain-strip">
    <div><small>Expected outlets (1 km)</small><b>{data.expected_outlets?.toFixed(1)}</b></div>
    <div><small>Actual OSM outlets</small><b>{data.actual_outlets}</b></div>
    <div><small>Residual gap</small><b>{data.residual_gap!=null?`${data.residual_gap>0?'+':''}${data.residual_gap.toFixed(1)}`:'—'}</b></div>
    <div><small>Standardized z-score</small><b>{data.residual_z!=null?`${data.residual_z>0?'+':''}${data.residual_z.toFixed(2)}σ`:'—'}</b></div>
   </div>
   {data.proxy_type!=='direct'&&<p className="fine">{data.proxy_note}</p>}
   {data.top_drivers&&<><h3>Top 3 SHAP demand drivers</h3><ShapDriversList drivers={data.top_drivers} posLabel="raises expected outlets" negLabel="lowers expected outlets"/></>}
   <p className="fine">{data.disclaimer}</p>
  </>}
 </Card>
}

// ---------- map -----------------------------------------------------------------------
declare global{interface Window{L:any}}
const escapeHtml=(s:string)=>s.replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]!))
export type OverlayCell={id:string;b:[[number,number],[number,number]];v:number|null;ward?:string;coverage?:number;tooltip?:string;tooltipHtml?:string;stroke?:string;weight?:number;fillOpacity?:number}
export type OverlayMarker={lat:number;lon:number;label:string;color?:string;stroke?:string;weight?:number;r?:number;onClick?:()=>void}
export type OverlayRoute={coordinates:[number,number][];color:string;label:string;dashed?:boolean;weight?:number}
export type Overlay={cells?:OverlayCell[];colorFor?:(v:number|null)=>string;onCell?:(id:string)=>void;selectedCell?:string|null;
 markers?:OverlayMarker[];routes?:OverlayRoute[];polygons?:{rings:number[][][];color:string;label:string}[];rects?:{b:[[number,number],[number,number]];color:string;label:string}[]}
export function IntelMap({point,onPick,overlay={},height=430,fit,focusCenter}:{point?:Point|null;onPick?:(lat:number,lon:number)=>void;overlay?:Overlay;height?:number;fit?:[number,number][];focusCenter?:[number,number]|null}){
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
   const tip=c.tooltipHtml??escapeHtml(c.tooltip??(c.v==null?'No data':String(c.v)))
   L.rectangle(c.b,{renderer,weight:sel?2.5:(c.weight??.4),color:sel?'#152d35':(c.stroke||'#ffffff'),fillColor:overlay.colorFor?overlay.colorFor(c.v):'#ccc',fillOpacity:c.fillOpacity??(c.v==null?.25:.72)})
    .bindTooltip(tip,{sticky:true,direction:'top',opacity:.97,className:'grid-cell-tooltip'}).on('click',(e:any)=>{L.DomEvent.stopPropagation(e);overlay.onCell?.(c.id)}).addTo(g)})
  overlay.rects?.forEach(r=>L.rectangle(r.b,{weight:2,color:r.color,fillOpacity:.15}).bindTooltip(escapeHtml(r.label)).addTo(g))
  overlay.polygons?.forEach(p=>L.polygon(p.rings.map(r=>r.map(([x,y])=>[y,x])),{weight:2,color:p.color,fillOpacity:.06}).bindTooltip(escapeHtml(p.label)).addTo(g))
  overlay.routes?.forEach(r=>{if(r.coordinates.length<2)return
   L.polyline(r.coordinates,{color:r.color,weight:r.weight??4,opacity:r.dashed?.8:.92,dashArray:r.dashed?'6 6':undefined,lineCap:'round',lineJoin:'round'})
    .bindTooltip(escapeHtml(r.label),{sticky:true}).addTo(g)})
  overlay.markers?.forEach(mk=>{const m=L.circleMarker([mk.lat,mk.lon],{renderer,radius:mk.r||6,color:mk.stroke||'#fff',weight:mk.weight??2,fillColor:mk.color||'#0d6f57',fillOpacity:.95}).bindTooltip(escapeHtml(mk.label));if(mk.onClick)m.on('click',(e:any)=>{L.DomEvent.stopPropagation(e);mk.onClick?.()});m.addTo(g)})
  if(point)L.circleMarker([point.lat,point.lon],{radius:9,color:'#fff',weight:3,fillColor:'#152d35',fillOpacity:1}).bindTooltip(escapeHtml(point.name)).addTo(g)
 },[overlay,point])
 useEffect(()=>{if(map.current&&point)map.current.setView([point.lat,point.lon],Math.max(map.current.getZoom(),13))},[point?.lat,point?.lon])
 useEffect(()=>{if(map.current&&focusCenter)map.current.setView(focusCenter,Math.max(map.current.getZoom(),13))},[focusCenter?.[0],focusCenter?.[1]])
 useEffect(()=>{if(map.current&&fit&&fit.length>1)map.current.fitBounds(fit,{padding:[30,30],maxZoom:14})},[JSON.stringify(fit)])
 if(!window.L)return <div className="empty">Map library unavailable. Enter coordinates instead.</div>
 return <div className="intel-map" style={{height}}><div ref={host} className="leaflet-host"/>{tileErr&&<span className="map-note">BASEMAP UNAVAILABLE · OVERLAYS ACTIVE</span>}</div>
}
export {escapeHtml}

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
