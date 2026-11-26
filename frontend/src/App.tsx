import { useCallback, useEffect, useState } from 'react';
import { fetchAzureStatus, fetchSavedSkus } from './api';
import { AgentPipelineStudio } from './components/AgentPipelineStudio';
import { AzureCloudConsole } from './components/AzureCloudConsole';
import { BrandMark } from './components/BrandMark';
import { ComplianceAuditor } from './components/ComplianceAuditor';
import { TariffShockStudio } from './components/TariffShockStudio';
import { TariffSimulator } from './components/TariffSimulator';
import type {
  AzureStatusPayload,
  FullAuditResult,
  MultiAgentPipelineResponse,
  SavedSkuRecord,
} from './types';

type WorkspaceView = 'tariff' | 'agents' | 'stress' | 'compliance' | 'azure';

function resolveInitialView(): WorkspaceView {
  if (typeof window === 'undefined') return 'tariff';
  const param = new URLSearchParams(window.location.search).get('view');
  if (
    param === 'agents' ||
    param === 'stress' ||
    param === 'compliance' ||
    param === 'azure' ||
    param === 'tariff'
  ) {
    return param;
  }
  return 'tariff';
}

export default function App() {
  const [activeView, setActiveView] = useState<WorkspaceView>(resolveInitialView);
  const [latestAgentBom, setLatestAgentBom] = useState<MultiAgentPipelineResponse | null>(null);
  const [skus, setSkus] = useState<SavedSkuRecord[]>([]);
  const [activeSkuId, setActiveSkuId] = useState<string>('');
  const [selectedMarket, setSelectedMarket] = useState<string>('US');
  const [azureStatus, setAzureStatus] = useState<AzureStatusPayload | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshingAzure, setRefreshingAzure] = useState<boolean>(false);
  const [globalError, setGlobalError] = useState<string>('');

  const loadWorkspaceData = useCallback(async (preferAuditId?: string) => {
    try {
      const [skuResp, azResp] = await Promise.all([fetchSavedSkus(), fetchAzureStatus()]);
      setSkus(skuResp.skus);
      setAzureStatus(azResp);
      if (preferAuditId) {
        setActiveSkuId(preferAuditId);
      } else if (skuResp.skus.length > 0) {
        setActiveSkuId((prev) => prev || skuResp.skus[0].audit_id);
      }
      setGlobalError('');
    } catch (err) {
      setGlobalError(
        err instanceof Error
          ? `Unable to reach LoomPulse API: ${err.message}`
          : 'Unable to reach LoomPulse API'
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadWorkspaceData();
  }, [loadWorkspaceData]);

  const activeSku = skus.find((s) => s.audit_id === activeSkuId) || skus[0] || null;

  async function handleNewAuditCompleted(audit: FullAuditResult) {
    await loadWorkspaceData(audit.audit_id);
  }

  async function handleRefreshAzure() {
    setRefreshingAzure(true);
    try {
      const az = await fetchAzureStatus();
      setAzureStatus(az);
    } finally {
      setRefreshingAzure(false);
    }
  }

  return (
    <div>
      {/* Swiss Private Bank Pure-White Top Header */}
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand-lockup">
            <BrandMark />
            <div>
              <div className="brand-title">LoomPulse AI</div>
              <div className="brand-sub">Cross-Border Tariff &amp; Compliance Desk</div>
            </div>
          </div>

          <nav className="primary-nav" aria-label="Workspace modules">
            <button
              type="button"
              className="nav-btn"
              aria-current={activeView === 'tariff' ? 'page' : undefined}
              onClick={() => setActiveView('tariff')}
              data-testid="nav-tariff"
            >
              Tariff Simulator
            </button>
            <button
              type="button"
              className="nav-btn"
              aria-current={activeView === 'agents' ? 'page' : undefined}
              onClick={() => setActiveView('agents')}
              data-testid="nav-agents"
            >
              4-Agent Pipeline
            </button>
            <button
              type="button"
              className="nav-btn"
              aria-current={activeView === 'stress' ? 'page' : undefined}
              onClick={() => setActiveView('stress')}
              data-testid="nav-stress"
            >
              Tariff Stress Lab
            </button>
            <button
              type="button"
              className="nav-btn"
              aria-current={activeView === 'compliance' ? 'page' : undefined}
              onClick={() => setActiveView('compliance')}
              data-testid="nav-compliance"
            >
              Compliance &amp; Dossier
            </button>
            <button
              type="button"
              className="nav-btn"
              aria-current={activeView === 'azure' ? 'page' : undefined}
              onClick={() => setActiveView('azure')}
              data-testid="nav-azure"
            >
              Azure Cloud Console
            </button>
          </nav>

          <div className="topbar-meta">
            <span className="pill-neutral">Imagine Cup 2027</span>
            <span className="pill-emerald">
              <span className="pulse-dot" />
              10 Azure Services
            </span>
          </div>
        </div>
      </header>

      <main className="workspace-shell">
        {globalError && <div className="error-banner">{globalError}</div>}

        {loading && !activeSku ? (
          <section className="card">
            <h1 className="section-title">Initializing LoomPulse AI Trade Desk…</h1>
            <p className="section-subtitle">
              Connecting to SQLite durable ledger, 46-entry HS-10 schedule, live LLM engine, and 10 Azure adapters.
            </p>
          </section>
        ) : (
          <>
            {activeView === 'tariff' && activeSku && (
              <TariffSimulator
                skus={skus}
                activeSku={activeSku}
                selectedMarket={selectedMarket}
                onSelectSku={(sku) => setActiveSkuId(sku.audit_id)}
                onSelectMarket={setSelectedMarket}
                onOpenCompliance={(marketCode) => {
                  setSelectedMarket(marketCode);
                  setActiveView('compliance');
                }}
              />
            )}

            {activeView === 'agents' && (
              <AgentPipelineStudio onPipelineCompleted={(res) => setLatestAgentBom(res)} />
            )}

            {activeView === 'stress' && <TariffShockStudio activeAgentBom={latestAgentBom} />}

            {activeView === 'compliance' && activeSku && (
              <ComplianceAuditor
                activeSku={activeSku}
                selectedMarket={selectedMarket}
                onSelectMarket={setSelectedMarket}
                onNewAuditCompleted={handleNewAuditCompleted}
              />
            )}

            {activeView === 'azure' && (
              <AzureCloudConsole
                status={azureStatus}
                onRefresh={handleRefreshAzure}
                refreshing={refreshingAzure}
              />
            )}
          </>
        )}
      </main>
    </div>
  );
}
