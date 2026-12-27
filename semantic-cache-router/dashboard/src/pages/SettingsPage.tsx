import { useQuery } from '@tanstack/react-query';
import { Link2, Moon, Settings2, Sun } from 'lucide-react';
import { api, API_BASE, API_KEY_CONFIGURED, TENANT_ID } from '../api/client';
import { useChatPreferences } from '../prefs';
import { useTheme } from '../theme';
import { navigate } from '../router';
import { Card, CardHeading, ErrorState, LoadingBlock, StatusBadge, statusTone } from '../components/ui';

export function SettingsPage() {
  const [theme,setTheme]=useTheme();
  const [prefs,setPrefs]=useChatPreferences();
  const healthQuery=useQuery({queryKey:['health'],queryFn:api.health,refetchInterval:30_000});
  return <div className="page">
    <header className="page-heading">
      <div><span className="eyebrow">SYSTEM</span><h1>Settings</h1>
        <p>Personal interface preferences. Backend security and routing configuration remain server-side.</p></div>
    </header>

    <div className="content-grid two-one">
      <Card>
        <CardHeading title="Appearance and defaults" subtitle="Stored in this browser only" action={<Settings2 size={17} />} />
        <div className="settings-form">
          <div className="form-field"><span>Theme</span>
            <div className="theme-choice">
              <button type="button" className={`theme-option ${theme==='light' ? 'active' : ''}`} onClick={() => setTheme('light')}><Sun size={17} /><strong>Light</strong><small>Bright surfaces</small></button>
              <button type="button" className={`theme-option ${theme==='dark' ? 'active' : ''}`} onClick={() => setTheme('dark')}><Moon size={17} /><strong>Dark</strong><small>Low-light workspace</small></button>
            </div>
          </div>
          <label className="form-field"><span>Default answer quality</span>
            <select value={prefs.quality} onChange={(event) => setPrefs({...prefs,quality:event.target.value as typeof prefs.quality})}>
              <option value="economy">Economy</option><option value="balanced">Balanced</option><option value="high">High</option>
            </select>
            <small>The backend router still decides the model. Quality expresses a minimum capability preference.</small>
          </label>
          <label className="form-field"><span>Default routing strategy</span>
            <select value={prefs.routingStrategy} onChange={(event) => setPrefs({...prefs,routingStrategy:event.target.value as typeof prefs.routingStrategy})}>
              <option value="rules">Rules</option><option value="scoring">Scoring</option>
            </select>
            <small>Advanced control. The default chat composer keeps this hidden unless expanded.</small>
          </label>
          <label className="checkbox-row"><input type="checkbox" checked={prefs.useCache} onChange={(event) => setPrefs({...prefs,useCache:event.target.checked})} />
            <span><strong>Use cache by default</strong><small>Exact and semantic behavior still follows the backend’s actual cache policy.</small></span></label>
        </div>
      </Card>

      <Card>
        <CardHeading title="Backend connection" subtitle="Single source of truth" action={<Link2 size={17} />} />
        <div className="stat-pairs compact">
          <div><span>API base</span><strong className="mono">{API_BASE}</strong></div>
          <div><span>Tenant header value</span><strong className="mono">{TENANT_ID}</strong></div>
          <div><span>API key</span><strong>{API_KEY_CONFIGURED ? 'Configured (VITE_API_KEY)' : 'Not set'}</strong></div>
          <div><span>Health</span><strong>{healthQuery.data ? <StatusBadge label={healthQuery.data.status} tone={statusTone(healthQuery.data.status)} /> : 'Checking'}</strong></div>
          <div><span>Provider</span><strong>{healthQuery.data?.provider_mode==='mock' ? 'MockProvider' : (healthQuery.data?.provider ?? 'Not available')}</strong></div>
          <div><span>Semantic cache</span><strong>{healthQuery.data?.semantic_cache_policy.mode ?? 'Not available'}</strong></div>
          <div><span>Database</span><strong>{healthQuery.data?.database ?? 'Not available'}</strong></div>
        </div>
        {healthQuery.isLoading && <LoadingBlock label="Checking backend" />}
        {healthQuery.error && <ErrorState title="Backend unreachable" message={healthQuery.error instanceof Error ? healthQuery.error.message : 'Could not reach the backend.'} onRetry={() => healthQuery.refetch()} />}
        <p className="fine-print">This browser never receives provider API keys. When the backend has API_KEYS configured, the tenant is derived from the API key and the tenant header cannot override it; otherwise the tenant header is trusted, so in production enable API keys or derive identity at a trusted gateway.</p>
        <div className="form-actions"><button type="button" className="btn btn-secondary btn-sm" onClick={() => navigate('/health')}>Open System Health</button></div>
      </Card>
    </div>

    <Card>
      <CardHeading title="About CacheRouter" subtitle="Semantic cache and cost-aware LLM routing platform" />
      <div className="about-grid">
        <div><strong>Chat first</strong><p>Conversations, streaming-style loading, markdown and persisted history. Technical telemetry is hidden until requested.</p></div>
        <div><strong>One backend</strong><p>Chat, dashboard, request history, cache, budget and health all use the same FastAPI service and telemetry database.</p></div>
        <div><strong>Honest telemetry</strong><p>Unavailable provider data is labelled “Not available”. Cache status, model, cost and latency are never fabricated in React.</p></div>
        <div><strong>Safe caching</strong><p>Exact matching is available by default. Experimental semantic reuse is opt-in and its actual policy is shown in Cache Manager.</p></div>
      </div>
    </Card>
  </div>;
}
