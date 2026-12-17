import {useEffect,useId,useRef,useState} from 'react'
import {Area,Detail,Point,Issue,Flood,Drain,city,categories,colors,regionColors} from './model'

declare global {interface Window {L:any}}
export type MapRoute = {coordinates:[number,number][]; color:string; label:string; dashed?:boolean}
type Props = {areas:Area[]; details?:Detail[]; points?:Point[]; issues?:Issue[]; flood?:Flood[]; drains?:Drain[]; routes?:MapRoute[]; focused?:Point; risk?:string; onArea?:(id:string)=>void; onPointSelect?:(p:Point)=>void; onPick?:(lat:number,lon:number)=>void; pick?:[number,number]; compact?:boolean; label?:string}
const escape = (s:string)=>s.replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]!))
const tone=(n:number)=>n>=70?'#bd493a':n>=35?'#c67d23':'#23865e'
export function GeoMap({areas,details=[],points=[],issues=[],flood=[],drains=[],routes=[],focused,risk,onArea,onPointSelect,onPick,pick,compact,label='Bengaluru map'}:Props){
 const gridId=useId()
 const host=useRef<HTMLDivElement>(null), map=useRef<any>(null), overlay=useRef<any>(null), pickHandler=useRef(onPick)
 const [ready,setReady]=useState(Boolean(window.L)), [tileError,setTileError]=useState(false),[selected,setSelected]=useState<{title:string;detail:string}|null>(null)
 pickHandler.current=onPick
 const [zoom,setZoom]=useState(1)
 useEffect(()=>{
   if(ready) return
   const timer=setInterval(()=>{if(window.L){setReady(true);clearInterval(timer)}},300)
   return ()=>clearInterval(timer)
 },[ready])
 useEffect(()=>{
   if(!ready||!host.current) return
   const L=window.L
   const m=L.map(host.current,{scrollWheelZoom:false}).setView(city,11)
   map.current=m
   const tile=L.tileLayer(((import.meta as any).env?.VITE_TILE_URL) || 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'}).addTo(m)
   tile.on('tileerror',()=>setTileError(true)); tile.on('tileload',()=>setTileError(false))
   m.on('click',(e:any)=>pickHandler.current?.(e.latlng.lat,e.latlng.lng))
   const ro=new ResizeObserver(()=>m.invalidateSize());ro.observe(host.current)
   overlay.current=L.layerGroup().addTo(m)
   return ()=>{ro.disconnect();m.remove();map.current=null}
 },[ready])
 const key=areas.map(a=>a.id).join(',')
 useEffect(()=>{if(focused&&map.current){map.current.panTo([focused.lat,focused.lon]);setSelected({title:focused.name,detail:focused.address||focused.category+' · mapped position'})}},[focused,ready])
 useEffect(()=>{
   if(!ready||!map.current||!areas.length) return
   if(areas.length===1)map.current.setView([areas[0].lat,areas[0].lon],13)
   else map.current.fitBounds(areas.map(a=>[a.lat,a.lon]),{padding:[35,35],maxZoom:13})
 },[ready,key])
 useEffect(()=>{
   if(!ready||!overlay.current) return
   const L=window.L,g=overlay.current;g.clearLayers()
   details.forEach((d,i)=>{
     const color=regionColors[i%regionColors.length], model=risk?d.risks[risk]:null
     if(model)L.circle([d.area.lat,d.area.lon],{radius:d.radius,color:tone(model.score),fillOpacity:.28,weight:0,interactive:false}).addTo(g)
     L.polygon(d.outline,{color,weight:2,dashArray:'7 5',fillOpacity:.04,interactive:false}).addTo(g)
   })
   const pin=(lat:number,lon:number,color:string,title:string,desc:string,action?:()=>void,r=6)=>{
     L.circleMarker([lat,lon],{radius:r,color:'#fff',weight:1.8,fillColor:color,fillOpacity:.95})
      .bindTooltip(escape(title)).on('click',()=>{setSelected({title,detail:desc});action?.()}).addTo(g)
   }
   areas.forEach((a,i)=>pin(a.lat,a.lon,details.length>1?regionColors[i%4]:'#0d6f57',a.name,a.region+' Bengaluru · approximate centre',onArea?()=>onArea(a.id):undefined,8))
   points.forEach(p=>pin(p.lat,p.lon,colors[categories.indexOf(p.category)]||'#087d62',p.name,p.address||p.category+' · mapped position',onPointSelect?()=>onPointSelect(p):undefined,5))
   drains.forEach(d=>L.polyline(d.line.map(([x,y])=>[y,x]),{color:d.kind==='water'?'#208477':d.kind==='primary'?'#155f99':'#408eae',weight:2,opacity:.8,interactive:false}).addTo(g))
   routes.forEach(r=>{if(r.coordinates.length<2)return
     L.polyline(r.coordinates,{color:r.color,weight:4,opacity:r.dashed?.82:.92,dashArray:r.dashed?'6 6':undefined,lineCap:'round',lineJoin:'round'}).bindTooltip(escape(r.label),{sticky:true}).addTo(g)})
   flood.forEach(p=>pin(p.lat,p.lon,'#ab5529',p.name,p.category+' · BBMP / KSRSAC',undefined,7))
   if(focused)pin(focused.lat,focused.lon,'#183d49',focused.name,focused.address||focused.category,undefined,10)
   issues.forEach(p=>pin(p.lat,p.lon,'#bd493a',p.category,p.description+' · '+p.source,undefined,7))
   if(pick)L.circleMarker(pick,{radius:9,color:'#152b42',fillColor:'#fff',fillOpacity:1}).addTo(g)
 },[ready,areas,details,points,issues,flood,drains,routes,focused,risk,pick,onArea,onPointSelect])
 const all=areas.length?areas:[{lat:city[0],lon:city[1]}]
 const lat=(Math.min(...all.map(a=>a.lat))+Math.max(...all.map(a=>a.lat)))/2,lon=(Math.min(...all.map(a=>a.lon))+Math.max(...all.map(a=>a.lon)))/2
 const span=Math.max(...all.map(a=>Math.max(Math.abs(a.lat-lat),Math.abs(a.lon-lon))),all.length>1?.045:.022)
 const project=(y:number,x:number)=>[360+(x-lon)*240/span*zoom,190-(y-lat)*155/span*zoom]
 const dot=(k:string,y:number,x:number,color:string,title:string,desc:string,action?:()=>void,r=6)=>{
  const [cx,cy]=project(y,x),select=()=>{setSelected({title,detail:desc});action?.()}
  return <circle key={k} cx={cx} cy={cy} r={r} fill={color} stroke="white" strokeWidth="1.7" tabIndex={0} role="button" aria-label={title}
      onClick={e=>{e.stopPropagation();select()}} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select()}}}><title>{title}</title></circle>
 }
 return <div className={'map-frame '+(compact?'compact':'')} aria-label={label}>
  {ready?<div className="leaflet-host" ref={host}/>:<>
   <svg className="schematic" viewBox="0 0 720 380" aria-label="Schematic coordinate map" onClick={e=>{
     if(!onPick)return
     const pt=new DOMPoint(e.clientX,e.clientY).matrixTransform(e.currentTarget.getScreenCTM()?.inverse())
     onPick(lat-(pt.y-190)*span/155/zoom,lon+(pt.x-360)*span/240/zoom)
   }}>
    <defs><pattern id={gridId} width="24" height="24" patternUnits="userSpaceOnUse"><path d="M 24 0 H 0 V 24" fill="none" stroke="#cbded5" strokeWidth="1"/></pattern></defs>
    <rect width="720" height="380" fill="#eaf3ed"/><rect width="720" height="380" fill={`url(#${gridId})`}/>
    <path d="M360 0v380M0 190h720" stroke="#afc8be" strokeDasharray="3 5"/>
    {details.map((d,i)=><polygon key={d.area.id} points={d.outline.map(([y,x])=>project(y,x).join(',')).join(' ')} stroke={regionColors[i%4]} strokeWidth="2" strokeDasharray="5 4" fill={risk&&d.risks[risk]?tone(d.risks[risk].score):'#0b8c65'} fillOpacity={risk?'.22':'.06'}/>)}
    {routes.map((r,i)=><polyline key={'r'+i} points={r.coordinates.map(([y,x])=>project(y,x).join(',')).join(' ')} fill="none" stroke={r.color} strokeWidth="3.5" strokeDasharray={r.dashed?'6 5':undefined} strokeLinecap="round" strokeLinejoin="round"><title>{r.label}</title></polyline>)}
    {points.map((p,i)=>dot('p'+i,p.lat,p.lon,colors[categories.indexOf(p.category)]||'#087d62',p.name,p.address||p.category+' · mapped position',onPointSelect?()=>onPointSelect(p):undefined,4))}
    {drains.map((d,i)=><polyline key={'d'+i} points={d.line.map(([x,y])=>project(y,x).join(',')).join(' ')} fill="none" stroke={d.kind==='water'?'#208477':'#277ea8'} strokeWidth="2"/>)}
    {flood.map((p,i)=>dot('f'+i,p.lat,p.lon,'#ab5529',p.name,p.category+' · BBMP / KSRSAC'))}
    {focused&&dot('focused',focused.lat,focused.lon,'#183d49',focused.name,focused.address||focused.category,undefined,9)}
    {issues.map(p=>dot('i'+p.id,p.lat,p.lon,'#bd493a',p.category,p.description+' · '+p.source))}
    {areas.map((a,i)=>dot(a.id,a.lat,a.lon,details.length>1?regionColors[i%4]:'#087d62',a.name,a.region+' Bengaluru · approximate centre',onArea?()=>onArea(a.id):undefined,7))}
    {pick&&dot('pick',...pick,'#142940','Selected report point','Pending submission')}
   </svg>
   <div className="zoom"><button aria-label="Zoom in" onClick={()=>setZoom(x=>Math.min(4,x*1.25))}>+</button><button aria-label="Zoom out" onClick={()=>setZoom(x=>Math.max(.4,x/1.25))}>−</button></div>
  </>}
  <span className="map-note">{!ready?'SCHEMATIC MAP · BASEMAP REQUIRES INTERNET':tileError?'BASEMAP UNAVAILABLE · OVERLAYS ACTIVE':'BENGALURU · MAP VIEW'}</span>
  {selected&&<div className="map-card"><button className="close" aria-label="Close marker details" onClick={()=>setSelected(null)}>×</button><b>{selected.title}</b><small>{selected.detail}</small></div>}
 </div>
}
