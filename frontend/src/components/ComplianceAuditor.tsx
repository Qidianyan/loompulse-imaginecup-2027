import { useState } from 'react';
import { fetchDossierText, runBatchCsvAudit, runFullSkuAudit } from '../api';
import type { BatchAuditResponse, FullAuditResult, SavedSkuRecord } from '../types';

interface ComplianceAuditorProps {
  activeSku: SavedSkuRecord;
  selectedMarket: string;
  onSelectMarket: (marketCode: string) => void;
  onNewAuditCompleted: (audit: FullAuditResult) => Promise<void>;
}

const ALL_CERTS = [
  'FCC',
  'CE',
  'UKCA',
  'UL',
  'UN38.3',
  'CPC',
  'EN71',
  'FDA',
  'LFGB',
  'CPNP',
  'PSE',
  'TELEC',
  'SABER',
  'GMARK',
  'ECAS',
  'RCM',
  'NOM-024',
  'NOM-001',
  'LUCID',
];

const ALL_LANGUAGES = ['English', 'German', 'Japanese', 'Arabic', 'Spanish'];

const SAMPLE_BATCH_CSV = `sku_code,product_name,description,fob_usd,retail_price_usd,weight_kg,origin_country,certifications_held,label_languages_ready,has_local_responsible_person
EL-BT-801,SonicWave Waterproof Portable Bluetooth Speaker,20W IPX7 wireless speaker with 3600mAh Li-ion battery,14.80,69.00,0.68,CN,FCC|CE|UN38.3,English|German,true
EL-KIT-802,ChefForge Digital Countertop Air Fryer 5L,1500W 220V stainless basket smart air fryer with non-stick tray,26.50,119.00,4.20,VN,UL|CE|LFGB,English|German|Japanese,true
EL-TOY-803,RoboBuild Kids Coding STEM Magnetic Kit,Children educational magnetic construction robot toy ages 6+,11.40,54.00,1.15,CN,CPC|EN71,English,false`;

export function ComplianceAuditor({
  activeSku,
  selectedMarket,
  onSelectMarket,
  onNewAuditCompleted,
}: ComplianceAuditorProps) {
  const [skuCode, setSkuCode] = useState<string>('LP-IOT-770');
  const [productName, setProductName] = useState<string>(
    'AeroBrew Smart Wi-Fi Pour-Over Coffee Kettle 1200W'
  );
  const [description, setDescription] = useState<string>(
    'Precision gooseneck electric kettle with Bluetooth temperature control, 304 stainless steel food-contact vessel, 110-240V AC base'
  );
  const [materials, setMaterials] = useState<string>(
    '304 food-grade stainless steel, BPA-free silicone seal, BLE 5.3 module'
  );
  const [fobUsd, setFobUsd] = useState<string>('21.50');
  const [retailUsd, setRetailUsd] = useState<string>('98.00');
  const [weightKg, setWeightKg] = useState<string>('1.35');
  const [originCountry, setOriginCountry] = useState<string>('CN');
  const [certsHeld, setCertsHeld] = useState<string[]>(['FCC', 'CE', 'FDA']);
  const [langsReady, setLangsReady] = useState<string[]>(['English', 'German']);
  const [hasLocalRp, setHasLocalRp] = useState<boolean>(true);

  const [auditing, setAuditing] = useState<boolean>(false);
  const [auditError, setAuditError] = useState<string>('');
  const [dossierText, setDossierText] = useState<string>('');
  const [dossierFormat, setDossierFormat] = useState<'markdown' | 'json'>('markdown');
  const [dossierLoading, setDossierLoading] = useState<boolean>(false);

  const [csvText, setCsvText] = useState<string>(SAMPLE_BATCH_CSV);
  const [batchLoading, setBatchLoading] = useState<boolean>(false);
  const [batchResult, setBatchResult] = useState<BatchAuditResponse | null>(null);

  const audit = activeSku.audit_result;
  const activeMarketReport =
    audit.compliance.markets.find((m) => m.market_code === selectedMarket) ||
    audit.compliance.markets[0];

  function toggleItem(list: string[], value: string, setter: (next: string[]) => void) {
    if (list.includes(value)) {
      setter(list.filter((item) => item !== value));
    } else {
      setter([...list, value]);
    }
  }

  async function handleRunAudit(e: React.FormEvent) {
    e.preventDefault();
    setAuditing(true);
    setAuditError('');
    try {
      const result = await runFullSkuAudit({
        sku_code: skuCode.trim() || 'LP-NEW-001',
        product_name: productName.trim(),
        description: description.trim(),
        materials: materials.trim(),
        fob_usd: Number(fobUsd) || 18,
        retail_price_usd: Number(retailUsd) || 79,
        weight_kg: Number(weightKg) || 0.8,
        volume_cbm: 0.008,
        shipping_mode: 'ocean',
        origin_country: originCountry,
        marketing_cac_usd: 10,
        annual_units: 9000,
        certifications_held: certsHeld,
        label_languages_ready: langsReady,
        has_local_responsible_person: hasLocalRp,
      });
      await onNewAuditCompleted(result);
    } catch (err) {
      setAuditError(err instanceof Error ? err.message : 'Audit execution failed');
    } finally {
      setAuditing(false);
    }
  }

  async function handleExportDossier(format: 'markdown' | 'json', triggerDownload: boolean) {
    setDossierLoading(true);
    setDossierFormat(format);
    try {
      const content = await fetchDossierText(activeSku.audit_id, format);
      setDossierText(content);
      if (triggerDownload) {
        const blob = new Blob([content], {
          type: format === 'json' ? 'application/json' : 'text/markdown',
        });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `LoomPulse_${activeSku.sku_code}_${activeSku.audit_id}.${format === 'json' ? 'json' : 'md'}`;
        a.click();
        URL.revokeObjectURL(url);
      }
    } catch (err) {
      setAuditError(err instanceof Error ? err.message : 'Dossier export failed');
    } finally {
      setDossierLoading(false);
    }
  }

  async function handleBatchCsvRun() {
    setBatchLoading(true);
    setAuditError('');
    try {
      const resp = await runBatchCsvAudit('merchant_q1_launch.csv', csvText);
      setBatchResult(resp);
    } catch (err) {
      setAuditError(err instanceof Error ? err.message : 'Batch CSV audit failed');
    } finally {
      setBatchLoading(false);
    }
  }

  return (
    <div className="stack-16">
      {auditError && <div className="error-banner">{auditError}</div>}

      {/* Active SKU 8-Market Compliance Inspector + Live LLM Memo + Dossier Exporter */}
      <section className="card">
        <div className="card-header">
          <div style={{ minWidth: 0 }}>
            <h1 className="section-title">
              {activeSku.sku_code}: {activeSku.product_name}
            </h1>
            <div className="meta-strip">
              <span>
                HS <strong className="mono">{audit.classification.hs_code}</strong>
              </span>
              <span>
                Readiness <strong className="mono">{audit.compliance.summary.average_readiness_score}%</strong>
              </span>
              <span>
                {audit.compliance.summary.total_pass} PASS, {audit.compliance.summary.total_warn} WARN,{' '}
                {audit.compliance.summary.total_block} BLOCK across 8 destinations
              </span>
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn-primary"
              onClick={() => handleExportDossier('markdown', true)}
              disabled={dossierLoading}
              data-testid="export-dossier-md-btn"
            >
              Export Dossier (.MD)
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => handleExportDossier('json', true)}
              disabled={dossierLoading}
              data-testid="export-dossier-json-btn"
            >
              Export JSON Pack
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => handleExportDossier('markdown', false)}
              disabled={dossierLoading}
              data-testid="preview-dossier-btn"
            >
              Preview Dossier
            </button>
          </div>
        </div>

        {/* Live LLM / GRI Reasoning Memo Panel */}
        {audit.ai_reasoning && (
          <div className="llm-panel" data-testid="llm-reasoning-panel">
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: 8,
                flexWrap: 'wrap',
                marginBottom: 6,
              }}
            >
              <strong style={{ fontSize: 13 }}>
                Customs Broker Reasoning ({audit.ai_reasoning.gri_rule || 'WCO GRI 1 & 3(b)'})
              </strong>
              <span className="badge badge-pass">
                {audit.ai_reasoning.model || audit.ai_reasoning.provider}
              </span>
            </div>
            <p style={{ margin: 0, fontSize: 13, color: 'var(--ink-secondary)' }}>
              {audit.ai_reasoning.rationale}
            </p>
            {audit.ai_reasoning.origin_advice && (
              <p style={{ margin: '6px 0 0', fontSize: 12.5, color: 'var(--emerald-text)', fontWeight: 600 }}>
                Origin Optimization: {audit.ai_reasoning.origin_advice}
              </p>
            )}
          </div>
        )}

        {/* Single-Row Accessible Market Tablist */}
        <div
          role="tablist"
          aria-label="Destination Market Compliance Audits"
          className="market-tablist"
        >
          {audit.compliance.markets.map((m) => {
            const selected = m.market_code === activeMarketReport.market_code;
            const dotClass =
              m.overall_status === 'PASS'
                ? 'status-dot-pass'
                : m.overall_status === 'WARN'
                  ? 'status-dot-warn'
                  : 'status-dot-block';
            return (
              <button
                key={m.market_code}
                type="button"
                role="tab"
                id={`tab-market-${m.market_code}`}
                aria-selected={selected}
                className="market-tab"
                onClick={() => onSelectMarket(m.market_code)}
                data-testid={`compliance-tab-${m.market_code}`}
              >
                <span className={dotClass} />
                <span className="mono">{m.market_code}</span>
                <span style={{ fontSize: 12, color: 'var(--ink-muted)' }}>{m.overall_status}</span>
              </button>
            );
          })}
        </div>

        {/* Active Market Compliance Panel */}
        <div role="tabpanel" aria-labelledby={`tab-market-${activeMarketReport.market_code}`}>
          <div className="tabpanel-inner">
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                flexWrap: 'wrap',
                gap: 12,
                background: 'var(--surface)',
                border: '1px solid var(--border)',
                padding: '12px 14px',
                borderRadius: 'var(--radius-md)',
                marginBottom: 14,
              }}
            >
              <div>
                <strong style={{ fontSize: 15 }}>
                  {activeMarketReport.market_name} ({activeMarketReport.market_code})
                </strong>
                <div style={{ fontSize: 12.5, color: 'var(--ink-secondary)' }}>
                  Primary Authorities: {activeMarketReport.primary_regulator}
                </div>
              </div>
              <div style={{ display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap' }}>
                <span className="mono" style={{ fontSize: 12.5 }}>
                  Readiness: <strong>{activeMarketReport.readiness_score}%</strong>
                </span>
                <span className="mono" style={{ fontSize: 12.5 }}>
                  Est. Lab/Filing: <strong>${activeMarketReport.estimated_remediation_cost_usd.toLocaleString()}</strong>
                </span>
                <span className="mono" style={{ fontSize: 12.5 }}>
                  Lead Time: <strong>{activeMarketReport.estimated_lead_time_days}d</strong>
                </span>
                <span
                  className={`badge ${
                    activeMarketReport.overall_status === 'PASS'
                      ? 'badge-pass'
                      : activeMarketReport.overall_status === 'WARN'
                        ? 'badge-warn'
                        : 'badge-block'
                  }`}
                >
                  {activeMarketReport.overall_status}
                </span>
              </div>
            </div>

            <div className="rule-list">
              {activeMarketReport.checks.map((chk) => (
                <article key={chk.rule_id} className="rule-item">
                  <div className="rule-card-head">
                    <div className="rule-title">
                      <span className="mono" style={{ color: 'var(--emerald-text)', marginRight: 8 }}>
                        {chk.rule_id}
                      </span>
                      {chk.title}
                    </div>
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                      {chk.estimated_lab_cost_usd > 0 && (
                        <span className="badge badge-neutral">
                          Est. ${chk.estimated_lab_cost_usd.toLocaleString()} ({chk.lead_time_days}d)
                        </span>
                      )}
                      <span
                        className={`badge ${
                          chk.status === 'PASS'
                            ? 'badge-pass'
                            : chk.status === 'WARN'
                              ? 'badge-warn'
                              : 'badge-block'
                        }`}
                      >
                        {chk.status}
                      </span>
                    </div>
                  </div>
                  <div className="rule-reg">Citation: {chk.regulation}</div>
                  <p className="rule-body">{chk.requirement}</p>
                  <div className="rule-fix">
                    <strong>Remediation Action:</strong> {chk.remediation}
                  </div>
                </article>
              ))}
            </div>
          </div>
        </div>

        {dossierText && (
          <div style={{ marginTop: 16 }}>
            <div className="card-header" style={{ marginBottom: 8 }}>
              <strong style={{ fontSize: 14 }}>
                Generated {dossierFormat.toUpperCase()} Customs Compliance Dossier ({activeSku.audit_id})
              </strong>
              <button type="button" className="btn-secondary" onClick={() => setDossierText('')}>
                Close Preview
              </button>
            </div>
            <pre className="dossier-pre" data-testid="dossier-preview-pre">
              {dossierText}
            </pre>
          </div>
        )}
      </section>

      {/* Bottom Split: Live New SKU Audit Runner + Batch CSV Importer */}
      <div className="split-2">
        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="subsection-title">Run Live New SKU Audit</h2>
              <p className="section-subtitle">
                Classify specs via LLM + WCO GRI engine, compute 8-corridor landed costs, and persist to ledger.
              </p>
            </div>
          </div>

          <form onSubmit={handleRunAudit} className="stack-16">
            <div className="form-grid">
              <div className="field">
                <label htmlFor="audit-sku-code">SKU Code</label>
                <input
                  id="audit-sku-code"
                  className="input-box mono"
                  value={skuCode}
                  onChange={(e) => setSkuCode(e.target.value)}
                  required
                />
              </div>
              <div className="field span-2">
                <label htmlFor="audit-prod-name">Product Name</label>
                <input
                  id="audit-prod-name"
                  className="input-box"
                  value={productName}
                  onChange={(e) => setProductName(e.target.value)}
                  required
                />
              </div>
              <div className="field span-3">
                <label htmlFor="audit-desc">Technical Spec / BOM Summary</label>
                <textarea
                  id="audit-desc"
                  className="input-box"
                  rows={2}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                />
              </div>
              <div className="field span-3">
                <label htmlFor="audit-mat">Primary Materials &amp; Components</label>
                <input
                  id="audit-mat"
                  className="input-box"
                  value={materials}
                  onChange={(e) => setMaterials(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="audit-fob">FOB Cost (USD)</label>
                <input
                  id="audit-fob"
                  type="number"
                  step="0.1"
                  className="input-box mono"
                  value={fobUsd}
                  onChange={(e) => setFobUsd(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="audit-retail">Retail Price (USD)</label>
                <input
                  id="audit-retail"
                  type="number"
                  step="0.5"
                  className="input-box mono"
                  value={retailUsd}
                  onChange={(e) => setRetailUsd(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="audit-weight">Weight (kg) &amp; Origin</label>
                <div style={{ display: 'flex', gap: 6 }}>
                  <input
                    id="audit-weight"
                    type="number"
                    step="0.05"
                    className="input-box mono"
                    style={{ width: '55%' }}
                    value={weightKg}
                    onChange={(e) => setWeightKg(e.target.value)}
                  />
                  <select
                    aria-label="Country of origin"
                    className="input-box mono"
                    style={{ width: '45%' }}
                    value={originCountry}
                    onChange={(e) => setOriginCountry(e.target.value)}
                  >
                    <option value="CN">CN</option>
                    <option value="VN">VN</option>
                    <option value="MX">MX</option>
                    <option value="IN">IN</option>
                  </select>
                </div>
              </div>
            </div>

            <div className="field">
              <label>Certifications Already Held</label>
              <div className="chip-wrap">
                {ALL_CERTS.map((cert) => (
                  <button
                    key={cert}
                    type="button"
                    className="chip-toggle"
                    aria-pressed={certsHeld.includes(cert)}
                    onClick={() => toggleItem(certsHeld, cert, setCertsHeld)}
                  >
                    {cert}
                  </button>
                ))}
              </div>
            </div>

            <div className="field">
              <label>Packaging Languages Prepared</label>
              <div className="chip-wrap">
                {ALL_LANGUAGES.map((lang) => (
                  <button
                    key={lang}
                    type="button"
                    className="chip-toggle"
                    aria-pressed={langsReady.includes(lang)}
                    onClick={() => toggleItem(langsReady, lang, setLangsReady)}
                  >
                    {lang}
                  </button>
                ))}
              </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13, fontWeight: 600 }}>
                <input
                  type="checkbox"
                  checked={hasLocalRp}
                  onChange={(e) => setHasLocalRp(e.target.checked)}
                />
                <span>EU GPSR Authorized Responsible Person Appointed</span>
              </label>

              <button
                type="submit"
                className="btn-primary"
                disabled={auditing}
                data-testid="run-live-audit-btn"
              >
                {auditing ? 'Auditing 8 Markets…' : 'Run Autonomous 8-Market Audit'}
              </button>
            </div>
          </form>
        </section>

        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="subsection-title">Batch SKU CSV Catalog Audit</h2>
              <p className="section-subtitle">
                Bulk-audit merchant ERP/Shopify CSV exports across 8 trade corridors via Azure Service Bus.
              </p>
            </div>
            <button
              type="button"
              className="btn-primary"
              onClick={handleBatchCsvRun}
              disabled={batchLoading}
              data-testid="run-batch-csv-btn"
            >
              {batchLoading ? 'Auditing Batch…' : 'Audit CSV Catalog'}
            </button>
          </div>

          <div className="field" style={{ marginBottom: 14 }}>
            <label htmlFor="csv-input-box">Merchant Catalog CSV (pipe-delimited certs &amp; languages)</label>
            <textarea
              id="csv-input-box"
              className="input-box mono"
              rows={6}
              style={{ fontSize: 12 }}
              value={csvText}
              onChange={(e) => setCsvText(e.target.value)}
            />
          </div>

          {batchResult && (
            <div data-testid="batch-audit-results">
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: 8,
                  background: 'var(--surface)',
                  border: '1px solid var(--border)',
                  padding: '9px 12px',
                  borderRadius: 'var(--radius-sm)',
                  marginBottom: 10,
                  fontSize: 12.5,
                }}
              >
                <strong className="mono">
                  Job {batchResult.job_id} · {batchResult.total_skus} SKUs Audited
                </strong>
                <span className="badge badge-neutral">
                  Queue: {batchResult.queue_receipt.provider}
                </span>
              </div>
              <div tabIndex={0} role="region" aria-label="Batch CSV audit results" className="table-wrapper">
                <table className="ledger-table">
                  <thead>
                    <tr>
                      <th scope="col">SKU</th>
                      <th scope="col">HS-10</th>
                      <th scope="col">Best Lane</th>
                      <th scope="col">Readiness</th>
                      <th scope="col">Blocks</th>
                    </tr>
                  </thead>
                  <tbody>
                    {batchResult.rows.map((row) => (
                      <tr key={row.audit_id}>
                        <th scope="row">
                          <span className="mono" style={{ color: 'var(--emerald-text)' }}>{row.sku_code}</span>
                          <div style={{ fontSize: 12, fontWeight: 400, color: 'var(--ink-secondary)' }}>
                            {row.product_name.slice(0, 30)}
                          </div>
                        </th>
                        <td data-label="HS-10" className="mono">{row.hs_code}</td>
                        <td data-label="Best Lane" className="mono" style={{ color: 'var(--emerald-text)', fontWeight: 700 }}>
                          {row.best_market} {row.best_margin_pct.toFixed(1)}%
                        </td>
                        <td data-label="Readiness" className="mono">{row.avg_readiness_score}%</td>
                        <td data-label="Blocks">
                          <span className={`badge ${row.total_blocks > 0 ? 'badge-block' : 'badge-pass'}`}>
                            {row.total_blocks}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
