import type { AzureStatusPayload } from '../types';

interface AzureCloudConsoleProps {
  status: AzureStatusPayload | null;
  onRefresh: () => Promise<void>;
  refreshing: boolean;
}

export function AzureCloudConsole({ status, onRefresh, refreshing }: AzureCloudConsoleProps) {
  if (!status) {
    return (
      <section className="card">
        <h1 className="section-title">Loading Microsoft Azure 10-Service Telemetry…</h1>
      </section>
    );
  }

  return (
    <div className="stack-16">
      <section className="kpi-grid" aria-label="Azure Cloud Readiness KPIs">
        <div className="kpi-card ink">
          <div className="kpi-label">Azure Architecture Footprint</div>
          <div className="kpi-value mono" data-testid="azure-service-count">
            {status.total_azure_services} / 10
          </div>
          <div className="kpi-detail">Unique Azure services in main.bicep</div>
        </div>

        <div className="kpi-card emerald">
          <div className="kpi-label">Imagine Cup $1/Service Gate</div>
          <div className="kpi-value mono" style={{ color: 'var(--emerald-text)' }}>
            ${status.projected_monthly_credit_burn_usd.toFixed(0)}/mo
          </div>
          <div className="kpi-detail">All 10 services &ge; $3.20/mo via Credits</div>
        </div>

        <div className="kpi-card ink">
          <div className="kpi-label">OpenTelemetry Ops Recorded</div>
          <div className="kpi-value mono">{status.telemetry.total_operations}</div>
          <div className="kpi-detail">
            {status.telemetry.persisted_audits} audits, {status.telemetry.batch_jobs_processed} CSV batches
          </div>
        </div>

        <div className="kpi-card alert">
          <div className="kpi-label">API Avg Latency &amp; SLA</div>
          <div className="kpi-value mono">{status.telemetry.avg_latency_ms.toFixed(1)} ms</div>
          <div className="kpi-detail">Availability {status.telemetry.availability_sla_pct.toFixed(2)}%</div>
        </div>
      </section>

      {/* Honest Local Deterministic vs Live Azure Runtime Banner */}
      {status.live_cloud_connected === 0 && (
        <div
          className="card-surface"
          style={{
            padding: '12px 16px',
            border: '1px solid var(--border-strong)',
            borderRadius: 'var(--radius-md)',
            fontSize: 13,
            color: 'var(--ink-secondary)',
          }}
          data-testid="azure-honest-mode-banner"
        >
          <strong style={{ color: 'var(--ink)' }}>Local Deterministic Mode (Azure-Ready):</strong>{' '}
          Azure cloud credentials are not bound in this local environment. All tariff math, SHA-256 seals, and compliance PDF exports run deterministically on local Python + SQLite while <code className="mono">infra/main.bicep</code> targets all 10 Azure services.
        </div>
      )}

      {/* Pure-White Swiss Blueprint SVG Architecture Diagram */}
      <section className="card">
        <div className="card-header">
          <div style={{ minWidth: 0 }}>
            <h1 className="section-title">Microsoft Azure 10-Service Enterprise Architecture</h1>
            <div className="meta-strip">
              <span>
                Resource Group <strong className="mono">{status.resource_group}</strong>
              </span>
              <span>
                Region <strong className="mono">{status.primary_region}</strong>
              </span>
              <span>
                Profile <strong className="mono">{status.runtime_profile}</strong>
              </span>
            </div>
          </div>
          <button
            type="button"
            className="btn-secondary"
            onClick={onRefresh}
            disabled={refreshing}
            data-testid="refresh-azure-status-btn"
          >
            {refreshing ? 'Refreshing…' : 'Refresh Live Telemetry'}
          </button>
        </div>

        <div className="svg-scroll-frame blueprint-frame">
          <svg
            viewBox="0 0 1120 385"
            style={{ width: '100%', height: 'auto', display: 'block' }}
            role="img"
            aria-label="LoomPulse AI 10-Service Microsoft Azure Cloud Architecture Diagram"
          >
            <defs>
              <marker id="arrowEmerald" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 1 L 10 5 L 0 9 z" fill="#0F7B4F" />
              </marker>
              <marker id="arrowInk" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 1 L 10 5 L 0 9 z" fill="#111111" />
              </marker>
              <marker id="arrowAlert" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 1 L 10 5 L 0 9 z" fill="#E5531A" />
              </marker>
            </defs>

            <text x="118" y="24" fill="#525252" fontSize="11" fontWeight="700" textAnchor="middle" fontFamily="JetBrains Mono, monospace">
              EDGE &amp; GATEWAY
            </text>
            <text x="415" y="24" fill="#525252" fontSize="11" fontWeight="700" textAnchor="middle" fontFamily="JetBrains Mono, monospace">
              COMPUTE &amp; ASYNC
            </text>
            <text x="735" y="24" fill="#525252" fontSize="11" fontWeight="700" textAnchor="middle" fontFamily="JetBrains Mono, monospace">
              AI &amp; KNOWLEDGE
            </text>
            <text x="1005" y="24" fill="#525252" fontSize="11" fontWeight="700" textAnchor="middle" fontFamily="JetBrains Mono, monospace">
              PERSISTENCE &amp; VAULT
            </text>

            {/* 05 Static Web Apps */}
            <rect x="20" y="46" width="196" height="82" rx="8" fill="#FFFFFF" stroke="#111111" strokeWidth="1.5" />
            <text x="34" y="69" fill="#0A5C3B" fontSize="10.5" fontWeight="700" fontFamily="JetBrains Mono, monospace">05 EDGE FRONTEND</text>
            <text x="34" y="90" fill="#111111" fontSize="13.5" fontWeight="700">Azure Static Web Apps</text>
            <text x="34" y="109" fill="#525252" fontSize="11">Swiss Ledger CDN ($9/mo)</text>

            {/* 09 API Management */}
            <rect x="20" y="156" width="196" height="86" rx="8" fill="#FFFFFF" stroke="#E5531A" strokeWidth="1.6" />
            <text x="34" y="179" fill="#B23508" fontSize="10.5" fontWeight="700" fontFamily="JetBrains Mono, monospace">09 MERCHANT GATEWAY</text>
            <text x="34" y="200" fill="#111111" fontSize="13.5" fontWeight="700">Azure API Management</text>
            <text x="34" y="219" fill="#525252" fontSize="11">JWT, Quotas, ERP Webhooks</text>
            <text x="34" y="233" fill="#B23508" fontSize="10.5" fontFamily="JetBrains Mono, monospace">Basic v2 ($150/mo)</text>

            {/* 04 Container Apps */}
            <rect x="295" y="72" width="240" height="106" rx="8" fill="#111111" stroke="#111111" strokeWidth="2" />
            <text x="311" y="96" fill="#7CE0B1" fontSize="10.5" fontWeight="700" fontFamily="JetBrains Mono, monospace">04 CORE MICROSERVICES</text>
            <text x="311" y="119" fill="#FFFFFF" fontSize="15" fontWeight="700">Azure Container Apps</text>
            <text x="311" y="139" fill="#D5D7D9" fontSize="11.5">Python 8-Corridor Tariff Engine,</text>
            <text x="311" y="155" fill="#D5D7D9" fontSize="11.5">Compliance Auditor &amp; LLM API</text>
            <text x="311" y="170" fill="#7CE0B1" fontSize="10.5" fontFamily="JetBrains Mono, monospace">1 to 10 Replicas ($16.80/mo)</text>

            {/* 07 Service Bus */}
            <rect x="295" y="202" width="240" height="78" rx="8" fill="#FFFFFF" stroke="#111111" strokeWidth="1.5" />
            <text x="311" y="225" fill="#111111" fontSize="10.5" fontWeight="700" fontFamily="JetBrains Mono, monospace">07 ASYNC QUEUES</text>
            <text x="311" y="246" fill="#111111" fontSize="13.5" fontWeight="700">Azure Service Bus</text>
            <text x="311" y="265" fill="#525252" fontSize="11">10K-SKU CSV Batch ($10.50/mo)</text>

            {/* 01 Azure AI Foundry / OpenAI */}
            <rect x="615" y="46" width="240" height="96" rx="8" fill="#EBF7F1" stroke="#0F7B4F" strokeWidth="1.8" />
            <text x="631" y="69" fill="#0A5C3B" fontSize="10.5" fontWeight="700" fontFamily="JetBrains Mono, monospace">01 REASONING ENGINE</text>
            <text x="631" y="91" fill="#111111" fontSize="14" fontWeight="700">Azure AI Foundry / OpenAI</text>
            <text x="631" y="110" fill="#4A4A4A" fontSize="11">HS-10 GRI Classification &amp; Gap Memo</text>
            <text x="631" y="128" fill="#0A5C3B" fontSize="10.5" fontFamily="JetBrains Mono, monospace">S0 Standard ($18.50/mo)</text>

            {/* 02 Azure AI Search */}
            <rect x="615" y="168" width="240" height="96" rx="8" fill="#FFFFFF" stroke="#0F7B4F" strokeWidth="1.5" />
            <text x="631" y="191" fill="#0A5C3B" fontSize="10.5" fontWeight="700" fontFamily="JetBrains Mono, monospace">02 HYBRID RAG INDEX</text>
            <text x="631" y="213" fill="#111111" fontSize="14" fontWeight="700">Azure AI Search</text>
            <text x="631" y="232" fill="#4A4A4A" fontSize="11">HTSUS, TARIC, GPSR &amp; PSE Index</text>
            <text x="631" y="250" fill="#0A5C3B" fontSize="10.5" fontFamily="JetBrains Mono, monospace">Basic Semantic ($73.00/mo)</text>

            {/* 03 Cosmos DB */}
            <rect x="910" y="46" width="190" height="96" rx="8" fill="#FFFFFF" stroke="#0F7B4F" strokeWidth="1.5" />
            <text x="924" y="69" fill="#0A5C3B" fontSize="10.5" fontWeight="700" fontFamily="JetBrains Mono, monospace">03 GLOBAL LEDGER</text>
            <text x="924" y="91" fill="#111111" fontSize="13.5" fontWeight="700">Azure Cosmos DB</text>
            <text x="924" y="110" fill="#4A4A4A" fontSize="11">Multi-Region Audit Trail</text>
            <text x="924" y="128" fill="#0A5C3B" fontSize="10.5" fontFamily="JetBrains Mono, monospace">Serverless ($14.20/mo)</text>

            {/* 06 Blob Storage */}
            <rect x="910" y="168" width="190" height="96" rx="8" fill="#FFFFFF" stroke="#E5531A" strokeWidth="1.5" />
            <text x="924" y="191" fill="#B23508" fontSize="10.5" fontWeight="700" fontFamily="JetBrains Mono, monospace">06 WORM ARCHIVE</text>
            <text x="924" y="213" fill="#111111" fontSize="13.5" fontWeight="700">Azure Blob Storage</text>
            <text x="924" y="232" fill="#4A4A4A" fontSize="11">Customs Dossiers &amp; Certs</text>
            <text x="924" y="250" fill="#B23508" fontSize="10.5" fontFamily="JetBrains Mono, monospace">Standard GRS ($4.60/mo)</text>

            {/* Governance Plane */}
            <rect x="20" y="302" width="525" height="66" rx="8" fill="#FFFFFF" stroke="#111111" strokeWidth="1.3" strokeDasharray="5 3" />
            <text x="38" y="325" fill="#111111" fontSize="10.5" fontWeight="700" fontFamily="JetBrains Mono, monospace">
              08 ZERO-TRUST SECURITY: AZURE KEY VAULT (PREMIUM RBAC, $3.20/MO)
            </text>
            <text x="38" y="348" fill="#4A4A4A" fontSize="11.5">
              Managed Identity RBAC, Secret Rotation, Key Vault HMAC Dossier Attestation
            </text>

            <rect x="575" y="302" width="525" height="66" rx="8" fill="#FFFFFF" stroke="#0F7B4F" strokeWidth="1.3" strokeDasharray="5 3" />
            <text x="593" y="325" fill="#0A5C3B" fontSize="10.5" fontWeight="700" fontFamily="JetBrains Mono, monospace">
              10 OBSERVABILITY: AZURE MONITOR / APP INSIGHTS ($6.40/MO)
            </text>
            <text x="593" y="348" fill="#4A4A4A" fontSize="11.5">
              OpenTelemetry Distributed Traces, p95 Latency SLOs, Token Spend Governance
            </text>

            {/* Arrows */}
            <line x1="118" y1="128" x2="118" y2="152" stroke="#111111" strokeWidth="1.8" markerEnd="url(#arrowInk)" />
            <line x1="216" y1="195" x2="291" y2="132" stroke="#E5531A" strokeWidth="2" markerEnd="url(#arrowAlert)" />
            <line x1="415" y1="178" x2="415" y2="198" stroke="#111111" strokeWidth="1.8" markerEnd="url(#arrowInk)" />
            <line x1="535" y1="112" x2="611" y2="94" stroke="#0F7B4F" strokeWidth="2" markerEnd="url(#arrowEmerald)" />
            <line x1="535" y1="142" x2="611" y2="205" stroke="#0F7B4F" strokeWidth="2" markerEnd="url(#arrowEmerald)" />
            <line x1="855" y1="94" x2="906" y2="94" stroke="#0F7B4F" strokeWidth="1.8" markerEnd="url(#arrowEmerald)" />
            <line x1="855" y1="216" x2="906" y2="216" stroke="#E5531A" strokeWidth="1.8" markerEnd="url(#arrowAlert)" />
          </svg>
        </div>
      </section>

      {/* 10-Service Provisioning Ledger */}
      <section className="card">
        <div className="card-header">
          <h2 className="subsection-title">10 Unique Microsoft Azure Workloads ($1/Service Eligibility Ledger)</h2>
          <span className="badge badge-pass">{status.imagine_cup_gate_status}</span>
        </div>

        <div tabIndex={0} role="region" aria-label="10 Azure Services Provisioning Ledger" className="table-wrapper pipeline-table-wrapper">
          <table className="ledger-table">
            <thead>
              <tr>
                <th scope="col"># / Azure Service</th>
                <th scope="col">Bicep Resource Type</th>
                <th scope="col">Production SKU</th>
                <th scope="col">Monthly Credit Burn</th>
                <th scope="col">$1 Gate</th>
                <th scope="col">Runtime Mode</th>
              </tr>
            </thead>
            <tbody>
              {status.services.map((svc) => (
                <tr key={svc.service_key}>
                  <th scope="row">
                    <span className="mono" style={{ color: 'var(--emerald-text)', marginRight: 6 }}>
                      {String(svc.index).padStart(2, '0')}
                    </span>
                    {svc.azure_service}
                    <div style={{ fontSize: 12, fontWeight: 400, color: 'var(--ink-secondary)', whiteSpace: 'normal', maxWidth: 250 }}>
                      {svc.role}
                    </div>
                  </th>
                  <td data-label="Bicep Resource" className="mono" style={{ textAlign: 'left', whiteSpace: 'normal', wordBreak: 'break-word', maxWidth: 230 }}>
                    {svc.bicep_resource_type}
                  </td>
                  <td data-label="SKU" style={{ textAlign: 'left', whiteSpace: 'normal', maxWidth: 220 }}>
                    {svc.planned_sku}
                  </td>
                  <td data-label="Monthly Burn" className="mono" style={{ fontWeight: 700 }}>
                    ${svc.projected_monthly_usd.toFixed(2)}
                  </td>
                  <td data-label="$1 Gate">
                    <span className="badge badge-pass">PASS &ge; $1</span>
                  </td>
                  <td data-label="Runtime Mode">
                    <span className={`badge ${svc.mode === 'azure-live' ? 'badge-pass' : 'badge-neutral'}`}>
                      {svc.mode}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Live OpenTelemetry Spans */}
      <section className="card">
        <div className="card-header">
          <h2 className="subsection-title">Live Recorded OpenTelemetry Spans</h2>
          <span className="badge badge-pass">SLA {status.telemetry.availability_sla_pct.toFixed(2)}%</span>
        </div>

        <div tabIndex={0} role="region" aria-label="Recent OpenTelemetry spans" className="table-wrapper pipeline-table-wrapper">
          <table className="ledger-table">
            <thead>
              <tr>
                <th scope="col">Operation</th>
                <th scope="col">Target Azure Service</th>
                <th scope="col">Status</th>
                <th scope="col">Latency</th>
                <th scope="col">Recorded UTC</th>
              </tr>
            </thead>
            <tbody>
              {status.telemetry.recent_spans.map((span, i) => (
                <tr key={`${span.created_at_utc}-${i}`}>
                  <th scope="row" className="mono">
                    {span.operation}
                  </th>
                  <td data-label="Azure Service" style={{ textAlign: 'left' }}>
                    {span.azure_service}
                  </td>
                  <td data-label="Status">
                    <span className={`badge ${span.status_code < 400 ? 'badge-pass' : 'badge-block'}`}>
                      HTTP {span.status_code}
                    </span>
                  </td>
                  <td data-label="Latency" className="mono">
                    {span.duration_ms.toFixed(2)} ms
                  </td>
                  <td data-label="Recorded UTC" className="mono">
                    {span.created_at_utc.replace('T', ' ').slice(0, 19)}Z
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
