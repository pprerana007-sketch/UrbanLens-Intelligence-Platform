export type Mode = 'demo'|'osm'
export type Area = {id:string;name:string;region:string;lat:number;lon:number;aliases:string}
export type Point = {name:string;category:string;lat:number;lon:number;osm_id?:string;address?:string;street?:string;phone?:string;hours?:string;metres?:number}
export type Issue = {id:number;category:string;description:string;lat:number;lon:number;created:string;source:string}
export type Risk = {score:number;level:string;drivers:string[];confidence:string;updated:string;algorithm:string}
export type Flood = {name:string;category:string;lat:number;lon:number;metres:number;record_type:string}
export type Drain = {kind:string;metres:number;line:[number,number][]}
export type Civic = {ward:{id:string;name:string;number:string;corporation:string;url:string;dataset:string}|null;flood:Flood[];drains:Drain[];flood_total:number;drain_total:number;flood_url:string;drain_url:string;water:Drain[];water_url:string;air:{name:string;agency:string;aqi:number;observed:string;metres:number}[];air_url:string}
export type Check = {title:string;agency:string;task:string;url:string;secondary:string|null}
export type Detail = {area:Area;mode:Mode;source:string;updated:string|null;source_date:string|null;available:boolean;radius:number;outline:[number,number][];points:Point[];counts:Record<string,number|null>;infrastructure:{road_km:number|null;road_density:number|null;metro:number|null;bus:number|null};environment:{green:number|null;water:number|null};risks:Record<string,Risk>;issues:Issue[];records:Record<string,any[]>;civic:Civic;buyer:Check[];facility_source:string|null;access:Record<string,Point|null>}
export type Insights = {total:number;available:number;items:{title:string;areas:{id:string;name:string;value:number}[]}[]}
export const city:[number,number] = [12.975,77.60]
export const categories = ['Healthcare','Education','Parks & play','Groceries','Shopping','Food & drink','Banks & ATMs','Police','Fire services','Metro','Bus stops','Public facilities','Pharmacies','Childcare','Rail stations','Fuel and charging','Fitness','Places of worship','Veterinary','Employment hubs','Waste and sewage','Water bodies','Parking','Clothing & retail','Electronics','Salons & beauty','Offices']
export const colors = ['#c44560','#5e62c2','#167b45','#b36a28','#a24894','#c35934','#725aa4','#445575','#db4a42','#8350bd','#1e70ac','#475d68','#934d78','#426aa0','#797234','#a8523e','#636dba','#496e68','#996e46','#895b96','#65676c','#1697b4','#5d6b7a','#b0476f','#3d6fb0','#a65c99','#4f6d3a']
export const regionColors = ['#087d62','#247fac','#9565ac','#ad732e']
export const issueTypes = ['Flooding','Waterlogging','Drainage','Road damage','Traffic','Garbage','Waste management','Water scarcity','Encroachment','Air pollution','Noise','Street lighting','Other']
export async function api<T>(url:string,method='GET',body?:unknown):Promise<T>{
  const res=await fetch('/api'+url,{method,headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined})
  if(!res.ok){const e=await res.json().catch(()=>null);throw new Error(typeof e?.detail==='string'?e.detail:e?.detail?.[0]?.msg||'Could not load data. Please try again.')}
  return res.json()
}
export function show(value:number|null|undefined,unit=''){return value==null?'—':new Intl.NumberFormat('en-IN',{maximumFractionDigits:2}).format(value)+unit}
export function shortDate(date:string|null|undefined){return date?new Date(date).toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric'}):'—'}
