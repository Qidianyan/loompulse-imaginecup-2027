import { useCallback, useEffect, useRef, useState } from 'react';
import {
  detectInvoiceFormat,
  exportComplianceDossierPdf,
  fetchAgentSampleInvoices,
  formatCurrency,
  formatWholeDollars,
  runAgentBomPipeline,
  summarizePipelineSavings,
} from '../api';
import type {
  AgentPipelineLineResult,
  MultiAgentPipelineResponse,
  SampleInvoicePreset,
} from '../types';

interface AgentPipelineStudioProps {
  onPipelineCompleted?: (result: MultiAgentPipelineResponse) => void;
}

const TARGET_MARKETS = ['US', 'EU-DE', 'UK', 'JP', 'SA', 'AE', 'AU', 'MX'] as const;

const AGENT_SHELLS = [
  {
    step: 1,
    agent_id: 'agent-1-doc-parser',
    name: 'Structured BOM & Invoice Parser',
    azure_service: 'Local Deterministic Mode (Azure-Ready · Target: Container Apps + Blob Storage)',
  },
  {
    step: 2,
    agent_id: 'agent-2-hs-classifier',
    name: 'WCO GRI 1 to 6 HS Classifier',
    azure_service: 'Local Deterministic Mode (Azure-Ready · Target: Azure AI Foundry + AI Search)',
  },
  {
    step: 3,
    agent_id: 'agent-3-fta-optimizer',
    name: '8-Country FTA & Tariff Optimizer',
    azure_service: 'Local Deterministic Mode (Azure-Ready · Target: Azure Container Apps)',
  },
  {
    step: 4,
    agent_id: 'agent-4-audit-verifier',
    name: 'Customs Audit & Compliance Verifier',
    azure_service: 'Local Deterministic Mode (Azure-Ready · Target: Azure Key Vault + Cosmos DB)',
  },
] as const;

export function AgentPipelineStudio({ onPipelineCompleted }: AgentPipelineStudioProps = {}) {
  const [samples, setSamples] = useState<SampleInvoicePreset[]>([]);
  const [activeSampleId, setActiveSampleId] = useState<string>('smart_hardware_12sku');
  const [filename, setFilename] = useState<string>('shenzhen_smart_hardware_12sku_packing.json');
  const [rawContent, setRawContent] = useState<string>('');
  const [targetMarket, setTargetMarket] = useState<string>('US');
  const [useLlm, setUseLlm] = useState<boolean>(false);
  const [showRawEditor, setShowRawEditor] = useState<boolean>(false);
  const [isDragging, setIsDragging] = useState<boolean>(false);

  const [running, setRunning] = useState<boolean>(false);
  const [activeRelayStep, setActiveRelayStep] = useState<number>(4);
  const [selectedAgentStep, setSelectedAgentStep] = useState<number>(3);
  const [selectedLineNo, setSelectedLineNo] = useState<number | null>(null);
  const [pipelineError, setPipelineError] = useState<string>('');
  const [result, setResult] = useState<MultiAgentPipelineResponse | null>(null);
  const [copiedHash, setCopiedHash] = useState<boolean>(false);
  const [exportingPdf, setExportingPdf] = useState<boolean>(false);
  const [pdfNotice, setPdfNotice] = useState<string>('');

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const relayTimersRef = useRef<number[]>([]);
  const requestSeqRef = useRef<number>(0);
  const abortCtrlRef = useRef<AbortController | null>(null);
  const onPipelineCompletedRef = useRef(onPipelineCompleted);
  onPipelineCompletedRef.current = onPipelineCompleted;

  const clearRelayTimers = useCallback(() => {
    for (const id of relayTimersRef.current) {
      window.clearTimeout(id);
    }
    relayTimersRef.current = [];
  }, []);

  const executePipeline = useCallback(
    async (opts: {
      content?: string;
      sample_id?: string;
      fileName: string;
      market: string;
      format?: 'auto' | 'csv' | 'json' | 'text';
      enableLlm?: boolean;
    }) => {
      abortCtrlRef.current?.abort();
      const ctrl = new AbortController();
      abortCtrlRef.current = ctrl;
      const reqId = ++requestSeqRef.current;

      clearRelayTimers();
      setRunning(true);
      setPipelineError('');
      setPdfNotice('');
      setActiveRelayStep(1);

      relayTimersRef.current.push(
        window.setTimeout(() => setActiveRelayStep((s) => Math.max(s, 2)), 90),
        window.setTimeout(() => setActiveRelayStep((s) => Math.max(s, 3)), 180),
        window.setTimeout(() => setActiveRelayStep((s) => Math.max(s, 4)), 270)
      );

      try {
        const resp = await runAgentBomPipeline(
          {
            content: opts.content,
            sample_id: opts.sample_id,
            filename: opts.fileName,
            format: opts.format || 'auto',
            target_market: opts.market,
            use_llm: opts.enableLlm ?? false,
          },
          ctrl.signal
        );
        if (reqId !== requestSeqRef.current) return;
        setResult(resp);
        onPipelineCompletedRef.current?.(resp);
        setActiveRelayStep(4);
        setSelectedLineNo(resp.lines[0]?.line_no ?? null);
      } catch (err) {
        if (reqId !== requestSeqRef.current) return;
        if (err instanceof DOMException && err.name === 'AbortError') return;
        setResult(null);
        setPipelineError(err instanceof Error ? err.message : '4-Agent pipeline execution failed');
        setActiveRelayStep(0);
      } finally {
        if (reqId === requestSeqRef.current) {
          clearRelayTimers();
          setRunning(false);
        }
      }
    },
    [clearRelayTimers]
  );

  useEffect(() => {
    let active = true;
    async function initStudio() {
      try {
        const data = await fetchAgentSampleInvoices();
        if (!active) return;
        setSamples(data.samples);
        const initial =
          data.samples.find((s) => s.sample_id === 'smart_hardware_12sku') || data.samples[0];
        if (initial) {
          setActiveSampleId(initial.sample_id);
          setFilename(initial.filename);
          setRawContent(initial.content);
          setTargetMarket(initial.target_market);
          await executePipeline({
            content: initial.content,
            fileName: initial.filename,
            market: initial.target_market,
            format: initial.format,
          });
        }
      } catch (err) {
        if (active) {
          setPipelineError(
            err instanceof Error ? err.message : 'Unable to load commercial invoice samples'
          );
        }
      }
    }
    void initStudio();
    return () => {
      active = false;
      abortCtrlRef.current?.abort();
      clearRelayTimers();
    };
  }, [clearRelayTimers, executePipeline]);

  async function handleSelectSample(preset: SampleInvoicePreset) {
    setActiveSampleId(preset.sample_id);
    setFilename(preset.filename);
    setRawContent(preset.content);
    setTargetMarket(preset.target_market);
    await executePipeline({
      content: preset.content,
      fileName: preset.filename,
      market: preset.target_market,
      format: preset.format,
      enableLlm: useLlm,
    });
  }

  async function handleFileLoad(file: File) {
    setPipelineError('');
    if (file.size === 0) {
      setResult(null);
      setPipelineError('EMPTY_INPUT: Selected file is empty (0 bytes).');
      return;
    }
    if (file.size > 512 * 1024) {
      setResult(null);
      setPipelineError(
        `PAYLOAD_TOO_LARGE: File exceeds 512 KB synchronous limit (${Math.ceil(file.size / 1024)} KB).`
      );
      return;
    }
    try {
      const text = await file.text();
      setActiveSampleId('custom_upload');
      setFilename(file.name);
      setRawContent(text);
      const guessedFmt = detectInvoiceFormat(file.name, text);
      await executePipeline({
        content: text,
        fileName: file.name,
        market: targetMarket,
        format: guessedFmt,
        enableLlm: useLlm,
      });
    } catch (err) {
      setResult(null);
      setPipelineError(err instanceof Error ? err.message : 'Failed to read dropped file');
    }
  }

  async function handleTargetMarketChange(nextMarket: string) {
    setTargetMarket(nextMarket);
    if (rawContent.trim()) {
      const guessedFmt = detectInvoiceFormat(filename, rawContent);
      await executePipeline({
        content: rawContent,
        fileName: filename || 'commercial_invoice.csv',
        market: nextMarket,
        format: guessedFmt,
        enableLlm: useLlm,
      });
    }
  }

  function handleDrop(e: React.DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setIsDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      void handleFileLoad(file);
    }
  }

  function handleFileInputChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (file) {
      void handleFileLoad(file);
    }
    e.target.value = '';
  }

  async function handleRunCurrentDocument() {
    const guessedFmt = detectInvoiceFormat(filename, rawContent);
    await executePipeline({
      content: rawContent,
      fileName: filename || 'commercial_invoice.csv',
      market: targetMarket,
      format: guessedFmt,
      enableLlm: useLlm,
    });
  }

  async function handleCopyFingerprint() {
    if (!result?.audit_fingerprint_sha256) return;
    try {
      await navigator.clipboard.writeText(result.audit_fingerprint_sha256);
      setCopiedHash(true);
      window.setTimeout(() => setCopiedHash(false), 1800);
    } catch {
      setCopiedHash(false);
    }
  }

  function handleDownloadAuditJson() {
    if (!result) return;
    const blob = new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `LoomPulse_4Agent_Audit_${result.audit_fingerprint_sha256.slice(0, 12)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function handleExportCompliancePdf() {
    if (!result) return;
    setExportingPdf(true);
    setPdfNotice('');
    setPipelineError('');
    try {
      const { blob, filename: pdfName, sha256 } = await exportComplianceDossierPdf({
        report_type: 'agent_pipeline',
        pipeline_result: result,
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = pdfName;
      a.click();
      URL.revokeObjectURL(url);
      setPdfNotice(`Exported ${pdfName} (${(blob.size / 1024).toFixed(1)} KB, SHA-256 ${sha256.slice(0, 12)})`);
    } catch (err) {
      setPipelineError(err instanceof Error ? err.message : 'Compliance PDF export failed');
    } finally {
      setExportingPdf(false);
    }
  }

  const savingsMeta = result ? summarizePipelineSavings(result) : null;
  const inspectedAgent =
    result?.agents.find((a) => a.step === selectedAgentStep) || result?.agents[0] || null;
  const selectedLine: AgentPipelineLineResult | null =
    result?.lines.find((ln) => ln.line_no === selectedLineNo) || result?.lines[0] || null;
  const activePreset = samples.find((s) => s.sample_id === activeSampleId) || null;

  return (
    <div className="stack-16" data-testid="agent-pipeline-studio">
      {/* Top Intake & 3 Curated Commercial Manifests Band */}
      <section className="card gallery-card">
        <div className="card-header">
          <div style={{ minWidth: 0 }}>
            <h1 className="section-title">Autonomous 4-Agent Customs &amp; BOM Pipeline</h1>
            <p className="section-subtitle">
              Drop any multi-SKU commercial invoice or BOM (CSV, JSON, or raw invoice text) to run
              4 specialized Azure AI Agents with WCO GRI 1 to 6 citations, 8-country FTA tariff
              optimization, and SHA-256 audit sealing.
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <label
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                fontSize: 12.5,
                fontWeight: 600,
                padding: '6px 10px',
                border: '1px solid var(--border)',
                borderRadius: 'var(--radius-sm)',
                background: 'var(--surface)',
                cursor: 'pointer',
              }}
            >
              <input
                type="checkbox"
                checked={useLlm}
                onChange={(e) => setUseLlm(e.target.checked)}
                data-testid="toggle-use-llm"
              />
              <span>Live LLM Reasoning</span>
            </label>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setShowRawEditor((v) => !v)}
              data-testid="toggle-raw-editor-btn"
            >
              {showRawEditor ? 'Hide Raw Document' : 'Inspect / Edit Raw Document'}
            </button>
            <button
              type="button"
              className="btn-primary"
              onClick={() => void handleRunCurrentDocument()}
              disabled={running}
              data-testid="run-4agent-btn"
            >
              {running ? 'Running 4 Agents…' : 'Run 4-Agent Pipeline'}
            </button>
          </div>
        </div>

        {/* Single-layer Swiss Sample Manifest Toolbar (zero nested cards, 40px crisp pills) */}
        <div className="preset-bar" role="group" aria-label="Curated commercial invoice samples">
          <span className="preset-bar-label">Sample Manifests</span>
          <div className="preset-btn-group">
            {samples.map((preset) => {
              const isSelected = activeSampleId === preset.sample_id;
              return (
                <button
                  key={preset.sample_id}
                  type="button"
                  className={`preset-pill-btn ${isSelected ? 'active' : ''}`}
                  aria-pressed={isSelected}
                  onClick={() => void handleSelectSample(preset)}
                  disabled={running}
                  data-testid={`sample-preset-${preset.sample_id}`}
                >
                  <span>{preset.title}</span>
                  <span className="preset-pill-tag mono">{preset.highlight_badge}</span>
                </button>
              );
            })}
          </div>
          {activePreset && <p className="preset-bar-desc">{activePreset.subtitle}</p>}
        </div>

        {/* Architectural File Drag-and-Drop Zone + Default Corridor Selector */}
        <div className="intake-row">
          <div
            className={`dropzone-panel ${isDragging ? 'dragging' : ''}`}
            onDragOver={(e) => {
              e.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={handleDrop}
            data-testid="bom-dropzone"
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".csv,.json,.txt,.inv,text/csv,application/json,text/plain"
              className="sr-only-input"
              onChange={handleFileInputChange}
              aria-label="Upload commercial invoice or BOM file"
              data-testid="bom-file-input"
            />
            <div className="dropzone-left">
              <span className="dropzone-icon" aria-hidden="true">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
                  <path d="M12 16V4m0 0l-4 4m4-4l4 4" strokeLinecap="round" strokeLinejoin="round" />
                  <path d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </span>
              <div style={{ minWidth: 0 }}>
                <div className="dropzone-headline">
                  Drag &amp; drop commercial invoice or BOM file here
                </div>
                <div className="dropzone-meta">
                  Active file: <strong className="mono">{filename}</strong> · CSV, JSON, or plain
                  invoice text (max 512 KB, up to 100 SKU lines)
                </div>
              </div>
            </div>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => fileInputRef.current?.click()}
              disabled={running}
              data-testid="browse-bom-btn"
            >
              Upload File
            </button>
          </div>

          <div className="corridor-select-box">
            <label htmlFor="pipeline-target-market" className="corridor-select-label">
              Default Destination Corridor
            </label>
            <select
              id="pipeline-target-market"
              className="input-box mono"
              value={targetMarket}
              onChange={(e) => void handleTargetMarketChange(e.target.value)}
              data-testid="pipeline-market-select"
            >
              {TARGET_MARKETS.map((mkt) => (
                <option key={mkt} value={mkt}>
                  {mkt}
                </option>
              ))}
            </select>
          </div>
        </div>

        {showRawEditor && (
          <div className="raw-editor-drawer" data-testid="raw-doc-drawer">
            <div className="raw-editor-head">
              <label htmlFor="raw-invoice-textarea" style={{ fontWeight: 600, fontSize: 13 }}>
                Raw Commercial Invoice / BOM Payload ({filename})
              </label>
              <span className="mono" style={{ fontSize: 12, color: 'var(--ink-muted)' }}>
                {rawContent.length.toLocaleString()} chars · auto-format:{' '}
                {detectInvoiceFormat(filename, rawContent).toUpperCase()}
              </span>
            </div>
            <textarea
              id="raw-invoice-textarea"
              className="input-box mono"
              rows={7}
              style={{ fontSize: 12 }}
              value={rawContent}
              onChange={(e) => {
                setActiveSampleId('custom_edit');
                setRawContent(e.target.value);
              }}
              placeholder="Paste CSV, JSON, or commercial invoice lines here..."
              data-testid="raw-invoice-textarea"
            />
          </div>
        )}

        {pipelineError && (
          <div
            className="error-banner"
            role="alert"
            style={{ marginTop: 16, marginBottom: 0 }}
            data-testid="pipeline-error-banner"
          >
            {pipelineError}
          </div>
        )}
      </section>

      {/* 4-Agent Sequential Azure Orchestration Trace */}
      <section className="card" aria-label="4-Agent Azure Reasoning Pipeline">
        <div className="card-header" style={{ marginBottom: 16 }}>
          <div>
            <h2 className="subsection-title">4-Agent Autonomous Azure Orchestration Trace</h2>
            <p className="section-subtitle">
              Inspect each agent stage for structured statutory citations, execution latency, and
              runtime telemetry.
            </p>
          </div>
          {result && (
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <span className="badge badge-neutral mono" data-testid="pipeline-runtime-mode">
                {result.runtime_mode || 'Local Deterministic Mode (Azure-Ready)'}
              </span>
              <span className="badge badge-pass mono" data-testid="pipeline-total-latency">
                Total {result.total_duration_ms.toFixed(1)} ms
              </span>
              <button
                type="button"
                className="btn-secondary"
                onClick={handleDownloadAuditJson}
                data-testid="export-audit-json-btn"
              >
                Export Audit JSON
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={() => void handleExportCompliancePdf()}
                disabled={exportingPdf}
                data-testid="export-agent-pdf-btn"
              >
                {exportingPdf ? 'Compiling PDF…' : 'Export Compliance Dossier (.PDF)'}
              </button>
            </div>
          )}
        </div>

        {pdfNotice && (
          <div className="pdf-notice-bar" role="status" style={{ marginBottom: 12 }} data-testid="agent-pdf-notice">
            <span className="badge badge-sage">PDF Verified</span>
            <span className="mono">{pdfNotice}</span>
          </div>
        )}

        <div className="agent-relay-grid" data-testid="agent-relay-grid">
          {AGENT_SHELLS.map((shell) => {
            const liveStage = result?.agents.find((a) => a.step === shell.step);
            const isCompleted = !running && Boolean(liveStage);
            const isActiveNow = running && activeRelayStep === shell.step;
            const isPassedDuringRun = running && activeRelayStep > shell.step;
            const isSelected = selectedAgentStep === shell.step;

            const statusLabel = isActiveNow
              ? 'RUNNING'
              : isCompleted || isPassedDuringRun
                ? 'COMPLETED'
                : 'QUEUED';

            const citeCount = liveStage ? liveStage.citations.length : 0;

            return (
              <article
                key={shell.agent_id}
                className={`agent-node ${isSelected ? 'selected' : ''} ${isActiveNow ? 'running' : ''}`}
                data-testid={`agent-node-${shell.step}`}
              >
                <div className="agent-node-top">
                  <button
                    type="button"
                    className={`agent-step-btn mono ${isSelected ? 'active' : ''}`}
                    onClick={() => setSelectedAgentStep(shell.step)}
                    aria-pressed={isSelected}
                  >
                    Agent 0{shell.step}
                  </button>
                  <span
                    className={`badge ${
                      statusLabel === 'COMPLETED'
                        ? 'badge-sage'
                        : statusLabel === 'RUNNING'
                          ? 'badge-warn'
                          : 'badge-neutral'
                    }`}
                  >
                    {statusLabel}
                  </span>
                </div>
                <div className="agent-node-name">{liveStage ? liveStage.name : shell.name}</div>
                <div className="agent-node-service">{liveStage ? liveStage.azure_service : shell.azure_service}</div>
                <div className="agent-node-summary">
                  {liveStage
                    ? liveStage.summary
                    : 'Waiting for document handoff from upstream agent…'}
                </div>
                <div className="agent-node-foot mono">
                  <span>{liveStage ? `${liveStage.duration_ms.toFixed(2)} ms` : 'Standby'}</span>
                  <span>
                    {liveStage ? `${citeCount} ${citeCount === 1 ? 'citation' : 'citations'}` : 'Queued'}
                  </span>
                </div>
              </article>
            );
          })}
        </div>

        {/* Selected Agent Evidence & Citation Strip */}
        {inspectedAgent && (
          <div className="agent-evidence-strip" data-testid="agent-evidence-strip">
            <div className="agent-evidence-head">
              <div>
                <span className="mono" style={{ fontWeight: 700, color: 'var(--sage-text)', marginRight: 8 }}>
                  AGENT 0{inspectedAgent.step}
                </span>
                <strong>{inspectedAgent.name}</strong>
                <span style={{ color: 'var(--ink-muted)', marginLeft: 8, fontSize: 12.5 }}>
                  ({inspectedAgent.azure_service})
                </span>
              </div>
              <span className="mono" style={{ fontSize: 12, color: 'var(--ink-secondary)' }}>
                Elapsed: <strong>{inspectedAgent.duration_ms.toFixed(2)} ms</strong>
              </span>
            </div>
            <div className="citation-list">
              {inspectedAgent.citations.map((cite) => (
                <span key={cite} className="citation-pill mono">
                  {cite}
                </span>
              ))}
            </div>
          </div>
        )}

        {result?.llm_lead_memo && (
          <div className="llm-panel" style={{ marginTop: 12 }} data-testid="pipeline-llm-memo">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 6 }}>
              <strong style={{ fontSize: 13 }}>
                Lead SKU AI Reasoning ({result.llm_lead_memo.gri_rule || 'WCO GRI 1 & 3(b)'})
              </strong>
              <span className="badge badge-neutral mono">
                {result.llm_lead_memo.provider} · {result.llm_lead_memo.model || 'deterministic'}
              </span>
            </div>
            <p style={{ margin: 0, fontSize: 12.5, color: 'var(--ink-secondary)' }}>
              {result.llm_lead_memo.rationale}
            </p>
          </div>
        )}
      </section>

      {/* Financial Impact KPIs, 8-Corridor Comparison & Line-by-Line SKU Ledger */}
      {result && savingsMeta && (
        <>
          <section className="kpi-grid" aria-label="4-Agent Tariff Savings KPIs" data-testid="pipeline-kpi-strip">
            <div className="kpi-card sage">
              <div className="kpi-label">Total FTA Tariff Savings</div>
              <div
                className="kpi-value mono"
                style={{ color: 'var(--sage-text)' }}
                data-testid="kpi-total-savings"
              >
                {formatWholeDollars(result.summary.totalSavingsUsd)}
              </div>
              <div className="kpi-detail">
                -{result.summary.savings_pct.toFixed(1)}% duty reduction across{' '}
                {result.summary.total_skus} SKUs
              </div>
            </div>

            <div className="kpi-card ink">
              <div className="kpi-label">Baseline vs. Optimized Duty</div>
              <div className="kpi-value mono" data-testid="kpi-duty-compare">
                {formatWholeDollars(result.summary.total_original_duty_usd)} →{' '}
                {formatWholeDollars(result.summary.total_optimized_duty_usd)}
              </div>
              <div className="kpi-detail">
                Declared FOB {formatWholeDollars(result.summary.total_declared_value_usd)} ·{' '}
                {result.summary.total_units.toLocaleString()} units
              </div>
            </div>

            <div className="kpi-card terracotta">
              <div className="kpi-label">Customs &amp; AD/CVD Risk Flags</div>
              <div
                className="kpi-value mono"
                style={{
                  color:
                    result.summary.critical_risk_count > 0
                      ? 'var(--terracotta-text)'
                      : 'var(--sage-text)',
                }}
                data-testid="kpi-risk-count"
              >
                {result.summary.critical_risk_count} Critical · {result.summary.high_risk_count} High
              </div>
              <div className="kpi-detail">
                AD/CVD hits: {result.summary.ad_cvd_alerts} · Undervaluation:{' '}
                {result.summary.undervaluation_alerts}
              </div>
            </div>

            <div className="kpi-card ink">
              <div className="kpi-label">SHA-256 Immutable Audit Seal</div>
              <div className="sha-row">
                <span className="sha-digest mono" data-testid="audit-sha256">
                  {result.audit_fingerprint_sha256.slice(0, 18)}…
                </span>
                <button
                  type="button"
                  className="sha-copy-btn"
                  onClick={() => void handleCopyFingerprint()}
                >
                  {copiedHash ? 'Copied' : 'Copy'}
                </button>
              </div>
              <div className="kpi-detail">
                Avg HS confidence {result.summary.avg_confidence_pct.toFixed(1)}% ·{' '}
                {result.detected_format.toUpperCase()} verified
              </div>
            </div>
          </section>

          {/* 8-Country Manifest Duty Matrix */}
          <section className="card">
            <div className="card-header" style={{ marginBottom: 12 }}>
              <div>
                <h2 className="subsection-title">8-Country Manifest Duty Exposure</h2>
                <p className="section-subtitle">
                  Total estimated import duty across all {result.summary.total_skus} SKUs at declared
                  origin for each destination customs regime.
                </p>
              </div>
            </div>
            <div className="corridor-strip">
              {result.corridor_summary.map((c) => (
                <div key={c.market_code} className="corridor-cell">
                  <div className="corridor-cell-top">
                    <span className="mono" style={{ fontWeight: 700, color: 'var(--ink)' }}>
                      {c.market_code}
                    </span>
                    <span className="mono" style={{ fontSize: 12, color: 'var(--ink-muted)' }}>
                      {c.avg_duty_rate_pct.toFixed(1)}% avg
                    </span>
                  </div>
                  <div className="corridor-cell-val mono">{formatWholeDollars(c.total_duty_usd)}</div>
                  <div className="corridor-cell-name">{c.market_name}</div>
                </div>
              ))}
            </div>
          </section>

          {/* Line-by-Line SKU Classification, Tariff Optimization & Audit Ledger */}
          <section className="card">
            <div className="card-header">
              <div>
                <h2 className="subsection-title">
                  Line-by-Line SKU Classification, FTA Savings &amp; Audit Ledger
                </h2>
                <p className="section-subtitle">
                  Select any SKU row to inspect exact WCO GRI 1 to 6 rule citations, FTA origin
                  program, and customs compliance alerts below.
                </p>
              </div>
              <span className="badge badge-neutral mono">
                {result.lines.length} Lines · {savingsMeta.flaggedLineCount} Flagged
              </span>
            </div>

            <div
              tabIndex={0}
              role="region"
              aria-labelledby="agent-sku-ledger-caption"
              className="table-wrapper pipeline-table-wrapper"
              data-testid="pipeline-sku-table"
            >
              <table className="ledger-table">
                <caption id="agent-sku-ledger-caption">
                  4-Agent Orchestrated Invoice Breakdown ({result.filename})
                </caption>
                <thead>
                  <tr>
                    <th scope="col">SKU &amp; Product</th>
                    <th scope="col">HS-10 / Confidence</th>
                    <th scope="col">Origin → FTA</th>
                    <th scope="col">Qty × FOB</th>
                    <th scope="col">Baseline Duty</th>
                    <th scope="col">Optimized Duty</th>
                    <th scope="col">Net Savings</th>
                    <th scope="col">Audit Risk</th>
                  </tr>
                </thead>
                <tbody>
                  {result.lines.map((ln) => {
                    const riskBadge =
                      ln.risk_level === 'CRITICAL'
                        ? 'badge-terracotta'
                        : ln.risk_level === 'HIGH'
                          ? 'badge-block'
                          : ln.risk_level === 'WATCH'
                            ? 'badge-warn'
                            : 'badge-sage';
                    const isSelected = selectedLine?.line_no === ln.line_no;
                    return (
                      <tr
                        key={`${ln.line_no}-${ln.sku_code}`}
                        className={isSelected ? 'selected-row' : ''}
                        onClick={() => setSelectedLineNo(ln.line_no)}
                        style={{ cursor: 'pointer' }}
                        data-testid={`pipeline-line-${ln.sku_code}`}
                      >
                        <th scope="row">
                          <span className="mono" style={{ color: 'var(--sage-text)', marginRight: 8 }}>
                            {ln.sku_code}
                          </span>
                          <span style={{ fontWeight: 600, color: 'var(--ink)' }}>
                            {ln.product_name.length > 36
                              ? `${ln.product_name.slice(0, 36)}…`
                              : ln.product_name}
                          </span>
                          {ln.missing_fields.length > 0 && (
                            <span
                              className="badge badge-terracotta"
                              style={{ marginLeft: 8, padding: '2px 8px' }}
                            >
                              Missing {ln.missing_fields.join(', ')}
                            </span>
                          )}
                        </th>
                        <td data-label="HS-10" className="mono">
                          <strong>{ln.hs_code}</strong>{' '}
                          <span style={{ color: 'var(--ink-muted)' }}>
                            ({Math.round(ln.confidence * 100)}%)
                          </span>
                        </td>
                        <td data-label="Origin → FTA" className="mono">
                          {ln.origin_country} → <strong>{ln.recommended_origin}</strong> ({ln.target_market})
                        </td>
                        <td data-label="Qty × FOB" className="mono">
                          {ln.quantity.toLocaleString()} × {formatCurrency(ln.unit_price_usd)}
                        </td>
                        <td data-label="Baseline Duty" className="mono">
                          {formatWholeDollars(ln.original_duty_usd)} ({ln.original_duty_rate_pct.toFixed(1)}%)
                        </td>
                        <td data-label="Optimized Duty" className="mono">
                          {formatWholeDollars(ln.optimized_duty_usd)} ({ln.optimized_duty_rate_pct.toFixed(1)}%)
                        </td>
                        <td
                          data-label="Net Savings"
                          className="mono"
                          style={{
                            fontWeight: 700,
                            color: ln.savings_usd > 0 ? 'var(--sage-text)' : 'var(--ink-muted)',
                          }}
                        >
                          {ln.savings_usd > 0 ? `+${formatWholeDollars(ln.savings_usd)}` : '$0'}
                        </td>
                        <td data-label="Audit Risk">
                          <span className={`badge ${riskBadge}`}>{ln.risk_level}</span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Selected Line Statutory Evidence & Risk Findings Inspector */}
            {selectedLine && (
              <div className="line-inspector" data-testid="selected-line-inspector">
                <div className="line-inspector-head">
                  <div>
                    <span className="mono" style={{ fontWeight: 700, color: 'var(--sage-text)', marginRight: 8 }}>
                      LINE #{selectedLine.line_no} · {selectedLine.sku_code}
                    </span>
                    <strong>{selectedLine.product_name}</strong>
                  </div>
                  <span className="mono" style={{ fontSize: 12, color: 'var(--ink-secondary)' }}>
                    Lowest-Duty Corridor: <strong>{selectedLine.lowest_duty_corridor}</strong>
                  </span>
                </div>
                <div className="line-inspector-grid">
                  <div>
                    <div className="inspector-label">WCO GRI Legal Rule</div>
                    <div className="inspector-val">{selectedLine.gri_rule}</div>
                  </div>
                  <div>
                    <div className="inspector-label">Tariff Schedule Citation</div>
                    <div className="inspector-val">{selectedLine.tariff_citation}</div>
                  </div>
                  <div>
                    <div className="inspector-label">Optimal FTA Pathway</div>
                    <div className="inspector-val" style={{ color: 'var(--sage-text)', fontWeight: 600 }}>
                      {selectedLine.fta_program}
                    </div>
                    {selectedLine.origin_rule_citation && (
                      <div style={{ fontSize: 11.5, color: 'var(--ink-secondary)', marginTop: 3 }}>
                        {selectedLine.origin_rule_citation}
                      </div>
                    )}
                  </div>
                </div>
                {selectedLine.risk_findings.length > 0 && (
                  <div className="findings-list">
                    {selectedLine.risk_findings.map((f) => (
                      <div key={`${f.code}-${f.message}`} className="finding-row">
                        <span
                          className={`badge ${
                            f.severity === 'CRITICAL'
                              ? 'badge-terracotta'
                              : f.severity === 'HIGH'
                                ? 'badge-block'
                                : 'badge-warn'
                          }`}
                        >
                          {f.severity} · {f.code}
                        </span>
                        <span className="finding-msg">{f.message}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
