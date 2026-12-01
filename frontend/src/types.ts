export interface MarketEconomics {
  market_code: string;
  market_name: string;
  region: string;
  currency: string;
  vat_name: string;
  shipping_mode: string;
  chargeable_kg: number;
  fob_usd: number;
  freight_usd: number;
  insurance_usd: number;
  cif_usd: number;
  mfn_duty_rate_pct: number;
  additional_duty_rate_pct: number;
  shock_duty_rate_pct: number;
  effective_duty_rate_pct: number;
  duty_usd: number;
  vat_gst_rate_pct: number;
  vat_gst_usd: number;
  brokerage_usd: number;
  landed_cost_usd: number;
  fulfillment_usd: number;
  platform_fee_usd: number;
  marketing_cac_usd: number;
  total_unit_cost_usd: number;
  retail_price_usd: number;
  net_profit_usd: number;
  net_margin_pct: number;
  margin_erosion_pct: number;
  break_even_roas: number | null;
  margin_grade: 'HEALTHY' | 'WATCH' | 'EROSION_ALERT';
  annual_profit_usd: number;
  annual_duty_bill_usd: number;
}

export interface OriginShiftSimulation {
  current_origin: string;
  alternative_origin: string;
  assumed_alt_fob_usd: number;
  us_current_margin_pct: number;
  us_alt_margin_pct: number;
  annual_us_profit_delta_usd: number;
}

export interface EconomicsReport {
  sku_code: string;
  product_name: string;
  hs_code: string;
  hs_title: string;
  tariff_citation: string;
  origin_country: string;
  shipping_mode: string;
  annual_units: number;
  markets: MarketEconomics[];
  summary: {
    best_market: string;
    best_market_name: string;
    best_net_margin_pct: number;
    worst_market: string;
    worst_market_name: string;
    worst_net_margin_pct: number;
    average_net_margin_pct: number;
    erosion_alert_markets: string[];
    origin_shift_simulation: OriginShiftSimulation;
  };
}

export interface ClassificationResult {
  hs_code: string;
  chapter: string;
  category: string;
  title: string;
  confidence: number;
  matched_signals: string[];
  detected_attributes: string[];
  tariff_citation: string;
  notes: string;
  alternatives: Array<{
    hs_code: string;
    title: string;
    category: string;
    confidence: number;
  }>;
}

export interface ComplianceCheck {
  rule_id: string;
  title: string;
  status: 'PASS' | 'WARN' | 'BLOCK';
  regulation: string;
  requirement: string;
  remediation: string;
  estimated_lab_cost_usd: number;
  lead_time_days: number;
}

export interface MarketComplianceReport {
  market_code: string;
  market_name: string;
  primary_regulator: string;
  overall_status: 'PASS' | 'WARN' | 'BLOCK';
  readiness_score: number;
  counts: { pass: number; warn: number; block: number };
  estimated_remediation_cost_usd: number;
  estimated_lead_time_days: number;
  checks: ComplianceCheck[];
}

export interface AIReasoningReport {
  provider: string;
  azure_service: string;
  model?: string;
  live_llm_used?: boolean;
  latency_ms?: number;
  hs_code_verified?: string;
  gri_rule?: string;
  rationale: string;
  regulatory_gaps?: string[];
  origin_advice?: string;
}

export interface FullAuditResult {
  audit_id?: string;
  audit_timestamp_utc: string;
  sku_code: string;
  product_name: string;
  description: string;
  materials: string;
  origin_country: string;
  certifications_held: string[];
  label_languages_ready: string[];
  has_local_responsible_person: boolean;
  classification: ClassificationResult;
  economics: EconomicsReport;
  ai_reasoning?: AIReasoningReport;
  compliance: {
    summary: {
      markets_audited: number;
      average_readiness_score: number;
      total_pass: number;
      total_warn: number;
      total_block: number;
      ready_to_ship_markets: string[];
      blocked_markets: string[];
    };
    markets: MarketComplianceReport[];
  };
}

export interface SavedSkuRecord {
  audit_id: string;
  sku_code: string;
  product_name: string;
  hs_code: string;
  origin_country: string;
  fob_usd: number;
  retail_price_usd: number;
  best_market: string;
  best_margin_pct: number;
  worst_market: string;
  worst_margin_pct: number;
  avg_readiness_score: number;
  block_count: number;
  created_at_utc: string;
  input_payload: Record<string, unknown>;
  audit_result: FullAuditResult;
}

export interface BatchAuditResponse {
  job_id: string;
  filename: string;
  total_skus: number;
  blocked_skus: number;
  avg_best_margin_pct: number;
  avg_readiness_score: number;
  queue_receipt: {
    provider: string;
    queue: string;
    dispatched: boolean;
  };
  rows: Array<{
    audit_id: string;
    sku_code: string;
    product_name: string;
    hs_code: string;
    confidence: number;
    best_market: string;
    best_margin_pct: number;
    worst_market: string;
    worst_margin_pct: number;
    avg_readiness_score: number;
    total_blocks: number;
  }>;
}

export interface AzureServiceStatus {
  index: number;
  service_key: string;
  azure_service: string;
  bicep_resource_type: string;
  role: string;
  planned_sku: string;
  projected_monthly_usd: number;
  imagine_cup_threshold_usd: number;
  meets_one_dollar_gate: boolean;
  mode: 'azure-live' | 'Local Deterministic Mode (Azure-Ready)' | string;
  configured_env_vars: string[];
  required_env_vars: string[];
  health: string;
}

export interface AzureStatusPayload {
  subscription_id_configured: boolean;
  resource_group: string;
  primary_region: string;
  runtime_profile: string;
  total_azure_services: number;
  live_cloud_connected: number;
  local_verified_ready: number;
  projected_monthly_credit_burn_usd: number;
  imagine_cup_gate_status: string;
  services: AzureServiceStatus[];
  telemetry: {
    total_operations: number;
    persisted_audits: number;
    batch_jobs_processed: number;
    avg_latency_ms: number;
    max_latency_ms: number;
    availability_sla_pct: number;
    recent_spans: Array<{
      operation: string;
      duration_ms: number;
      status_code: number;
      azure_service: string;
      metadata: Record<string, unknown>;
      created_at_utc: string;
    }>;
  };
}

export interface SampleInvoicePreset {
  sample_id: string;
  title: string;
  subtitle: string;
  format: 'csv' | 'json' | 'text';
  filename: string;
  target_market: string;
  sku_count: number;
  highlight_badge: string;
  content: string;
}

export interface AgentStageReport {
  agent_id: string;
  step: number;
  name: string;
  azure_service: string;
  status: 'COMPLETED' | 'RUNNING' | 'IDLE';
  duration_ms: number;
  summary: string;
  citations: string[];
  metrics: Record<string, string | number>;
}

export interface AgentRiskFinding {
  line_no?: number;
  sku_code?: string;
  category: string;
  severity: 'CRITICAL' | 'HIGH' | 'WARN';
  code: string;
  message: string;
}

export interface AgentPipelineLineResult {
  line_no: number;
  sku_code: string;
  product_name: string;
  materials: string;
  unit_price_usd: number;
  quantity: number;
  line_value_usd: number;
  origin_country: string;
  target_market: string;
  missing_fields: string[];
  anomalies: string[];
  hs_code: string;
  hs6_code: string;
  hs_title: string;
  category: string;
  gri_rule: string;
  confidence: number;
  tariff_citation: string;
  original_duty_rate_pct: number;
  optimized_duty_rate_pct: number;
  original_duty_usd: number;
  optimized_duty_usd: number;
  savings_usd: number;
  recommended_origin: string;
  fta_program: string;
  rvc_required_pct?: number;
  rvc_qualified?: boolean;
  origin_rule_citation?: string;
  lowest_duty_corridor: string;
  risk_level: 'CRITICAL' | 'HIGH' | 'WATCH' | 'CLEAR';
  risk_findings: AgentRiskFinding[];
  compliance_blocks: number;
  compliance_readiness_pct: number;
}

export interface CorridorManifestSummary {
  market_code: string;
  market_name: string;
  total_duty_usd: number;
  total_landed_usd: number;
  avg_duty_rate_pct: number;
}

export interface MultiAgentPipelineResponse {
  pipeline_version: string;
  runtime_mode?: string;
  executed_at_utc: string;
  filename: string;
  detected_format: 'csv' | 'json' | 'text';
  document_meta: Record<string, string>;
  total_duration_ms: number;
  audit_fingerprint_sha256: string;
  summary: {
    total_skus: number;
    total_units: number;
    total_declared_value_usd: number;
    total_original_duty_usd: number;
    total_optimized_duty_usd: number;
    total_savings_usd: number;
    totalSavingsUsd: number;
    savings_pct: number;
    avg_confidence_pct: number;
    critical_risk_count: number;
    high_risk_count: number;
    ad_cvd_alerts: number;
    undervaluation_alerts: number;
    anomaly_lines: number;
  };
  agents: AgentStageReport[];
  corridor_summary: CorridorManifestSummary[];
  lines: AgentPipelineLineResult[];
  findings: AgentRiskFinding[];
  llm_lead_memo?: AIReasoningReport | null;
}

export interface StressWaterfallNode {
  id: string;
  label: string;
  kind: 'total' | 'subtotal' | 'negative' | 'positive';
  amount_usd: number;
}

export interface StressCategorySummary {
  vertical: string;
  sku_count: number;
  revenue_usd: number;
  baseline_duty_usd: number;
  shocked_duty_and_cbam_usd: number;
  ebitda_exposure_usd: number;
  rescued_margin_usd: number;
  breached_before: number;
  breached_after: number;
}

export interface StressSkuRow {
  sku_code: string;
  product_name: string;
  vertical: string;
  hs_code: string;
  origin_country: string;
  primary_market: string;
  annual_units: number;
  annual_revenue_usd: number;
  baseline_duty_rate_pct: number;
  shocked_duty_rate_pct: number;
  rerouted_duty_rate_pct: number;
  baseline_duty_usd: number;
  shocked_duty_and_cbam_usd: number;
  cbam_levy_usd: number;
  baseline_margin_pct: number;
  shocked_margin_pct: number;
  rerouted_margin_pct: number;
  ebitda_exposure_usd: number;
  rescued_margin_usd: number;
  recommended_origin: string;
  recommended_route: string;
  floor_breached_shock: boolean;
  floor_breached_post: boolean;
  action_tier: 'URGENT_REROUTE' | 'REPRICE_ALERT' | 'OPTIMIZE_ORIGIN' | 'RESILIENT';
}

export interface TariffStressResponse {
  engine_version: string;
  executed_at_utc: string;
  duration_ms: number;
  source_mode: 'flagship-50sku-portfolio' | 'active-4agent-bom';
  portfolio_label: string;
  stress_fingerprint_sha256: string;
  params: {
    us_section301_shock_pct: number;
    eu_cbam_eur_per_ton: number;
    nearshore_logistics_premium_pct: number;
    target_margin_floor_pct: number;
  };
  summary: {
    total_skus: number;
    total_annual_units: number;
    total_annual_revenue_usd: number;
    baseline_total_duty_usd: number;
    shocked_total_duty_usd: number;
    shocked_cbam_levy_usd: number;
    shocked_total_duty_and_cbam_usd: number;
    rerouted_total_duty_and_cbam_usd: number;
    tariff_shock_delta_usd: number;
    baseline_ebitda_usd: number;
    shocked_ebitda_usd: number;
    rerouted_ebitda_usd: number;
    ebitda_exposure_usd: number;
    rescued_margin_usd: number;
    rescuedMarginUsd: number;
    rescue_recovery_pct: number;
    baseline_avg_margin_pct: number;
    shocked_avg_margin_pct: number;
    rerouted_avg_margin_pct: number;
    breached_before_reroute_count: number;
    breached_after_reroute_count: number;
    skus_recommended_to_reroute: number;
  };
  waterfall: StressWaterfallNode[];
  category_breakdown: StressCategorySummary[];
  top_urgent_skus: StressSkuRow[];
  skus: StressSkuRow[];
}
