import { useEffect, useState } from 'react';
import { formatSignedDollars, runLiveSimulation } from '../api';
import type { EconomicsReport, SavedSkuRecord } from '../types';

interface TariffSimulatorProps {
  skus: SavedSkuRecord[];
  activeSku: SavedSkuRecord;
  selectedMarket: string;
  onSelectSku: (sku: SavedSkuRecord) => void;
  onSelectMarket: (marketCode: string) => void;
  onOpenCompliance: (marketCode: string) => void;
}

const ORIGINS = [
  { code: 'CN', label: 'CN' },
  { code: 'VN', label: 'VN' },
  { code: 'MX', label: 'MX' },
  { code: 'IN', label: 'IN' },
];

const MODES = [
  { code: 'ocean', label: 'Ocean' },
  { code: 'air', label: 'Air' },
  { code: 'express', label: 'Express' },
];

export function TariffSimulator({
  skus,
  activeSku,
  selectedMarket,
  onSelectSku,
  onSelectMarket,
  onOpenCompliance,
}: TariffSimulatorProps) {
  const [fobUsd, setFobUsd] = useState<number>(activeSku.fob_usd);
  const [retailUsd, setRetailUsd] = useState<number>(activeSku.retail_price_usd);
  const [tariffShockPct, setTariffShockPct] = useState<number>(0);
  const [freightMult, setFreightMult] = useState<number>(1.0);
  const [originCountry, setOriginCountry] = useState<string>(activeSku.origin_country);
  const [shippingMode, setShippingMode] = useState<string>(
    String(activeSku.input_payload.shipping_mode || 'ocean')
  );
  const [simReport, setSimReport] = useState<EconomicsReport>(activeSku.audit_result.economics);
  const [simLoading, setSimLoading] = useState<boolean>(false);
  const [simError, setSimError] = useState<string>('');

  useEffect(() => {
    setFobUsd(activeSku.fob_usd);
    setRetailUsd(activeSku.retail_price_usd);
    setTariffShockPct(0);
    setFreightMult(1.0);
    setOriginCountry(activeSku.origin_country);
    setShippingMode(String(activeSku.input_payload.shipping_mode || 'ocean'));
    setSimReport(activeSku.audit_result.economics);
    setSimError('');
  }, [activeSku]);

  useEffect(() => {
    const isBaseline =
      fobUsd === activeSku.fob_usd &&
      retailUsd === activeSku.retail_price_usd &&
      tariffShockPct === 0 &&
      freightMult === 1.0 &&
      originCountry === activeSku.origin_country &&
      shippingMode === String(activeSku.input_payload.shipping_mode || 'ocean');

    if (isBaseline) {
      setSimReport(activeSku.audit_result.economics);
      return;
    }

    let cancelled = false;
    const timer = window.setTimeout(async () => {
      setSimLoading(true);
      setSimError('');
      try {
        const next = await runLiveSimulation({
          sku_code: activeSku.sku_code,
          product_name: activeSku.product_name,
          hs_code: activeSku.hs_code,
          fob_usd: fobUsd,
          retail_price_usd: retailUsd,
          weight_kg: Number(activeSku.input_payload.weight_kg || 0.5),
          volume_cbm: Number(activeSku.input_payload.volume_cbm || 0.004),
          shipping_mode: shippingMode,
          origin_country: originCountry,
          tariff_shock_pct: tariffShockPct,
          freight_multiplier: freightMult,
          marketing_cac_usd: Number(activeSku.input_payload.marketing_cac_usd || 8.0),
          annual_units: Number(activeSku.input_payload.annual_units || 10000),
        });
        if (!cancelled) {
          setSimReport(next);
        }
      } catch (err) {
        if (!cancelled) {
          setSimError(err instanceof Error ? err.message : 'Simulation failed');
        }
      } finally {
        if (!cancelled) {
          setSimLoading(false);
        }
      }
    }, 120);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [activeSku, fobUsd, retailUsd, tariffShockPct, freightMult, originCountry, shippingMode]);

  const cls = activeSku.audit_result.classification;
  const shift = simReport.summary.origin_shift_simulation;
  const selectedMarketRow =
    simReport.markets.find((m) => m.market_code === selectedMarket) || simReport.markets[0];

  return (
    <div className="grid-main">
      {/* Left SKU Portfolio Sidebar (#F6F7F8 Swiss Rail) */}
      <aside className="card-rail" aria-label="Audited SKU Portfolio">
        <div className="card-header" style={{ marginBottom: 12 }}>
          <h2 className="subsection-title">Audited SKUs ({skus.length})</h2>
        </div>
        <div className="sku-rail">
          {skus.map((sku) => {
            const isSelected = sku.audit_id === activeSku.audit_id;
            return (
              <div
                key={sku.audit_id}
                className={`sku-item ${isSelected ? 'active' : ''}`}
              >
                <div className="sku-item-top">
                  <button
                    type="button"
                    className="sku-select-btn"
                    onClick={() => onSelectSku(sku)}
                    data-testid={`sku-rail-${sku.sku_code}`}
                  >
                    {sku.sku_code}
                  </button>
                  <span className="sku-hs-tag">HS {sku.hs_code}</span>
                </div>
                <div className="sku-name">{sku.product_name}</div>
                <div className="sku-metrics-row">
                  <span>
                    Best: <strong className="mono">{sku.best_market} {sku.best_margin_pct.toFixed(1)}%</strong>
                  </span>
                  <span
                    style={{
                      color: sku.block_count > 0 ? 'var(--alert-text)' : 'var(--emerald-text)',
                      fontWeight: 600,
                    }}
                  >
                    {sku.block_count > 0 ? `${sku.block_count} Blocks` : 'Cleared'}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      </aside>

      {/* Main 8-Market Simulator Workspace */}
      <div className="stack-16">
        {/* Institutional KPI Strip */}
        <section className="kpi-grid" aria-label="Unit Economics KPIs">
          <div className="kpi-card ink">
            <div className="kpi-label">Classified HS-10 Code</div>
            <div className="kpi-value mono" data-testid="kpi-hs-code">
              {cls.hs_code}
            </div>
            <div className="kpi-detail">
              {Math.round(cls.confidence * 100)}% confidence · {cls.category}
            </div>
          </div>

          <div className="kpi-card emerald">
            <div className="kpi-label">Top-Margin Corridor</div>
            <div className="kpi-value" data-testid="kpi-best-market">
              {simReport.summary.best_market}{' '}
              <span className="mono" style={{ color: 'var(--emerald-text)' }}>
                {simReport.summary.best_net_margin_pct.toFixed(1)}%
              </span>
            </div>
            <div className="kpi-detail">{simReport.summary.best_market_name}</div>
          </div>

          <div className="kpi-card alert">
            <div className="kpi-label">Focused Market ({selectedMarketRow.market_code})</div>
            <div className="kpi-value mono" data-testid="kpi-selected-margin">
              {selectedMarketRow.net_margin_pct.toFixed(1)}%
            </div>
            <div className="kpi-detail">
              Duty {selectedMarketRow.effective_duty_rate_pct.toFixed(1)}% · Drag -
              {selectedMarketRow.margin_erosion_pct.toFixed(1)}pp
            </div>
          </div>

          <div className="kpi-card emerald">
            <div className="kpi-label">
              Origin Shift ({shift.current_origin} → {shift.alternative_origin} US)
            </div>
            <div
              className="kpi-value mono"
              style={{
                color: shift.annual_us_profit_delta_usd >= 0 ? 'var(--emerald-text)' : 'var(--alert-text)',
              }}
            >
              {formatSignedDollars(shift.annual_us_profit_delta_usd)}
            </div>
            <div className="kpi-detail">
              Annual US delta ({simReport.annual_units.toLocaleString()} units)
            </div>
          </div>
        </section>

        {/* Interactive Sensitivity & Landed-Cost Card */}
        <section className="card">
          <div className="card-header">
            <div style={{ minWidth: 0 }}>
              <h1 className="section-title">{activeSku.product_name}</h1>
              <p className="section-subtitle">{cls.tariff_citation}</p>
            </div>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              {simLoading && <span className="badge badge-neutral">Recalculating…</span>}
              <button
                type="button"
                className="btn-secondary"
                onClick={() => onOpenCompliance(selectedMarketRow.market_code)}
              >
                Inspect {selectedMarketRow.market_code} Compliance
              </button>
            </div>
          </div>

          {simError && <div className="error-banner">{simError}</div>}

          <div className="controls-grid">
            <div className="control-block">
              <div className="control-label-row">
                <label htmlFor="slider-fob">Factory FOB Cost</label>
                <span className="control-val">${fobUsd.toFixed(2)}</span>
              </div>
              <input
                id="slider-fob"
                type="range"
                min={2}
                max={Math.max(80, Math.round(activeSku.fob_usd * 3))}
                step={0.5}
                value={fobUsd}
                onChange={(e) => setFobUsd(Number(e.target.value))}
              />
            </div>

            <div className="control-block">
              <div className="control-label-row">
                <label htmlFor="slider-retail">Target Retail Price</label>
                <span className="control-val">${retailUsd.toFixed(2)}</span>
              </div>
              <input
                id="slider-retail"
                type="range"
                min={15}
                max={Math.max(220, Math.round(activeSku.retail_price_usd * 2))}
                step={1}
                value={retailUsd}
                onChange={(e) => setRetailUsd(Number(e.target.value))}
              />
            </div>

            <div className="control-block">
              <div className="control-label-row">
                <label htmlFor="slider-shock">Tariff Shock Stress Test</label>
                <span className="control-val alert" data-testid="tariff-shock-val">
                  +{tariffShockPct.toFixed(0)}% duty
                </span>
              </div>
              <input
                id="slider-shock"
                type="range"
                min={0}
                max={45}
                step={1}
                value={tariffShockPct}
                onChange={(e) => setTariffShockPct(Number(e.target.value))}
              />
            </div>

            <div className="control-block">
              <div className="control-label-row">
                <label htmlFor="slider-freight">Freight Rate Multiplier</label>
                <span className="control-val">{freightMult.toFixed(2)}x</span>
              </div>
              <input
                id="slider-freight"
                type="range"
                min={0.7}
                max={2.2}
                step={0.05}
                value={freightMult}
                onChange={(e) => setFreightMult(Number(e.target.value))}
              />
            </div>

            <div className="control-block">
              <div className="control-label-row">
                <span>Manufacturing Origin</span>
                <span className="control-val">{originCountry}</span>
              </div>
              <div className="segmented-group" role="group" aria-label="Manufacturing Origin">
                {ORIGINS.map((o) => (
                  <button
                    key={o.code}
                    type="button"
                    className={`seg-btn ${originCountry === o.code ? 'active' : ''}`}
                    onClick={() => setOriginCountry(o.code)}
                    data-testid={`origin-btn-${o.code}`}
                  >
                    {o.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="control-block">
              <div className="control-label-row">
                <span>Freight Mode</span>
                <span className="control-val">{shippingMode.toUpperCase()}</span>
              </div>
              <div className="segmented-group" role="group" aria-label="Shipping Mode">
                {MODES.map((m) => (
                  <button
                    key={m.code}
                    type="button"
                    className={`seg-btn ${shippingMode === m.code ? 'active' : ''}`}
                    onClick={() => setShippingMode(m.code)}
                  >
                    {m.label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Swiss Minimal SVG 8-Market Margin vs. Tariff Drag Chart */}
          <div
            style={{
              background: 'var(--white)',
              border: '1px solid var(--border)',
              borderRadius: 'var(--radius-md)',
              padding: '14px 16px',
              marginBottom: 18,
            }}
          >
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                marginBottom: 10,
                flexWrap: 'wrap',
                gap: 8,
              }}
            >
              <strong style={{ fontSize: 13, color: 'var(--ink)' }}>
                8-Corridor Net Contribution Margin vs. Duty &amp; Tax Drag
              </strong>
              <div style={{ display: 'flex', gap: 16, fontSize: 12, color: 'var(--ink-secondary)', flexWrap: 'wrap' }}>
                <span>
                  <span className="swatch-emerald" />
                  Healthy (&ge;24%)
                </span>
                <span>
                  <span className="swatch-ink" />
                  Watch (12% to 24%)
                </span>
                <span>
                  <span className="swatch-alert" />
                  Risk (&lt;12%) / Duty Drag
                </span>
              </div>
            </div>

            <div className="svg-scroll-frame">
              <svg
                viewBox="0 0 820 202"
                role="img"
                aria-label="Net margin comparison across 8 destination markets"
                style={{ width: '100%', height: 'auto', display: 'block', maxHeight: 220 }}
              >
                {[0, 15, 30, 45, 60].map((tick) => {
                  const x = 90 + (tick / 65) * 600;
                  return (
                    <g key={tick}>
                      <line x1={x} y1={12} x2={x} y2={178} stroke="#E5E5E3" strokeDasharray="3 3" />
                      <text x={x} y={194} fontSize="11" fill="#5C5C5C" textAnchor="middle" fontFamily="JetBrains Mono, monospace">
                        {tick}%
                      </text>
                    </g>
                  );
                })}
                {simReport.markets.map((m, idx) => {
                  const y = 16 + idx * 20;
                  const clampedMargin = Math.max(0, Math.min(65, m.net_margin_pct));
                  const barW = (clampedMargin / 65) * 600;
                  const erosionW = Math.min(600 - barW, (Math.max(0, m.margin_erosion_pct) / 65) * 600);
                  const fill =
                    m.margin_grade === 'HEALTHY'
                      ? '#0F7B4F'
                      : m.margin_grade === 'WATCH'
                        ? '#111111'
                        : '#E5531A';
                  const isSelected = m.market_code === selectedMarket;
                  return (
                    <g
                      key={m.market_code}
                      style={{ cursor: 'pointer' }}
                      onClick={() => onSelectMarket(m.market_code)}
                    >
                      {isSelected && (
                        <rect x={4} y={y - 2} width={812} height={18} rx={4} fill="#EBF7F1" />
                      )}
                      <text
                        x={12}
                        y={y + 11}
                        fontSize="12"
                        fontWeight={isSelected ? '700' : '600'}
                        fill={isSelected ? '#0A5C3B' : '#111111'}
                        fontFamily="JetBrains Mono, monospace"
                      >
                        {m.market_code}
                      </text>
                      <rect x={90} y={y + 1} width={Math.max(2, barW)} height={12} rx={2} fill={fill} />
                      {erosionW > 1 && (
                        <rect
                          x={90 + barW}
                          y={y + 1}
                          width={erosionW}
                          height={12}
                          rx={2}
                          fill="#E5531A"
                          opacity={0.35}
                        />
                      )}
                      <text
                        x={702}
                        y={y + 11}
                        fontSize="11.5"
                        fontWeight="600"
                        fill="#111111"
                        fontFamily="JetBrains Mono, monospace"
                      >
                        {m.net_margin_pct.toFixed(1)}% (${m.net_profit_usd.toFixed(2)})
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>
          </div>

          {/* 8-Market Sticky Responsive Landed-Cost Ledger Table */}
          <div
            tabIndex={0}
            role="region"
            aria-labelledby="ledger-table-caption"
            className="table-wrapper"
          >
            <table className="ledger-table">
              <caption id="ledger-table-caption">
                8-Corridor Fully Landed Unit Economics Ledger: click any row to inspect corridor
              </caption>
              <thead>
                <tr>
                  <th scope="col">Corridor</th>
                  <th scope="col">FOB</th>
                  <th scope="col">Freight</th>
                  <th scope="col">CIF</th>
                  <th scope="col">Duty %</th>
                  <th scope="col">Duty $</th>
                  <th scope="col">VAT/Tax</th>
                  <th scope="col">Landed</th>
                  <th scope="col">Fulfill+Fee</th>
                  <th scope="col">Net Profit</th>
                  <th scope="col">Margin</th>
                  <th scope="col">BE ROAS</th>
                  <th scope="col">Grade</th>
                </tr>
              </thead>
              <tbody>
                {simReport.markets.map((m) => {
                  const badgeClass =
                    m.margin_grade === 'HEALTHY'
                      ? 'badge-pass'
                      : m.margin_grade === 'WATCH'
                        ? 'badge-warn'
                        : 'badge-block';
                  return (
                    <tr
                      key={m.market_code}
                      className={m.market_code === selectedMarket ? 'selected-row' : ''}
                      onClick={() => onSelectMarket(m.market_code)}
                      style={{ cursor: 'pointer' }}
                      data-testid={`market-row-${m.market_code}`}
                    >
                      <th scope="row">
                        <span className="mono" style={{ color: 'var(--emerald-text)', marginRight: 6 }}>
                          {m.market_code}
                        </span>
                        <span style={{ fontWeight: 400, color: 'var(--ink-secondary)' }}>
                          {m.market_name}
                        </span>
                      </th>
                      <td data-label="FOB" className="mono">${m.fob_usd.toFixed(2)}</td>
                      <td data-label="Freight" className="mono">${m.freight_usd.toFixed(2)}</td>
                      <td data-label="CIF" className="mono">${m.cif_usd.toFixed(2)}</td>
                      <td data-label="Duty %" className="mono">{m.effective_duty_rate_pct.toFixed(1)}%</td>
                      <td data-label="Duty $" className="mono">${m.duty_usd.toFixed(2)}</td>
                      <td data-label="VAT/Tax" className="mono">${m.vat_gst_usd.toFixed(2)}</td>
                      <td data-label="Landed" className="mono" style={{ fontWeight: 700 }}>
                        ${m.landed_cost_usd.toFixed(2)}
                      </td>
                      <td data-label="Fulfill+Fee" className="mono">
                        ${(m.fulfillment_usd + m.platform_fee_usd).toFixed(2)}
                      </td>
                      <td
                        data-label="Net Profit"
                        className="mono"
                        style={{
                          fontWeight: 700,
                          color: m.net_profit_usd >= 0 ? 'var(--emerald-text)' : 'var(--alert-text)',
                        }}
                      >
                        ${m.net_profit_usd.toFixed(2)}
                      </td>
                      <td data-label="Margin" className="mono" style={{ fontWeight: 700 }}>
                        {m.net_margin_pct.toFixed(1)}%
                      </td>
                      <td data-label="BE ROAS" className="mono">
                        {m.break_even_roas !== null ? `${m.break_even_roas.toFixed(2)}x` : 'N/A'}
                      </td>
                      <td data-label="Grade">
                        <span className={`badge ${badgeClass}`}>{m.margin_grade}</span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}
