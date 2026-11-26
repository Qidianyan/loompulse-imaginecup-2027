import type {
  AIReasoningReport,
  AzureStatusPayload,
  BatchAuditResponse,
  ClassificationResult,
  EconomicsReport,
  FullAuditResult,
  MultiAgentPipelineResponse,
  SampleInvoicePreset,
  SavedSkuRecord,
  TariffStressResponse,
} from './types';

const API_BASE = import.meta.env.VITE_API_BASE || '';

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${url}`, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return (await res.json()) as T;
}

export async function fetchSavedSkus(): Promise<{ count: number; skus: SavedSkuRecord[] }> {
  return requestJson('/api/v1/skus');
}

export async function runLiveSimulation(payload: {
  sku_code: string;
  product_name: string;
  hs_code: string;
  fob_usd: number;
  retail_price_usd: number;
  weight_kg: number;
  volume_cbm: number;
  shipping_mode: string;
  origin_country: string;
  tariff_shock_pct: number;
  freight_multiplier: number;
  marketing_cac_usd: number;
  annual_units: number;
}): Promise<EconomicsReport> {
  return requestJson('/api/v1/simulate', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function runFullSkuAudit(payload: {
  sku_code: string;
  product_name: string;
  description: string;
  materials: string;
  hs_code?: string;
  fob_usd: number;
  retail_price_usd: number;
  weight_kg: number;
  volume_cbm: number;
  shipping_mode: string;
  origin_country: string;
  marketing_cac_usd: number;
  annual_units: number;
  certifications_held: string[];
  label_languages_ready: string[];
  has_local_responsible_person: boolean;
}): Promise<FullAuditResult> {
  return requestJson('/api/v1/skus/audit', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function runLiveLlmAnalysis(payload: {
  product_name: string;
  description: string;
  materials: string;
  origin_country: string;
  hs_code?: string;
}): Promise<{ classification: ClassificationResult; reasoning: AIReasoningReport }> {
  return requestJson('/api/v1/llm/analyze', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function runBatchCsvAudit(filename: string, csv_text: string): Promise<BatchAuditResponse> {
  return requestJson('/api/v1/batch/csv', {
    method: 'POST',
    body: JSON.stringify({ filename, csv_text }),
  });
}

export async function fetchDossierText(auditId: string, format: 'markdown' | 'json'): Promise<string> {
  const res = await fetch(`${API_BASE}/api/v1/audits/${encodeURIComponent(auditId)}/dossier?format=${format}`);
  if (!res.ok) {
    throw new Error(`Dossier fetch failed (${res.status})`);
  }
  return res.text();
}

export async function fetchAzureStatus(): Promise<AzureStatusPayload> {
  return requestJson('/api/v1/azure/status');
}

export async function fetchAgentSampleInvoices(): Promise<{ samples: SampleInvoicePreset[] }> {
  return requestJson('/api/agents/samples');
}

export async function runAgentBomPipeline(
  payload: {
    content?: string;
    sample_id?: string;
    filename?: string;
    format?: 'auto' | 'csv' | 'json' | 'text';
    target_market?: string;
    use_llm?: boolean;
  },
  signal?: AbortSignal
): Promise<MultiAgentPipelineResponse> {
  const res = await fetch(`${API_BASE}/api/agents/ingest-bom`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok) {
    let msg = `API ${res.status}`;
    try {
      const errBody = (await res.json()) as { error?: string; code?: string };
      if (errBody.error) {
        msg = errBody.code ? `${errBody.code}: ${errBody.error}` : errBody.error;
      }
    } catch {
      const raw = await res.text();
      if (raw) msg = `API ${res.status}: ${raw}`;
    }
    throw new Error(msg);
  }
  return (await res.json()) as MultiAgentPipelineResponse;
}

export function formatCurrency(value: number): string {
  const sign = value < 0 ? '-' : '';
  return `${sign}$${Math.abs(value).toFixed(2)}`;
}

export function formatWholeDollars(value: number): string {
  const sign = value < 0 ? '-' : '';
  return `${sign}$${Math.round(Math.abs(value)).toLocaleString('en-US')}`;
}

export function formatSignedDollars(value: number): string {
  const rounded = Math.round(value);
  return `${rounded >= 0 ? '+' : '-'}$${Math.abs(rounded).toLocaleString('en-US')}`;
}

export function detectInvoiceFormat(filename: string, content: string): 'csv' | 'json' | 'text' {
  const lower = filename.trim().toLowerCase();
  if (lower.endsWith('.json')) return 'json';
  if (lower.endsWith('.csv')) return 'csv';
  const trimmed = content.trimStart();
  if (trimmed.startsWith('{') || trimmed.startsWith('[')) return 'json';
  const firstLine = trimmed.split(/\r?\n/, 1)[0] || '';
  if (firstLine.includes(',') && /(sku|product|item|price|fob|qty|quantity)/i.test(firstLine)) {
    return 'csv';
  }
  return 'text';
}

export function summarizePipelineSavings(result: MultiAgentPipelineResponse): {
  savingsUsd: number;
  dutyReductionPct: number;
  flaggedLineCount: number;
} {
  const lineSum = result.lines.reduce((acc, ln) => acc + ln.savings_usd, 0);
  const savingsUsd = Number(lineSum.toFixed(2));
  const dutyReductionPct =
    result.summary.total_original_duty_usd > 0
      ? Number(((savingsUsd / result.summary.total_original_duty_usd) * 100).toFixed(1))
      : 0;
  const flaggedLineCount = result.lines.filter(
    (ln) => ln.risk_level === 'CRITICAL' || ln.risk_level === 'HIGH' || ln.missing_fields.length > 0
  ).length;
  return { savingsUsd, dutyReductionPct, flaggedLineCount };
}

export async function runTariffStressTest(
  payload: {
    us_section301_shock_pct: number;
    eu_cbam_eur_per_ton: number;
    nearshore_logistics_premium_pct: number;
    target_margin_floor_pct: number;
    custom_items?: Array<Record<string, unknown>>;
    portfolio_label?: string;
  },
  signal?: AbortSignal
): Promise<TariffStressResponse> {
  const res = await fetch(`${API_BASE}/api/stress/simulate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok) {
    let msg = `API ${res.status}`;
    try {
      const errBody = (await res.json()) as { error?: string; code?: string };
      if (errBody.error) {
        msg = errBody.code ? `${errBody.code}: ${errBody.error}` : errBody.error;
      }
    } catch {
      const raw = await res.text();
      if (raw) msg = `API ${res.status}: ${raw}`;
    }
    throw new Error(msg);
  }
  return (await res.json()) as TariffStressResponse;
}

export async function exportComplianceDossierPdf(payload: {
  report_type: 'agent_pipeline' | 'tariff_stress';
  pipeline_result?: MultiAgentPipelineResponse;
  stress_result?: TariffStressResponse;
}): Promise<{ blob: Blob; filename: string; sha256: string }> {
  const res = await fetch(`${API_BASE}/api/compliance/export-pdf`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    let msg = `PDF export failed (${res.status})`;
    try {
      const errBody = (await res.json()) as { error?: string; code?: string };
      if (errBody.error) {
        msg = errBody.code ? `${errBody.code}: ${errBody.error}` : errBody.error;
      }
    } catch {
      // ignore non-JSON fallback
    }
    throw new Error(msg);
  }
  const ctype = (res.headers.get('Content-Type') || '').toLowerCase();
  if (!ctype.includes('application/pdf')) {
    throw new Error(`Unexpected PDF Content-Type: ${ctype}`);
  }
  const blob = await res.blob();
  const sha256 = res.headers.get('X-Audit-SHA256') || '';
  const disp = res.headers.get('Content-Disposition') || '';
  const fnMatch = disp.match(/filename="([^"]+)"/);
  const filename =
    fnMatch?.[1] ||
    (payload.report_type === 'tariff_stress'
      ? 'LoomPulse_Tariff_Stress_Dossier.pdf'
      : 'LoomPulse_Compliance_Dossier.pdf');
  return { blob, filename, sha256 };
}

export function formatCompactDollars(value: number): string {
  const sign = value < 0 ? '-' : '';
  const abs = Math.abs(value);
  if (abs >= 1_000_000) {
    return `${sign}$${(abs / 1_000_000).toFixed(2)}M`;
  }
  if (abs >= 10_000) {
    return `${sign}$${(abs / 1_000).toFixed(1)}K`;
  }
  return `${sign}$${Math.round(abs).toLocaleString('en-US')}`;
}

export function computeStressRescueSummary(result: TariffStressResponse): {
  rescuedUsd: number;
  breachesEliminated: number;
  residualExposureUsd: number;
} {
  const rescuedUsd = Number(result.summary.rescued_margin_usd.toFixed(2));
  const breachesEliminated = Math.max(
    0,
    result.summary.breached_before_reroute_count - result.summary.breached_after_reroute_count
  );
  const residualExposureUsd = Number(
    Math.max(0, result.summary.ebitda_exposure_usd - rescuedUsd).toFixed(2)
  );
  return { rescuedUsd, breachesEliminated, residualExposureUsd };
}
