import { useCallback, useEffect, useRef, useState } from 'react';
import {
  computeStressRescueSummary,
  exportComplianceDossierPdf,
  formatCompactDollars,
  formatWholeDollars,
  runTariffStressTest,
} from '../api';
import type { MultiAgentPipelineResponse, TariffStressResponse } from '../types';

interface TariffShockStudioProps {
  activeAgentBom: MultiAgentPipelineResponse | null;
}

interface MacroScenarioPreset {
  id: string;
  label: string;
  tag: string;
  desc: string;
  sec301: number;
  cbam: number;
  nearshore: number;
  floor: number;
}

const MACRO_PRESETS: readonly MacroScenarioPreset[] = [
  {
    id: 'baseline_2027',
    label: 'Baseline 2027',
    tag: '+0% / EUR 45',
    desc: 'Current 2027 statutory schedules with EUR 45/t EU CBAM carbon pricing and 6% nearshore friction.',
    sec301: 0,
    cbam: 45,
    nearshore: 6,
    floor: 18,
  },
  {
    id: 'trade_war_35',
    label: 'Trade War +35% Shock',
    tag: '+35% / EUR 85',
    desc: 'Broad +35% US Section 301 hike paired with EUR 85/t EU CBAM carbon border levy and 10% nearshore premium.',
    sec301: 35,
    cbam: 85,
    nearshore: 10,
    floor: 20,
  },
  {
    id: 'extreme_60_cbam',
    label: 'Extreme +60% + EUR 120 CBAM',
    tag: '+60% / EUR 120',
    desc: 'Severe +60% US tariff escalation combined with EUR 120/t carbon border price and 15% nearshoring cost.',
    sec301: 60,
    cbam: 120,
    nearshore: 15,
    floor: 22,
  },
];

export function TariffShockStudio({ activeAgentBom }: TariffShockStudioProps) {
  const [sourceMode, setSourceMode] = useState<'portfolio50' | 'agentBom'>('portfolio50');
  const [activePresetId, setActivePresetId] = useState<string>('trade_war_35');
  const [sec301Pct, setSec301Pct] = useState<number>(35);
  const [cbamEur, setCbamEur] = useState<number>(85);
  const [nearshorePct, setNearshorePct] = useState<number>(10);
  const [marginFloorPct, setMarginFloorPct] = useState<number>(20);

  const [result, setResult] = useState<TariffStressResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string>('');
  const [exportingPdf, setExportingPdf] = useState<boolean>(false);
  const [pdfNotice, setPdfNotice] = useState<string>('');
  const [copiedSha, setCopiedSha] = useState<boolean>(false);

  const requestSeqRef = useRef<number>(0);
  const abortRef = useRef<AbortController | null>(null);

  const runSimulation = useCallback(
    async (
      s301: number,
      cbam: number,
      nearshore: number,
      floor: number,
      mode: 'portfolio50' | 'agentBom',
      bom: MultiAgentPipelineResponse | null
    ) => {
      abortRef.current?.abort();
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      const reqId = ++requestSeqRef.current;

      setLoading(true);
      setError('');
      setPdfNotice('');

      const useBom = mode === 'agentBom' && bom && bom.lines.length > 0;
      const customItems = useBom
        ? bom.lines.map((ln) => ({
            sku_code: ln.sku_code,
            product_name: ln.product_name,
            materials: ln.materials,
            hs_code: ln.hs_code,
            unit_price_usd: ln.unit_price_usd,
            quantity: ln.quantity,
            origin_country: ln.origin_country,
            target_market: ln.target_market,
          }))
        : undefined;

      try {
        const resp = await runTariffStressTest(
          {
            us_section301_shock_pct: s301,
            eu_cbam_eur_per_ton: cbam,
            nearshore_logistics_premium_pct: nearshore,
            target_margin_floor_pct: floor,
            custom_items: customItems,
            portfolio_label: useBom
              ? `Active 4-Agent BOM (${bom.filename})`
              : '50-SKU Flagship Cross-Border Portfolio',
          },
          ctrl.signal
        );
        if (reqId !== requestSeqRef.current) return;
        setResult(resp);
      } catch (err) {
        if (reqId !== requestSeqRef.current) return;
        if (err instanceof DOMException && err.name === 'AbortError') return;
        setResult(null);
        setError(err instanceof Error ? err.message : 'Macro tariff stress test failed');
      } finally {
        if (reqId === requestSeqRef.current) {
          setLoading(false);
        }
      }
    },
    []
  );

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void runSimulation(sec301Pct, cbamEur, nearshorePct, marginFloorPct, sourceMode, activeAgentBom);
    }, 90);
    return () => {
      window.clearTimeout(timer);
    };
  }, [sec301Pct, cbamEur, nearshorePct, marginFloorPct, sourceMode, activeAgentBom, runSimulation]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  function applyPreset(preset: MacroScenarioPreset) {
    setActivePresetId(preset.id);
    setSec301Pct(preset.sec301);
    setCbamEur(preset.cbam);
    setNearshorePct(preset.nearshore);
    setMarginFloorPct(preset.floor);
  }

  async function handleExportPdf() {
    if (!result) return;
    setExportingPdf(true);
    setPdfNotice('');
    setError('');
    try {
      const { blob, filename, sha256 } = await exportComplianceDossierPdf({
        report_type: 'tariff_stress',
        stress_result: result,
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
      setPdfNotice(`Exported ${filename} (${(blob.size / 1024).toFixed(1)} KB, SHA-256 ${sha256.slice(0, 12)})`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'PDF export failed');
    } finally {
      setExportingPdf(false);
    }
  }

  async function handleCopySha() {
    if (!result?.stress_fingerprint_sha256) return;
    try {
      await navigator.clipboard.writeText(result.stress_fingerprint_sha256);
      setCopiedSha(true);
      window.setTimeout(() => setCopiedSha(false), 1800);
    } catch {
      setCopiedSha(false);
    }
  }

  const activePreset = MACRO_PRESETS.find((p) => p.id === activePresetId) || null;
  const rescueSummary = result ? computeStressRescueSummary(result) : null;

  // Compute Swiss SVG CFO EBITDA Bridge Waterfall geometry cleanly (handles both positive & negative EBITDA)
  const waterfallGeometry = (() => {
    if (!result) return { bars: [], zeroY: 192 };
    const nodes = result.waterfall;
    const levels: number[] = [0];
    let probe = nodes[0]?.amount_usd || 0;
    levels.push(probe);
    for (const node of nodes) {
      if (node.kind === 'total' || node.kind === 'subtotal') {
        levels.push(node.amount_usd);
        probe = node.amount_usd;
      } else {
        probe += node.amount_usd;
        levels.push(probe);
      }
    }
    const maxVal = Math.max(1, ...levels);
    const minVal = Math.min(0, ...levels);
    const domainMax = maxVal * 1.14;
    const domainMin = minVal < 0 ? minVal * 1.18 : 0;
    const span = Math.max(1, domainMax - domainMin);

    const chartTop = 28;
    const chartBot = 192;
    const chartH = chartBot - chartTop;
    const scaleY = (v: number) => chartTop + ((domainMax - v) / span) * chartH;
    const zeroY = scaleY(0);

    let running = nodes[0]?.amount_usd || 0;
    const bars = nodes.map((node, idx) => {
      let y1: number;
      let y2: number;
      let endLevel: number;
      if (node.kind === 'total' || node.kind === 'subtotal') {
        y1 = scaleY(node.amount_usd);
        y2 = zeroY;
        running = node.amount_usd;
        endLevel = node.amount_usd;
      } else {
        const nextVal = running + node.amount_usd;
        y1 = scaleY(running);
        y2 = scaleY(nextVal);
        running = nextVal;
        endLevel = nextVal;
      }
      const barTop = Math.min(y1, y2);
      const barH = Math.max(4, Math.abs(y2 - y1));
      const fill =
        node.kind === 'negative'
          ? '#C84B31'
          : node.kind === 'positive'
            ? '#2D6A4F'
            : node.kind === 'subtotal'
              ? '#4A4A4A'
              : '#111111';
      return {
        ...node,
        idx,
        x: 32 + idx * 134,
        w: 96,
        barTop,
        barH,
        endY: scaleY(endLevel),
        isBelowZero: (node.kind === 'total' || node.kind === 'subtotal') && node.amount_usd < 0,
        fill,
      };
    });
    return { bars, zeroY };
  })();
  const waterfallBars = waterfallGeometry.bars;

  return (
    <div className="stack-16" data-testid="tariff-shock-studio">
      {/* Top CFO Stress Control Deck */}
      <section className="card gallery-card">
        <div className="card-header">
          <div style={{ minWidth: 0 }}>
            <h1 className="section-title">50-SKU Macro Tariff Shock &amp; Origin Rescue Lab</h1>
            <p className="section-subtitle">
              Stress-test portfolio EBITDA against US Section 301 escalations, EU CBAM carbon
              border levies, and nearshoring logistics premiums, then quantify AI-rescued margin.
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            {loading && <span className="badge badge-neutral mono">Simulating…</span>}
            <button
              type="button"
              className="btn-primary"
              onClick={() => void handleExportPdf()}
              disabled={exportingPdf || !result}
              data-testid="export-stress-pdf-btn"
            >
              {exportingPdf ? 'Compiling PDF…' : 'Export Compliance Dossier (.PDF)'}
            </button>
          </div>
        </div>

        {/* Portfolio Source Toggle + 3 CFO Macro Scenario Presets */}
        <div className="stress-toolbar">
          <div className="preset-bar" style={{ marginBottom: 0 }}>
            <span className="preset-bar-label">Macro Shock Scenarios</span>
            <div className="preset-btn-group">
              {MACRO_PRESETS.map((preset) => {
                const isSelected = activePresetId === preset.id;
                return (
                  <button
                    key={preset.id}
                    type="button"
                    className={`preset-pill-btn ${isSelected ? 'active' : ''}`}
                    aria-pressed={isSelected}
                    onClick={() => applyPreset(preset)}
                    data-testid={`stress-preset-${preset.id}`}
                  >
                    <span>{preset.label}</span>
                    <span className="preset-pill-tag mono">{preset.tag}</span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="preset-bar" style={{ marginBottom: 0 }}>
            <span className="preset-bar-label">Portfolio Scope</span>
            <div className="segmented-group" role="group" aria-label="Stress Test Portfolio Source">
              <button
                type="button"
                className={`seg-btn ${sourceMode === 'portfolio50' ? 'active' : ''}`}
                onClick={() => setSourceMode('portfolio50')}
                data-testid="source-50sku-btn"
              >
                50-SKU Retail Portfolio
              </button>
              <button
                type="button"
                className={`seg-btn ${sourceMode === 'agentBom' ? 'active' : ''}`}
                disabled={!activeAgentBom || activeAgentBom.lines.length === 0}
                onClick={() => setSourceMode('agentBom')}
                data-testid="source-agent-bom-btn"
              >
                {activeAgentBom
                  ? `Active 4-Agent BOM (${activeAgentBom.lines.length})`
                  : 'Run 4-Agent BOM First'}
              </button>
            </div>
          </div>
        </div>

        {activePreset && (
          <p className="preset-bar-desc" style={{ marginTop: 8, marginBottom: 16 }}>
            {activePreset.desc}
          </p>
        )}

        {/* 4 Interactive CFO Macro Shock Sliders */}
        <div className="stress-sliders-grid">
          <div className="control-block">
            <div className="control-label-row">
              <label htmlFor="shock-sec301">US Section 301 Shock</label>
              <span className="control-val alert" data-testid="val-sec301">
                +{sec301Pct.toFixed(0)}%
              </span>
            </div>
            <input
              id="shock-sec301"
              type="range"
              min={0}
              max={60}
              step={1}
              value={sec301Pct}
              onChange={(e) => {
                setActivePresetId('custom');
                setSec301Pct(Number(e.target.value));
              }}
            />
          </div>

          <div className="control-block">
            <div className="control-label-row">
              <label htmlFor="shock-cbam">EU CBAM Carbon Levy</label>
              <span className="control-val alert" data-testid="val-cbam">
                EUR {cbamEur.toFixed(0)}/t
              </span>
            </div>
            <input
              id="shock-cbam"
              type="range"
              min={0}
              max={120}
              step={5}
              value={cbamEur}
              onChange={(e) => {
                setActivePresetId('custom');
                setCbamEur(Number(e.target.value));
              }}
            />
          </div>

          <div className="control-block">
            <div className="control-label-row">
              <label htmlFor="shock-nearshore">Nearshore Logistics Premium</label>
              <span className="control-val" data-testid="val-nearshore">
                +{nearshorePct.toFixed(0)}%
              </span>
            </div>
            <input
              id="shock-nearshore"
              type="range"
              min={0}
              max={40}
              step={1}
              value={nearshorePct}
              onChange={(e) => {
                setActivePresetId('custom');
                setNearshorePct(Number(e.target.value));
              }}
            />
          </div>

          <div className="control-block">
            <div className="control-label-row">
              <label htmlFor="shock-floor">CFO Margin Floor Threshold</label>
              <span className="control-val" data-testid="val-floor">
                {marginFloorPct.toFixed(0)}%
              </span>
            </div>
            <input
              id="shock-floor"
              type="range"
              min={5}
              max={45}
              step={1}
              value={marginFloorPct}
              onChange={(e) => {
                setActivePresetId('custom');
                setMarginFloorPct(Number(e.target.value));
              }}
            />
          </div>
        </div>

        {pdfNotice && (
          <div className="pdf-notice-bar" role="status" data-testid="stress-pdf-notice">
            <span className="badge badge-sage">PDF Verified</span>
            <span className="mono">{pdfNotice}</span>
          </div>
        )}

        {error && (
          <div className="error-banner" role="alert" style={{ marginTop: 12, marginBottom: 0 }}>
            {error}
          </div>
        )}
      </section>

      {result && rescueSummary && (
        <>
          {/* 4 Institutional Financial Impact KPIs */}
          <section className="kpi-grid" aria-label="Macro Stress Financial KPIs" data-testid="stress-kpi-strip">
            <div className="kpi-card terracotta">
              <div className="kpi-label">Unmitigated EBITDA Exposure</div>
              <div
                className="kpi-value mono"
                style={{ color: 'var(--terracotta-text)' }}
                data-testid="stress-kpi-exposure"
              >
                -{formatCompactDollars(result.summary.ebitda_exposure_usd)}
              </div>
              <div className="kpi-detail">
                Tax+CBAM {formatCompactDollars(result.summary.shocked_total_duty_and_cbam_usd)} (was{' '}
                {formatCompactDollars(result.summary.baseline_total_duty_usd)})
              </div>
            </div>

            <div className="kpi-card sage">
              <div className="kpi-label">AI Origin Reroute Rescue</div>
              <div
                className="kpi-value mono"
                style={{ color: 'var(--sage-text)' }}
                data-testid="stress-kpi-rescued"
              >
                +{formatCompactDollars(result.summary.rescued_margin_usd)}
              </div>
              <div className="kpi-detail">
                {result.summary.rescue_recovery_pct.toFixed(1)}% shock recovered across{' '}
                {result.summary.skus_recommended_to_reroute} SKUs
              </div>
            </div>

            <div className="kpi-card ink">
              <div className="kpi-label">Margin Floor Breaches</div>
              <div className="kpi-value mono" data-testid="stress-kpi-breaches">
                {result.summary.breached_before_reroute_count} →{' '}
                {result.summary.breached_after_reroute_count}
              </div>
              <div className="kpi-detail">
                {rescueSummary.breachesEliminated} rescued · avg{' '}
                {result.summary.shocked_avg_margin_pct.toFixed(1)}% →{' '}
                {result.summary.rerouted_avg_margin_pct.toFixed(1)}% (floor{' '}
                {result.params.target_margin_floor_pct.toFixed(0)}%)
              </div>
            </div>

            <div className="kpi-card ink">
              <div className="kpi-label">SHA-256 Stress Audit Seal</div>
              <div className="sha-row">
                <span className="sha-digest mono" data-testid="stress-sha256">
                  {result.stress_fingerprint_sha256.slice(0, 18)}…
                </span>
                <button type="button" className="sha-copy-btn" onClick={() => void handleCopySha()}>
                  {copiedSha ? 'Copied' : 'Copy'}
                </button>
              </div>
              <div className="kpi-detail">
                {result.summary.total_skus} SKUs ·{' '}
                {formatCompactDollars(result.summary.total_annual_revenue_usd)} annual GMV
              </div>
            </div>
          </section>

          {/* Swiss Architectural Pure-SVG CFO EBITDA Bridge Waterfall */}
          <section className="card">
            <div className="card-header" style={{ marginBottom: 12 }}>
              <div>
                <h2 className="subsection-title">CFO Portfolio EBITDA Bridge Waterfall</h2>
                <p className="section-subtitle">
                  Annual contribution profit bridge from pre-shock baseline through Section 301 and
                  EU CBAM erosion to LoomPulse AI origin rescue.
                </p>
              </div>
              <div style={{ display: 'flex', gap: 16, fontSize: 12, color: 'var(--ink-secondary)', flexWrap: 'wrap' }}>
                <span>
                  <span className="swatch-ink" />
                  EBITDA Total
                </span>
                <span>
                  <span className="swatch-terracotta" />
                  Tariff / CBAM Erosion
                </span>
                <span>
                  <span className="swatch-sage" />
                  AI Reroute Rescue
                </span>
              </div>
            </div>

            <div className="svg-scroll-frame">
              <svg
                viewBox="0 0 848 242"
                role="img"
                aria-label="CFO portfolio EBITDA bridge waterfall chart"
                style={{ width: '100%', height: 'auto', display: 'block', maxHeight: 260 }}
                data-testid="stress-waterfall-svg"
              >
                <line
                  x1={20}
                  y1={waterfallGeometry.zeroY}
                  x2={828}
                  y2={waterfallGeometry.zeroY}
                  stroke="#C9CBC8"
                  strokeWidth={1}
                />
                {waterfallBars.map((b, idx) => {
                  const nextBar = waterfallBars[idx + 1];
                  const valText =
                    b.kind === 'positive'
                      ? `+${formatCompactDollars(b.amount_usd)}`
                      : formatCompactDollars(b.amount_usd);
                  const shortLabels = [
                    'Baseline EBITDA',
                    `Sec. 301 (+${result.params.us_section301_shock_pct.toFixed(0)}%)`,
                    `EU CBAM (EUR ${result.params.eu_cbam_eur_per_ton.toFixed(0)})`,
                    'Shocked EBITDA',
                    'AI Origin Rescue',
                    'Post-Rescue EBITDA',
                  ];
                  const labelY = b.isBelowZero
                    ? Math.min(202, b.barTop + b.barH + 13)
                    : Math.max(16, b.barTop - 8);
                  return (
                    <g key={b.id}>
                      {nextBar && (
                        <line
                          x1={b.x + b.w}
                          y1={b.endY}
                          x2={nextBar.x}
                          y2={b.endY}
                          stroke="#C9CBC8"
                          strokeDasharray="3 3"
                          strokeWidth={1}
                        />
                      )}
                      <rect
                        x={b.x}
                        y={b.barTop}
                        width={b.w}
                        height={b.barH}
                        rx={3}
                        fill={b.fill}
                      />
                      <text
                        x={b.x + b.w / 2}
                        y={labelY}
                        fontSize="12"
                        fontWeight="700"
                        fill={b.fill}
                        textAnchor="middle"
                        fontFamily="JetBrains Mono, monospace"
                      >
                        {valText}
                      </text>
                      <text
                        x={b.x + b.w / 2}
                        y={218}
                        fontSize="11.5"
                        fontWeight="600"
                        fill="#111111"
                        textAnchor="middle"
                        fontFamily="Inter, Helvetica Neue, sans-serif"
                      >
                        {shortLabels[idx] || b.label}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>
          </section>

          {/* 5-Vertical Supply-Chain Exposure Matrix */}
          <section className="card">
            <div className="card-header" style={{ marginBottom: 12 }}>
              <div>
                <h2 className="subsection-title">5-Vertical Supply-Chain Risk Matrix</h2>
                <p className="section-subtitle">
                  Shock exposure, AI-rescued margin, and margin floor breaches broken down across
                  cross-border merchandise categories.
                </p>
              </div>
            </div>
            <div className="vertical-matrix-grid">
              {result.category_breakdown.map((cat) => (
                <div key={cat.vertical} className="vertical-cell">
                  <div className="vertical-cell-head">
                    <strong style={{ fontSize: 13, color: 'var(--ink)' }}>{cat.vertical}</strong>
                    <span className="badge badge-neutral mono">{cat.sku_count} SKUs</span>
                  </div>
                  <div className="vertical-metrics">
                    <div>
                      <div className="inspector-label">EBITDA Hit</div>
                      <div className="mono" style={{ fontWeight: 700, color: 'var(--terracotta-text)' }}>
                        -{formatCompactDollars(cat.ebitda_exposure_usd)}
                      </div>
                    </div>
                    <div>
                      <div className="inspector-label">AI Rescued</div>
                      <div className="mono" style={{ fontWeight: 700, color: 'var(--sage-text)' }}>
                        +{formatCompactDollars(cat.rescued_margin_usd)}
                      </div>
                    </div>
                    <div>
                      <div className="inspector-label">Floor Breach</div>
                      <div className="mono" style={{ fontWeight: 700, color: 'var(--ink)' }}>
                        {cat.breached_before} → {cat.breached_after}
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* Top High-Risk SKUs Requiring Immediate Origin Rerouting */}
          <section className="card">
            <div className="card-header">
              <div>
                <h2 className="subsection-title">Top Urgent SKUs for Immediate Origin Switch</h2>
                <p className="section-subtitle">
                  Highest-exposure SKUs ranked by margin floor breach, annual EBITDA erosion, and
                  verifiable FTA origin rescue value.
                </p>
              </div>
              <span className="badge badge-neutral mono">
                Top {result.top_urgent_skus.length} of {result.summary.total_skus} SKUs
              </span>
            </div>

            <div
              tabIndex={0}
              role="region"
              aria-labelledby="stress-urgent-caption"
              className="table-wrapper pipeline-table-wrapper"
              data-testid="stress-urgent-table"
            >
              <table className="ledger-table">
                <caption id="stress-urgent-caption">
                  Priority Origin-Switch &amp; Margin Rescue Schedule ({result.portfolio_label})
                </caption>
                <thead>
                  <tr>
                    <th scope="col">SKU &amp; Vertical</th>
                    <th scope="col">HS-10</th>
                    <th scope="col">Pre → Post Margin</th>
                    <th scope="col">Rerouted Margin</th>
                    <th scope="col">EBITDA Hit</th>
                    <th scope="col">Rescued $</th>
                    <th scope="col">AI Origin Route</th>
                    <th scope="col">Action Tier</th>
                  </tr>
                </thead>
                <tbody>
                  {result.top_urgent_skus.map((sku) => {
                    const tierBadge =
                      sku.action_tier === 'URGENT_REROUTE' || sku.action_tier === 'REPRICE_ALERT'
                        ? 'badge-terracotta'
                        : sku.action_tier === 'OPTIMIZE_ORIGIN'
                          ? 'badge-warn'
                          : 'badge-sage';
                    return (
                      <tr key={sku.sku_code} data-testid={`stress-sku-${sku.sku_code}`}>
                        <th scope="row">
                          <span className="mono" style={{ color: 'var(--sage-text)', marginRight: 8 }}>
                            {sku.sku_code}
                          </span>
                          <span style={{ fontWeight: 600, color: 'var(--ink)' }}>
                            {sku.product_name.length > 34
                              ? `${sku.product_name.slice(0, 34)}…`
                              : sku.product_name}
                          </span>
                        </th>
                        <td data-label="HS-10" className="mono">
                          {sku.hs_code}
                        </td>
                        <td data-label="Pre → Post Margin" className="mono">
                          {sku.baseline_margin_pct.toFixed(1)}% →{' '}
                          <strong
                            style={{
                              color: sku.floor_breached_shock
                                ? 'var(--terracotta-text)'
                                : 'var(--ink)',
                            }}
                          >
                            {sku.shocked_margin_pct.toFixed(1)}%
                          </strong>
                        </td>
                        <td
                          data-label="Rerouted Margin"
                          className="mono"
                          style={{ fontWeight: 700, color: 'var(--sage-text)' }}
                        >
                          {sku.rerouted_margin_pct.toFixed(1)}%
                        </td>
                        <td
                          data-label="EBITDA Hit"
                          className="mono"
                          style={{ color: 'var(--terracotta-text)' }}
                        >
                          -{formatWholeDollars(sku.ebitda_exposure_usd)}
                        </td>
                        <td
                          data-label="Rescued $"
                          className="mono"
                          style={{ fontWeight: 700, color: 'var(--sage-text)' }}
                        >
                          +{formatWholeDollars(sku.rescued_margin_usd)}
                        </td>
                        <td data-label="AI Origin Route" className="mono">
                          {sku.origin_country} → <strong>{sku.recommended_origin}</strong> ({sku.primary_market})
                        </td>
                        <td data-label="Action Tier">
                          <span className={`badge ${tierBadge}`}>{sku.action_tier}</span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
