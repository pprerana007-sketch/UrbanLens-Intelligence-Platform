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
export type MLCentroidAverages = {
  residential_adjusted: number
  commercial: number
  transport: number
  environment: number
  flood_exposure: number
  air_aqi: number
  pop_density: number
  pois_n500: number
  nearest_metro_m: number
  water_line_m: number
}
export type MLClusterProfile = {
  id: number
  label: string
  count: number
  centroid_averages: MLCentroidAverages
}
export type MLOutlier = {
  cell_id: string
  ward: string
  corporation: string
  lat: number
  lon: number
  anomaly_score: number
  reason: string
}
export type MLFloodSummaryMetrics = {
  model: string
  cv_method: string
  n_blocks: number
  n_pos: number
  n_neg: number
  base_rate: number
  scale_pos_weight: number
  roc_auc: number
  pr_auc: number
  brier_score: number
  band_counts: Record<string, number>
  feature_names: string[]
  feature_importances: { feature: string; label: string; mean_abs_shap: number }[]
  limitations: string
}
export type MLCommercialCategoryMetrics = {
  model: string
  target: string
  cv_method: string
  r2: number
  r2_log: number
  r2_count: number
  mae: number
  mae_count: number
  mae_log: number
  mean_actual: number
  mean_expected: number
  residual_mean: number
  residual_std: number
  status_counts: Record<string, number>
  feature_names: string[]
  top_features: { feature: string; label: string; mean_abs_shap: number }[]
  disclaimer: string
}
export type MLSummary = {
  n_cells: number
  n_features: number
  feature_names: string[]
  clustering_method: string
  pca_variance_explained: number
  n_clusters: number
  k_silhouette_scores: Record<string, number>
  silhouette_score: number
  outlier_count: number
  outlier_rate: number
  clusters: MLClusterProfile[]
  top_outliers: MLOutlier[]
  flood_susceptibility?: MLFloodSummaryMetrics
  commercial_market_gap?: Record<string, MLCommercialCategoryMetrics>
}
export type MLShapDriver = {
  feature: string
  label: string
  value: number | null
  shap_impact: number
  direction: string
}
export type MLFloodSusceptibility = {
  cell_id: string
  ward: string
  corporation: string
  lat: number
  lon: number
  distance_m?: number
  query?: { lat: number; lon: number }
  evidence_type: string
  model: string
  probability: number
  probability_pct: number
  cv_probability: number
  band: 'Low' | 'Moderate' | 'Elevated' | 'High' | string
  terrain: {
    elevation_m: number | null
    elevation_min_m: number | null
    slope_deg: number | null
    relative_elevation_m: number | null
  }
  top_drivers: MLShapDriver[]
  cv_metrics: {
    roc_auc: number
    pr_auc: number
    brier_score: number
    n_pos: number
    n_neg: number
    cv_method: string
  }
  limitations: string
  real_time_forecast_available: boolean
  forecast_note: string
}
export type MLCommercialGap = {
  supported: boolean
  status: string
  category: string
  mapped_category: string | null
  proxy_type: string
  proxy_note: string
  cell_id: string
  ward: string
  corporation: string
  lat: number
  lon: number
  distance_m?: number
  expected_outlets?: number
  actual_outlets?: number
  residual_gap?: number
  residual_z?: number
  top_drivers?: MLShapDriver[]
  model?: string
  cv_metrics?: {
    r2: number
    r2_count: number
    mae: number
    mae_log: number
    mean_actual: number
    mean_expected: number
    cv_method: string
  }
  trained_categories: string[]
  disclaimer: string
}
export type MLSimilarCell = {
  cell_id: string
  ward: string
  corporation: string
  lat: number
  lon: number
  similarity: number
}
export type MLCellInsight = {
  cell_id: string
  ward: string
  corporation: string
  lat: number
  lon: number
  cluster_id: number
  cluster_label: string
  is_outlier: boolean
  anomaly_score: number
  reason?: string | null
  similar_cells: MLSimilarCell[]
}
export type MLPointInsight = MLCellInsight & {
  distance_m: number
  query: { lat: number; lon: number }
}
export type MLCellSummary = {
  cell_id: string
  ward: string
  corporation: string
  lat: number
  lon: number
  cluster_id: number
  cluster_label: string
  is_outlier: boolean
  anomaly_score: number
}
export type MLCellsResponse = {
  n_cells: number
  clusters: { id: number; label: string; count: number }[]
  cells: MLCellSummary[]
}
export type RoutingMode = 'walk' | 'drive' | 'bicycle'
export type RoutingSource = 'valhalla_road_network' | 'osrm_road_network' | 'straight_line_fallback' | 'mixed'
export type RouteResponse = {
  from: { lat: number; lon: number }
  to: { lat: number; lon: number }
  mode: RoutingMode
  costing: string
  coordinates: [number, number][]
  road_distance_m: number | null
  straight_line_distance_m: number
  travel_time_min: number | null
  routing_source: 'valhalla_road_network' | 'osrm_road_network' | 'straight_line_fallback'
  method: 'valhalla_road_network' | 'osrm_road_network' | 'straight_line_approximation'
  is_fallback: boolean
  confidence_reduced: boolean
  confidence: string
  cached: boolean
  label: string
  note: string
}
export type NearestAccessFacility = {
  key: string
  label: string
  category: string
  found: boolean
  name: string | null
  address: string
  lat: number | null
  lon: number | null
  straight_line_distance_m: number | null
  road_distance_m: number | null
  travel_time_min: number | null
  coordinates: [number, number][]
  routing_source: 'valhalla_road_network' | 'osrm_road_network' | 'straight_line_fallback' | null
  method: 'valhalla_road_network' | 'osrm_road_network' | 'straight_line_approximation' | null
  is_fallback: boolean
  confidence_reduced: boolean
  cached: boolean
}
export type NearestAccessResponse = {
  lat: number
  lon: number
  mode: RoutingMode
  routing_source: RoutingSource
  method: string
  is_fallback: boolean
  confidence_reduced: boolean
  confidence: string
  label: string
  note: string
  facilities: NearestAccessFacility[]
}
export type PopulationEpoch = {
  year: number
  epoch?: number
  dataset_key: string
  source: string
  licence: string
  published: string | null
  data_type: 'official_census' | 'gridded_estimate' | string
  is_estimated: boolean
  observed_vs_estimated: string
  provenance_label: string
  ward_name?: string | null
  ward_population?: number | null
  circle_population_1km?: number | null
}
export type PopulationGrowth = {
  from_year: number
  to_year: number
  years: number
  from_population: number
  to_population: number
  absolute_change: number
  percent_change: number
  cagr_pct: number
  footprint?: string
}
export type PopulationProvenance = {
  available: boolean
  year: number | null
  epoch?: number | null
  dataset_key: string
  source: string
  licence: string
  published: string | null
  data_type: 'official_census' | 'gridded_estimate' | string
  is_estimated: boolean
  observed_vs_estimated: string
  provenance_label: string
  baseline_label?: string
  coverage_pct: number
  epochs_available: number
  epochs: PopulationEpoch[]
  growth: PopulationGrowth | null
  note: string
}
export type SensitivityWeightRow = {
  key: string
  name: string
  baseline_weight: number
  effective_weight: number
  weight_delta: number
  scored: boolean
  score: number | null
  coverage: number
}
export type SensitivityImpact = {
  key: string
  name: string
  effective_weight: number
  minus_10_score: number | null
  plus_10_score: number | null
  swing: number
}
export type SensitivityIndicator = {
  feature: string
  label: string
  parameter: string
  parameter_key: string
  value?: number | null
  unit?: string
  score?: number | null
  weight?: number
  parameter_status?: string
}
export type SensitivityAnalysis = {
  scoring_version: string
  assessed_at: string
  perturbation_pct: number
  baseline_score: number | null
  min_score: number | null
  max_score: number | null
  max_delta: number | null
  baseline_weight_sum: number
  effective_weight_sum: number
  weights: SensitivityWeightRow[]
  parameter_impacts: SensitivityImpact[]
  strongest_positive_indicators: SensitivityIndicator[]
  strongest_negative_indicators: SensitivityIndicator[]
  missing_indicators: SensitivityIndicator[]
  confidence_separation_note: string
}
export type WaterInfrastructureStatus = {
  mapped_pipeline_proximity_m: number | null
  mapped_pipeline_status: string
  mapped_pipeline_basis: string
  household_connection_status: string
  supply_schedule_status: string
  groundwater_status: string
  official_portal: string
  note: string
}
export type DueDiligenceItem = {
  key: string
  title: string
  authority: string
  status: string
  url: string
  guidance: string
}
export type DueDiligenceChecklist = {
  location: {
    lat: number
    lon: number
    ward: { id: string; name: string; number: string; corporation: string } | null
  }
  automated_verification_available: boolean
  disclaimer: string
  items: DueDiligenceItem[]
}
export type DatasetStatus = 'active' | 'historical_baseline' | 'outdated_warning' | 'unavailable'
export type DatasetDoc = {
  key: string
  name: string
  source: string
  url: string
  licence: string
  published: string | null
  updated: string | null
  collected: string | null
  coverage: string
  resolution: string
  status: DatasetStatus
  status_label: string
  limitations: string
  available: boolean
  evidence: string
  evidence_label: string
  confidence: { score: number; components: Record<string, number> }
}
export const city:[number,number] = [12.975,77.60]
export const categories = ['Healthcare','Education','Parks & play','Groceries','Shopping','Food & drink','Banks & ATMs','Police','Fire services','Metro','Bus stops','Public facilities','Pharmacies','Childcare','Rail stations','Fuel and charging','Fitness','Places of worship','Veterinary','Employment hubs','Waste and sewage','Water bodies','Parking','Clothing & retail','Electronics','Salons & beauty','Offices']
export const colors = ['#c44560','#5e62c2','#167b45','#b36a28','#a24894','#c35934','#725aa4','#445575','#db4a42','#8350bd','#1e70ac','#475d68','#934d78','#426aa0','#797234','#a8523e','#636dba','#496e68','#996e46','#895b96','#65676c','#1697b4','#5d6b7a','#b0476f','#3d6fb0','#a65c99','#4f6d3a']
export const regionColors = ['#087d62','#247fac','#9565ac','#ad732e']
export const issueTypes = ['Flooding','Waterlogging','Drainage','Road damage','Traffic','Garbage','Waste management','Water scarcity','Encroachment','Air pollution','Noise','Street lighting','Other']
export async function api<T>(url:string,method='GET',body?:unknown,signal?:AbortSignal):Promise<T>{
  const res=await fetch('/api'+url,{method,headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined,signal})
  if(!res.ok){const e=await res.json().catch(()=>null);throw new Error(typeof e?.detail==='string'?e.detail:e?.detail?.[0]?.msg||`Request failed (${res.status}). Please try again.`)}
  return res.json()
}
export function fetchMlSummary(signal?:AbortSignal):Promise<MLSummary>{return api<MLSummary>('/ml/summary','GET',undefined,signal)}
export function fetchMlCells(signal?:AbortSignal):Promise<MLCellsResponse>{return api<MLCellsResponse>('/ml/cells','GET',undefined,signal)}
export function fetchMlCell(cellId:string,signal?:AbortSignal):Promise<MLCellInsight>{return api<MLCellInsight>('/ml/cell/'+encodeURIComponent(cellId),'GET',undefined,signal)}
export function fetchMlPoint(lat:number,lon:number,signal?:AbortSignal):Promise<MLPointInsight>{return api<MLPointInsight>(`/ml/point?lat=${encodeURIComponent(String(lat))}&lon=${encodeURIComponent(String(lon))}`,'GET',undefined,signal)}
export function fetchFloodSusceptibility(lat:number,lon:number,signal?:AbortSignal):Promise<MLFloodSusceptibility>{return api<MLFloodSusceptibility>(`/ml/flood-susceptibility?lat=${encodeURIComponent(String(lat))}&lon=${encodeURIComponent(String(lon))}`,'GET',undefined,signal)}
export function fetchCommercialGap(lat:number,lon:number,category:string,signal?:AbortSignal):Promise<MLCommercialGap>{return api<MLCommercialGap>(`/ml/commercial-gap?lat=${encodeURIComponent(String(lat))}&lon=${encodeURIComponent(String(lon))}&category=${encodeURIComponent(category)}`,'GET',undefined,signal)}
export function fetchRoute(fromLat:number,fromLon:number,toLat:number,toLon:number,mode:RoutingMode,signal?:AbortSignal):Promise<RouteResponse>{
  return api<RouteResponse>(`/routing/route?from_lat=${encodeURIComponent(String(fromLat))}&from_lon=${encodeURIComponent(String(fromLon))}&to_lat=${encodeURIComponent(String(toLat))}&to_lon=${encodeURIComponent(String(toLon))}&mode=${encodeURIComponent(mode)}`,'GET',undefined,signal)
}
export function fetchNearestAccess(lat:number,lon:number,mode:RoutingMode,categories?:string[],signal?:AbortSignal):Promise<NearestAccessResponse>{
  const catParam=categories?.length?`&categories=${encodeURIComponent(categories.join(','))}`:''
  return api<NearestAccessResponse>(`/routing/nearest-access?lat=${encodeURIComponent(String(lat))}&lon=${encodeURIComponent(String(lon))}&mode=${encodeURIComponent(mode)}${catParam}`,'GET',undefined,signal)
}
export function show(value:number|null|undefined,unit=''){return value==null?'—':new Intl.NumberFormat('en-IN',{maximumFractionDigits:2}).format(value)+unit}
export function shortDate(date:string|null|undefined){return date?new Date(date).toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric'}):'—'}
