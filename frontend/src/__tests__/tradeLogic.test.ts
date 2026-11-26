import { describe, expect, it } from 'vitest';
import {
  detectInvoiceFormat,
  formatCurrency,
  formatSignedDollars,
  formatWholeDollars,
  summarizePipelineSavings,
} from '../api';
import type { MultiAgentPipelineResponse } from '../types';

async function readLocalText(relPath: string): Promise<string> {
  const modName = ['node', 'fs'].join(':');
  const fsMod = (await import(/* @vite-ignore */ modName)) as {
    readFileSync: (path: URL, encoding: string) => string;
  };
  return fsMod.readFileSync(new URL(relPath, import.meta.url), 'utf-8');
}

describe('LoomPulse AI Swiss Trade Desk Unit Contracts', () => {
  it('formats unit economics currency and signed profit deltas accurately', () => {
    expect(formatCurrency(18.334)).toBe('$18.33');
    expect(formatCurrency(-4.5)).toBe('-$4.50');
    expect(formatSignedDollars(40350.4)).toBe('+$40,350');
    expect(formatSignedDollars(-12400.2)).toBe('-$12,400');
  });

  it('formats whole-dollar tariff savings cleanly for Swiss tabular KPIs', () => {
    expect(formatWholeDollars(42815.7)).toBe('$42,816');
    expect(formatWholeDollars(0)).toBe('$0');
    expect(formatWholeDollars(-1250.2)).toBe('-$1,250');
  });

  it('detects CSV, JSON, and commercial invoice text formats reliably by filename and content', () => {
    expect(detectInvoiceFormat('bom.json', '{"items":[]}')).toBe('json');
    expect(detectInvoiceFormat('bom.csv', 'sku_code,product_name,unit_price_usd\n')).toBe('csv');
    expect(detectInvoiceFormat('raw_upload.dat', '[{"sku":"A1"}]')).toBe('json');
    expect(detectInvoiceFormat('raw_upload.dat', 'sku,product,price,qty\nA1,Lamp,12,100')).toBe('csv');
    expect(
      detectInvoiceFormat(
        'commercial_invoice.txt',
        'LINE 1 | Product: Solar Panel | Qty: 100 | Unit Price: $68.00 | Origin: CN'
      )
    ).toBe('text');
  });

  it('computes line-summed tariff savings, duty reduction %, and flagged SKU counts accurately', () => {
    const sampleResponse: MultiAgentPipelineResponse = {
      pipeline_version: 'v4.1-4agent-azure',
      executed_at_utc: '2026-11-26T00:00:00Z',
      filename: 'test.csv',
      detected_format: 'csv',
      document_meta: {},
      total_duration_ms: 14.2,
      audit_fingerprint_sha256: 'a'.repeat(64),
      summary: {
        total_skus: 2,
        total_units: 1500,
        total_declared_value_usd: 20000,
        total_original_duty_usd: 5000,
        total_optimized_duty_usd: 1000,
        total_savings_usd: 4000,
        totalSavingsUsd: 4000,
        savings_pct: 80.0,
        avg_confidence_pct: 94.0,
        critical_risk_count: 1,
        high_risk_count: 0,
        ad_cvd_alerts: 1,
        undervaluation_alerts: 0,
        anomaly_lines: 0,
      },
      agents: [],
      corridor_summary: [],
      lines: [
        {
          line_no: 1,
          sku_code: 'S1',
          product_name: 'GaN Charger',
          materials: 'PCBA',
          unit_price_usd: 12,
          quantity: 1000,
          line_value_usd: 12000,
          origin_country: 'CN',
          target_market: 'US',
          missing_fields: [],
          anomalies: [],
          hs_code: '8504.40.8500',
          hs6_code: '8504.40',
          hs_title: 'GaN Charger',
          category: 'Power & Batteries',
          gri_rule: 'WCO GRI 1',
          confidence: 0.96,
          tariff_citation: 'HTSUS 8504.40.8500',
          original_duty_rate_pct: 25,
          optimized_duty_rate_pct: 0,
          original_duty_usd: 3000,
          optimized_duty_usd: 0,
          savings_usd: 3000,
          recommended_origin: 'MX',
          fta_program: 'USMCA',
          lowest_duty_corridor: 'JP',
          risk_level: 'CLEAR',
          risk_findings: [],
          compliance_blocks: 0,
          compliance_readiness_pct: 100,
        },
        {
          line_no: 2,
          sku_code: 'S2',
          product_name: 'Solar Panel',
          materials: 'Silicon PV',
          unit_price_usd: 16,
          quantity: 500,
          line_value_usd: 8000,
          origin_country: 'CN',
          target_market: 'US',
          missing_fields: [],
          anomalies: [],
          hs_code: '8504.40.9580',
          hs6_code: '8504.40',
          hs_title: 'Solar Panel',
          category: 'Power & Batteries',
          gri_rule: 'WCO GRI 1',
          confidence: 0.92,
          tariff_citation: 'HTSUS 8504.40.9580',
          original_duty_rate_pct: 25,
          optimized_duty_rate_pct: 12.5,
          original_duty_usd: 2000,
          optimized_duty_usd: 1000,
          savings_usd: 1000,
          recommended_origin: 'VN',
          fta_program: 'VN Non-301',
          lowest_duty_corridor: 'EU-DE',
          risk_level: 'CRITICAL',
          risk_findings: [
            {
              category: 'ANTI_DUMPING',
              severity: 'CRITICAL',
              code: 'ADCVD-850440',
              message: 'Solar AD/CVD risk',
            },
          ],
          compliance_blocks: 1,
          compliance_readiness_pct: 70,
        },
      ],
      findings: [],
    };
    const stats = summarizePipelineSavings(sampleResponse);
    expect(stats.savingsUsd).toBe(4000);
    expect(stats.dutyReductionPct).toBe(80.0);
    expect(stats.flaggedLineCount).toBe(1);
  });

  it('enforces Swiss pure-white design tokens in index.css and forbids warm cream/blue/cyan/teal/purple', async () => {
    const css = (await readLocalText('../index.css')).toLowerCase();

    expect(css).toContain('--white: #ffffff');
    expect(css).toContain('--surface: #f6f7f8');
    expect(css).toContain('--ink: #111111');
    expect(css).toContain('--emerald: #0f7b4f');
    expect(css).toContain('--alert: #e5531a');
    expect(css).toContain('--gallery: #fafafa');
    expect(css).toContain('--sage: #2d6a4f');
    expect(css).toContain('--terracotta: #c84b31');

    // Old v1 warm linen/espresso palette must be completely absent
    expect(css).not.toContain('#f6f2ea');
    expect(css).not.toContain('#1d1815');
    expect(css).not.toContain('#c74b2a');
    expect(css).not.toContain('#c6922e');

    // Strictly forbid blue/cyan/teal/purple accents anywhere in index.css
    const forbiddenAccents = ['#0070f3', '#2563eb', '#3b82f6', '#06b6d4', '#14b8a6', '#7c3aed', '#8b5cf6', '#a855f7'];
    for (const hex of forbiddenAccents) {
      expect(css).not.toContain(hex);
    }
  });

  it('verifies AgentPipelineStudio exposes 4-agent UI, file dropzone, and SHA-256 controls cleanly', async () => {
    const src = await readLocalText('../components/AgentPipelineStudio.tsx');
    expect(src).toContain('bom-dropzone');
    expect(src).toContain('agent-relay-grid');
    expect(src).toContain('kpi-total-savings');
    expect(src).toContain('audit-sha256');
    expect(src).toContain('pipeline-sku-table');
    expect(src).not.toMatch(/\bTODO\b|\bFIXME\b|NotImplementedError/);
  });

  it('verifies App.tsx wires the 4-Agent Pipeline navigation tab alongside existing modules', async () => {
    const appSrc = await readLocalText('../App.tsx');
    expect(appSrc).toContain('AgentPipelineStudio');
    expect(appSrc).toContain('data-testid="nav-agents"');
    expect(appSrc).toContain('data-testid="nav-tariff"');
    expect(appSrc).toContain('data-testid="nav-compliance"');
    expect(appSrc).toContain('data-testid="nav-azure"');
  });
});
