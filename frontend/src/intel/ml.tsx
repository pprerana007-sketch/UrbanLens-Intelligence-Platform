import {useEffect,useMemo,useRef,useState} from 'react'
import {
  fetchMlCell,
  fetchMlCells,
  fetchMlPoint,
  fetchMlSummary,
  MLCellInsight,
  MLCellsResponse,
  MLPointInsight,
  MLSummary,
  show,
} from '../model'
import {
  Card,
  ClusterBadge,
  ErrorBox,
  IntelMap,
  Legend,
  Loading,
  ML_OUTLIER_COLOR,
  mlClusterStyle,
  Note,
  OutlierBadge,
  Page,
  SimilarCellsList,
  metres,
  ten,
  useStudy,
} from './shared'

function formatMethodShort(method: string): string {
  return method.replace('n_components=', '')
}

export function MLPage() {
  const {point, setPoint} = useStudy()
  const [summary, setSummary] = useState<MLSummary | null>(null)
  const [cellsData, setCellsData] = useState<MLCellsResponse | null>(null)
  const [summaryErr, setSummaryErr] = useState('')
  const [summaryLoading, setSummaryLoading] = useState(true)

  const [selectedK, setSelectedK] = useState<string | null>(null)
  const [clusterFilter, setClusterFilter] = useState<number | 'all' | 'outliers'>('all')
  const [selectedCellId, setSelectedCellId] = useState<string | null>(null)
  const [cellInsight, setCellInsight] = useState<MLCellInsight | MLPointInsight | null>(null)
  const [cellErr, setCellErr] = useState('')
  const [cellLoading, setCellLoading] = useState(false)
  const [cellQuery, setCellQuery] = useState('')
  const [searchOpen, setSearchOpen] = useState(false)

  const similarRef = useRef<HTMLDivElement>(null)
  const snapAbortRef = useRef<AbortController | null>(null)

  useEffect(() => {
    return () => {
      snapAbortRef.current?.abort()
    }
  }, [])

  useEffect(() => {
    const ac = new AbortController()
    setSummaryLoading(true)
    setSummaryErr('')
    Promise.all([fetchMlSummary(ac.signal), fetchMlCells(ac.signal).catch(() => null)])
      .then(([sum, cells]) => {
        if (ac.signal.aborted) return
        setSummary(sum)
        setCellsData(cells)
        setSelectedK(String(sum.n_clusters))
        if (sum.top_outliers.length > 0) {
          setSelectedCellId(prev => prev ?? sum.top_outliers[0].cell_id)
        }
      })
      .catch(e => {
        if (!ac.signal.aborted && (e as Error)?.name !== 'AbortError') {
          setSummaryErr((e as Error).message)
        }
      })
      .finally(() => {
        if (!ac.signal.aborted) setSummaryLoading(false)
      })
    return () => ac.abort()
  }, [])

  useEffect(() => {
    if (!selectedCellId) {
      setCellInsight(null)
      setCellErr('')
      setCellLoading(false)
      return
    }
    const ac = new AbortController()
    setCellLoading(true)
    setCellErr('')
    fetchMlCell(selectedCellId, ac.signal)
      .then(res => {
        if (!ac.signal.aborted) setCellInsight(res)
      })
      .catch(e => {
        if (!ac.signal.aborted && (e as Error)?.name !== 'AbortError') {
          setCellErr((e as Error).message)
          setCellInsight(null)
        }
      })
      .finally(() => {
        if (!ac.signal.aborted) setCellLoading(false)
      })
    return () => ac.abort()
  }, [selectedCellId])

  const inspectCell = (cellId: string, scrollToPanel = false) => {
    setSelectedCellId(cellId)
    if (scrollToPanel) {
      similarRef.current?.scrollIntoView({behavior: 'smooth', block: 'nearest'})
    }
  }

  const snapStudyPoint = () => {
    if (!point) return
    snapAbortRef.current?.abort()
    const ac = new AbortController()
    snapAbortRef.current = ac
    setCellLoading(true)
    setCellErr('')
    fetchMlPoint(point.lat, point.lon, ac.signal)
      .then(res => {
        if (ac.signal.aborted) return
        setSelectedCellId(res.cell_id)
        setCellInsight(res)
      })
      .catch(e => {
        if (!ac.signal.aborted && (e as Error)?.name !== 'AbortError') {
          setCellErr((e as Error).message)
        }
      })
      .finally(() => {
        if (!ac.signal.aborted) setCellLoading(false)
      })
  }

  const kEntries = useMemo(() => {
    if (!summary) return []
    return Object.entries(summary.k_silhouette_scores).sort((a, b) => Number(a[0]) - Number(b[0]))
  }, [summary])

  const maxKScore = useMemo(() => {
    if (!kEntries.length) return 1
    return Math.max(...kEntries.map(([, v]) => v), 0.01)
  }, [kEntries])

  const activeKEntry = useMemo(() => {
    if (!kEntries.length) return null
    return kEntries.find(([k]) => k === selectedK) || kEntries.find(([k]) => Number(k) === summary?.n_clusters) || kEntries[0]
  }, [kEntries, selectedK, summary])

  const searchMatches = useMemo(() => {
    const q = cellQuery.trim().toLowerCase()
    const pool = cellsData?.cells || []
    if (q.length < 2) return []
    return pool
      .filter(
        c =>
          c.ward.toLowerCase().includes(q) ||
          c.cell_id.toLowerCase().includes(q) ||
          c.corporation.toLowerCase().includes(q),
      )
      .slice(0, 8)
  }, [cellQuery, cellsData])

  const mapMarkers = useMemo(() => {
    if (cellsData?.cells?.length) {
      const filtered = cellsData.cells.filter(c => {
        if (clusterFilter === 'outliers') return c.is_outlier
        if (typeof clusterFilter === 'number') return c.cluster_id === clusterFilter
        return true
      })
      return filtered.map(c => ({
        lat: c.lat,
        lon: c.lon,
        label: `${c.ward} (${c.cell_id}) · ${c.cluster_label}${c.is_outlier ? ` · Outlier (${c.anomaly_score.toFixed(4)})` : ''}`,
        color: mlClusterStyle(c.cluster_id).swatch,
        stroke: c.is_outlier ? ML_OUTLIER_COLOR : '#ffffff',
        weight: c.is_outlier ? 2.4 : 1,
        r: c.is_outlier ? 7 : 5,
        onClick: () => inspectCell(c.cell_id, true),
      }))
    }
    return (summary?.top_outliers || []).map(o => ({
      lat: o.lat,
      lon: o.lon,
      label: `${o.ward} (${o.cell_id}) · Anomaly ${o.anomaly_score.toFixed(4)}`,
      color: ML_OUTLIER_COLOR,
      stroke: '#ffffff',
      weight: 2,
      r: 7,
      onClick: () => inspectCell(o.cell_id, true),
    }))
  }, [cellsData, summary, clusterFilter])

  const selectedMapPoint = useMemo(() => {
    if (!cellInsight) return null
    return {
      lat: cellInsight.lat,
      lon: cellInsight.lon,
      name: `${cellInsight.ward} (cell ${cellInsight.cell_id})`,
    }
  }, [cellInsight])

  const legendItems = useMemo(() => {
    const items = (summary?.clusters || []).map(c => ({
      color: mlClusterStyle(c.id).swatch,
      label: c.label,
    }))
    items.push({color: ML_OUTLIER_COLOR, label: 'Flagged outlier (ring)'})
    return items
  }, [summary])

  return (
    <Page
      kicker="ML INTELLIGENCE"
      title="Urban Archetypes, Outliers & Similarity"
      lead="Unsupervised machine learning over 49 grid indicators across Bengaluru. Helps surface spatial patterns, anomalies, and peer neighbourhoods without altering deterministic RSS or CSS ratings."
      actions={
        <a className="secondary" href="#/grid">
          Open 1 km Grid Intelligence ↗
        </a>
      }
    >
      {summaryErr && <ErrorBox>{summaryErr}</ErrorBox>}
      {summaryLoading && <Loading>Loading ML Intelligence summary…</Loading>}

      {summary && (
        <div className="ml-stack">
          <div className="kpis ml-kpis">
            <div className="score-tile">
              <small>GRID CELLS</small>
              <div className="score-line">
                <strong>{summary.n_cells}</strong>
              </div>
              <p>1 km EPSG:32643 Bengaluru grid</p>
            </div>
            <div className="score-tile">
              <small>FEATURES ANALYSED</small>
              <div className="score-line">
                <strong>{summary.n_features}</strong>
              </div>
              <p>Median-imputed & scaled in pipeline</p>
            </div>
            <div className="score-tile">
              <small>CLUSTERING METHOD</small>
              <div className="score-line">
                <strong className="word">{formatMethodShort(summary.clustering_method)}</strong>
              </div>
              <p>{(summary.pca_variance_explained * 100).toFixed(1)}% variance explained by 3 PCs</p>
            </div>
            <div className="score-tile">
              <small>OPTIMAL K · SILHOUETTE</small>
              <div className="score-line">
                <strong>k={summary.n_clusters}</strong>
                <span>· {summary.silhouette_score.toFixed(3)}</span>
              </div>
              <p>Highest silhouette across k = 3–6</p>
            </div>
            <div className="score-tile">
              <small>FLAGGED OUTLIERS</small>
              <div className="score-line">
                <strong>{summary.outlier_count}</strong>
                <span>({(summary.outlier_rate * 100).toFixed(2)}%)</span>
              </div>
              <p>IsolationForest (contamination 5%)</p>
            </div>
          </div>

          <section className="panel ml-section-gap">
            <div className="toolbar spread">
              <div>
                <h2>Urban Cluster Archetypes</h2>
                <p className="sub muted">
                  Four distinct spatial profiles identified across all {summary.n_cells} grid cells. Click any card to filter the map preview.
                </p>
              </div>
              {clusterFilter !== 'all' && (
                <button type="button" className="secondary" onClick={() => setClusterFilter('all')}>
                  Show all {summary.n_cells} cells
                </button>
              )}
            </div>

            <div className="ml-cluster-grid">
              {summary.clusters.map(c => {
                const st = mlClusterStyle(c.id)
                const share = summary.n_cells ? (c.count / summary.n_cells) * 100 : 0
                const isFiltered = clusterFilter === c.id
                const avg = c.centroid_averages
                return (
                  <article
                    key={c.id}
                    className={'ml-cluster-card' + (isFiltered ? ' selected' : '')}
                    style={{borderColor: isFiltered ? st.swatch : undefined}}
                  >
                    <div className="ml-cluster-head">
                      <ClusterBadge clusterId={c.id} label={c.label} />
                      <button
                        type="button"
                        className={'ml-filter-btn' + (isFiltered ? ' active' : '')}
                        aria-pressed={isFiltered}
                        onClick={() => setClusterFilter(isFiltered ? 'all' : c.id)}
                      >
                        {isFiltered ? 'Showing on map' : 'Filter map'}
                      </button>
                    </div>
                    <div className="ml-cluster-count">
                      <strong>{c.count}</strong>
                      <span>cells · {share.toFixed(1)}% of city</span>
                    </div>
                    <div className="meter" aria-hidden="true">
                      <i style={{width: `${share}%`, background: st.swatch}} />
                    </div>
                    <dl className="ml-centroid-dl">
                      <div>
                        <dt>Adj. RSS</dt>
                        <dd>{ten(avg.residential_adjusted)}/10</dd>
                      </div>
                      <div>
                        <dt>Commercial</dt>
                        <dd>{ten(avg.commercial)}/10</dd>
                      </div>
                      <div>
                        <dt>Transport</dt>
                        <dd>{ten(avg.transport)}/10</dd>
                      </div>
                      <div>
                        <dt>Environment</dt>
                        <dd>{ten(avg.environment)}/10</dd>
                      </div>
                      <div>
                        <dt>Flood exp.</dt>
                        <dd>{show(avg.flood_exposure)}</dd>
                      </div>
                      <div>
                        <dt>Mean AQI</dt>
                        <dd>{show(avg.air_aqi)}</dd>
                      </div>
                      <div>
                        <dt>Pop. density</dt>
                        <dd>{show(Math.round(avg.pop_density))}/km²</dd>
                      </div>
                      <div>
                        <dt>Metro dist.</dt>
                        <dd>{metres(avg.nearest_metro_m)}</dd>
                      </div>
                    </dl>
                  </article>
                )
              })}
            </div>
          </section>

          <div className="ml-split-grid">
            <Card
              title="Cluster Map Preview"
              sub="Every 1 km grid centroid colored by archetype. Crimson rings indicate IsolationForest outliers. Click any cell to inspect similar areas."
            >
              <div className="chips ml-map-chips">
                <button
                  type="button"
                  className={clusterFilter === 'all' ? 'selected' : ''}
                  onClick={() => setClusterFilter('all')}
                >
                  All cells ({cellsData?.n_cells ?? summary.n_cells})
                </button>
                <button
                  type="button"
                  className={clusterFilter === 'outliers' ? 'selected' : ''}
                  onClick={() => setClusterFilter('outliers')}
                >
                  Outliers only ({summary.outlier_count})
                </button>
                {summary.clusters.map(c => (
                  <button
                    key={c.id}
                    type="button"
                    className={clusterFilter === c.id ? 'selected' : ''}
                    onClick={() => setClusterFilter(c.id)}
                  >
                    {c.label}
                  </button>
                ))}
              </div>
              <IntelMap point={selectedMapPoint} height={390} overlay={{markers: mapMarkers}} />
              <div className="ml-legend-wrap">
                <Legend items={legendItems} />
              </div>
            </Card>

            <Card
              title="Silhouette Comparison (k = 3–6)"
              sub="PCA(3) + KMeans silhouette quality across candidate cluster counts. Higher values indicate tighter, better-separated urban archetypes."
            >
              <div className="ml-sil-list" role="group" aria-label="Candidate k values">
                {kEntries.map(([kStr, score]) => {
                  const isOptimal = Number(kStr) === summary.n_clusters
                  const isSelected = activeKEntry?.[0] === kStr
                  const widthPct = Math.max(8, (score / maxKScore) * 100)
                  return (
                    <button
                      key={kStr}
                      type="button"
                      className={'ml-sil-row' + (isOptimal ? ' optimal' : '') + (isSelected ? ' selected' : '')}
                      aria-pressed={isSelected}
                      onClick={() => setSelectedK(kStr)}
                    >
                      <span className="ml-sil-k">
                        k = {kStr}
                        {isOptimal && <em className="ml-opt-tag">Optimal</em>}
                      </span>
                      <span className="ml-sil-track" aria-hidden="true">
                        <i style={{width: `${widthPct}%`}} />
                      </span>
                      <strong className="ml-sil-val">{score.toFixed(4)}</strong>
                    </button>
                  )
                })}
              </div>
              {activeKEntry && (
                <div className="ml-sil-detail">
                  <b>
                    k = {activeKEntry[0]} silhouette: {activeKEntry[1].toFixed(4)}
                  </b>
                  <span>
                    {Number(activeKEntry[0]) === summary.n_clusters
                      ? `Selected configuration (${summary.n_clusters} clusters) achieves the peak silhouette score across the tested range.`
                      : `${(summary.silhouette_score - activeKEntry[1]).toFixed(4)} lower than the selected optimal k = ${summary.n_clusters}.`}
                  </span>
                </div>
              )}
              <Note>
                Clustering operates on 3 PCA components ({(summary.pca_variance_explained * 100).toFixed(1)}% variance) to avoid multi-radius distance correlation biasing centroids.
              </Note>
            </Card>
          </div>

          <Card title="Flagged Outliers (Top 10)" sub="Cells with the strongest IsolationForest anomaly scores across the 49 standardized indicators. Click any row to load its similar-area breakdown below.">
            <div
              className="table-wrap ml-table-wrap"
              tabIndex={0}
              role="region"
              aria-labelledby="ml-outliers-caption"
            >
              <table>
                <caption id="ml-outliers-caption" className="visually-hidden">
                  Top 10 flagged outlier grid cells in Bengaluru
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Cell ID</th>
                    <th scope="col">Ward</th>
                    <th scope="col">Corporation</th>
                    <th scope="col">Anomaly Score</th>
                    <th scope="col">Standardized Deviation Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.top_outliers.map(o => {
                    const active = selectedCellId === o.cell_id
                    return (
                      <tr
                        key={o.cell_id}
                        className={'ml-clickable-row' + (active ? ' current' : '')}
                        onClick={() => inspectCell(o.cell_id, true)}
                      >
                        <th scope="row">
                          <button
                            type="button"
                            className="link"
                            onClick={e => {
                              e.stopPropagation()
                              inspectCell(o.cell_id, true)
                            }}
                          >
                            {o.cell_id}
                          </button>
                        </th>
                        <td>{o.ward}</td>
                        <td>{o.corporation}</td>
                        <td>
                          <span className="ml-score-pill">{o.anomaly_score.toFixed(4)}</span>
                        </td>
                        <td className="ml-reason-cell">{o.reason}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </Card>

          <div ref={similarRef}>
            <Card
              title="Find Similar Areas"
              sub="NearestNeighbors (cosine similarity across all 49 normalized indicators). Select an outlier row, click the map, or search any grid cell."
            >
              <div className="ml-finder-controls">
                <div className="search-wrap ml-cell-search">
                  <input
                    aria-label="Search grid cell by ward or cell ID"
                    placeholder="Search ward, corporation, or cell ID (e.g. Indiranagar, 782_1435)…"
                    value={cellQuery}
                    onFocus={() => setSearchOpen(true)}
                    onBlur={() => setTimeout(() => setSearchOpen(false), 150)}
                    onChange={e => {
                      setCellQuery(e.target.value)
                      setSearchOpen(true)
                    }}
                  />
                  {searchOpen && searchMatches.length > 0 && (
                    <div className="suggestions">
                      {searchMatches.map(m => (
                        <button
                          key={m.cell_id}
                          type="button"
                          onMouseDown={e => e.preventDefault()}
                          onClick={() => {
                            inspectCell(m.cell_id)
                            setCellQuery('')
                            setSearchOpen(false)
                          }}
                        >
                          <span>
                            {m.ward} <small>({m.cell_id})</small>
                          </span>
                          <small>{m.cluster_label}</small>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
                {point && (
                  <button type="button" className="secondary" onClick={snapStudyPoint}>
                    Snap active pin ({point.name})
                  </button>
                )}
              </div>

              {cellErr && <ErrorBox>{cellErr}</ErrorBox>}
              {cellLoading && <Loading>Loading cell ML profile & nearest peers…</Loading>}

              {!cellLoading && cellInsight && (
                <div className="ml-insight-grid">
                  <div className="ml-selected-summary">
                    <small className="ml-eyebrow">SELECTED GRID CELL</small>
                    <h3>
                      {cellInsight.ward} <span>({cellInsight.cell_id})</span>
                    </h3>
                    <p className="muted">
                      {cellInsight.corporation} corporation · {cellInsight.lat.toFixed(5)}° N,{' '}
                      {cellInsight.lon.toFixed(5)}° E
                      {'distance_m' in cellInsight
                        ? ` · ${metres(cellInsight.distance_m)} from study pin`
                        : ''}
                    </p>
                    <div className="ml-badges-row">
                      <ClusterBadge
                        clusterId={cellInsight.cluster_id}
                        label={cellInsight.cluster_label}
                      />
                      <OutlierBadge
                        isOutlier={cellInsight.is_outlier}
                        anomalyScore={cellInsight.anomaly_score}
                      />
                    </div>
                    {cellInsight.is_outlier && cellInsight.reason && (
                      <p className="warn ml-reason-box">
                        <b>Why flagged:</b> {cellInsight.reason}
                      </p>
                    )}
                    <div className="toolbar ml-cell-actions">
                      <button
                        type="button"
                        className="secondary"
                        onClick={() => {
                          setPoint({
                            lat: cellInsight.lat,
                            lon: cellInsight.lon,
                            name: `${cellInsight.ward} (cell ${cellInsight.cell_id})`,
                          })
                          location.hash = '/residential'
                        }}
                      >
                        Run residential assessment →
                      </button>
                      <a
                        className="secondary"
                        href={`#/grid?cell=${encodeURIComponent(cellInsight.cell_id)}`}
                      >
                        Open in Grid Intelligence →
                      </a>
                    </div>
                  </div>

                  <div>
                    <small className="ml-eyebrow">TOP 5 MOST SIMILAR BENGALURU AREAS</small>
                    <SimilarCellsList
                      cells={cellInsight.similar_cells}
                      activeCellId={selectedCellId || undefined}
                      onSelect={s => inspectCell(s.cell_id)}
                      note="Click any similar cell to inspect its archetype and nearest peers."
                    />
                  </div>
                </div>
              )}

              {!cellLoading && !cellInsight && !cellErr && (
                <p className="empty">Choose a cell from the map, search box, or Outliers table above.</p>
              )}
            </Card>
          </div>

          {(summary.flood_susceptibility || summary.commercial_market_gap) && (
            <div className="ml-split-grid">
              {summary.flood_susceptibility && (
                <Card
                  title="Supervised Model 1: Flood Susceptibility (XGBoost + SHAP)"
                  sub={`${summary.flood_susceptibility.cv_method} across ${summary.flood_susceptibility.n_blocks} spatial blocks (${summary.flood_susceptibility.n_pos} positive, ${summary.flood_susceptibility.n_neg} negative cells).`}
                >
                  <div className="terrain-strip">
                    <div><small>ROC-AUC (OOF)</small><b>{summary.flood_susceptibility.roc_auc.toFixed(4)}</b></div>
                    <div><small>PR-AUC (OOF)</small><b>{summary.flood_susceptibility.pr_auc.toFixed(4)}</b></div>
                    <div><small>Brier Score</small><b>{summary.flood_susceptibility.brier_score.toFixed(4)}</b></div>
                    <div><small>Features (No Leak)</small><b>{summary.flood_susceptibility.feature_names.length}</b></div>
                  </div>
                  <h3>Top mean |SHAP| drivers</h3>
                  <ul className="plain">
                    {summary.flood_susceptibility.feature_importances.slice(0, 5).map(f => (
                      <li key={f.feature}><b>{f.label}</b><span>{f.mean_abs_shap.toFixed(4)}</span></li>
                    ))}
                  </ul>
                  <p className="warn ml-notice-box">{summary.flood_susceptibility.limitations}</p>
                </Card>
              )}

              {summary.commercial_market_gap && (
                <Card
                  title="Supervised Model 2: Commercial Market-Gap (LightGBM + SHAP)"
                  sub="5-fold Spatial Block CV on log1p(1 km OSM outlets) with strict target & score anti-leakage."
                >
                  <div className="table-wrap ml-table-wrap" tabIndex={0} role="region" aria-labelledby="ml-gap-caption">
                    <table>
                      <caption id="ml-gap-caption" className="visually-hidden">Commercial Market-Gap Spatial Block CV metrics</caption>
                      <thead>
                        <tr>
                          <th scope="col">Category</th>
                          <th scope="col">Log R²</th>
                          <th scope="col">Count MAE</th>
                          <th scope="col">Mean Actual</th>
                          <th scope="col">Underserved</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(summary.commercial_market_gap).map(([cat, m]) => (
                          <tr key={cat}>
                            <th scope="row">{cat}</th>
                            <td>{m.r2.toFixed(3)}</td>
                            <td>{m.mae.toFixed(2)}</td>
                            <td>{m.mean_actual.toFixed(2)}</td>
                            <td>{m.status_counts['Underserved Opportunity'] ?? 0}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <p className="fine">Structural supply-vs-expected indicator only; never implies revenue, profit, or proven unmet demand.</p>
                </Card>
              )}
            </div>
          )}
        </div>
      )}
    </Page>
  )
}
